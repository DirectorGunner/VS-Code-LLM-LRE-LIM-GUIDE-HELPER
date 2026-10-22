"""Filesystem source enumeration with an explicit policy and no Git process dependency.

Exclusions are root-relative paths and component names. Optional local .gitignore rules apply in directory order,
including negation and directory pruning; repository/user Git configuration is never executed or consulted. Links
are listed but never traversed, including Windows name-surrogate reparse points.
"""
import os
import re
import stat
from dataclasses import dataclass
from functools import cache
from pathlib import Path

from .inputs import Boundary, LINK_MODE, is_link

CHARACTER_CLASSES = {"alnum": "A-Za-z0-9", "alpha": "A-Za-z", "blank": " \t", "cntrl": "\\x00-\\x1f\\x7f",
                     "digit": "0-9", "graph": "\\x21-\\x7e", "lower": "a-z", "print": "\\x20-\\x7e",
                     "punct": "!-/:-@[-`{-~", "space": " \\t\\r\\n\\v\\f", "upper": "A-Z", "xdigit": "A-Fa-f0-9"}


def character_group(group):
    negative = group[:1] in ("!", "^")
    index, tokens = (1 if negative else 0), []
    while index < len(group):
        if group[index:index + 2] == "[:" and ":]" in group[index + 2:]:
            end = group.index(":]", index + 2)
            name = group[index + 2:end]
            if name not in CHARACTER_CLASSES:
                return "(?!)"
            tokens.append((CHARACTER_CLASSES[name], True))
            index = end + 2
        elif group[index] == "\\" and index + 1 < len(group):
            tokens.append((re.escape(group[index + 1]), True))
            index += 2
        else:
            tokens.append((group[index], False))
            index += 1
    pieces, index = [], 0
    while index < len(tokens):
        character, escaped = tokens[index]
        if index + 2 < len(tokens) and not escaped and tokens[index + 1] == ("-", False) and not tokens[index + 2][1]:
            last = tokens[index + 2][0]
            pieces.append(re.escape(character) + ("-" + re.escape(last) if ord(character) <= ord(last) else ""))
            index += 3
        else:
            pieces.append(character if escaped else re.escape(character))
            index += 1
    candidate = "(?!/)[" + ("^" if negative else "") + "".join(pieces) + "]"
    try:
        re.compile(candidate)
    except re.error:
        return "(?!)"
    return candidate


def wildcard(pattern):
    """Translate path-aware ignore wildcards; only a whole ** component may cross directory separators."""
    parts, index = [], 0
    while index < len(pattern):
        character = pattern[index]
        if character == "\\" and index + 1 < len(pattern):
            index += 1
            parts.append(re.escape(pattern[index]))
        elif character == "*":
            end = index
            while end + 1 < len(pattern) and pattern[end + 1] == "*":
                end += 1
            whole = end > index and (index == 0 or pattern[index - 1] == "/") and (end + 1 == len(pattern) or pattern[end + 1] == "/")
            if whole and end + 1 < len(pattern):
                parts.append("(?:[^/]+/)*")
                end += 1
            else:
                parts.append(".*" if whole else "[^/]*")
            index = end
        elif character == "?":
            parts.append("[^/]")
        elif character == "[":
            end = index + 1
            if end < len(pattern) and pattern[end] in "!^":
                end += 1
            if end < len(pattern) and pattern[end] == "]":
                end += 1
            while end < len(pattern) and pattern[end] != "]":
                if pattern[end] == "\\" and end + 1 < len(pattern):
                    end += 2
                    continue
                if pattern[end:end + 2] == "[:" and ":]" in pattern[end + 2:]:
                    end = pattern.index(":]", end + 2) + 2
                    continue
                end += 1
            if end == len(pattern):
                parts.append(r"\[")
            else:
                parts.append(character_group(pattern[index + 1:end]))
                index = end
        else:
            parts.append(re.escape(character))
        index += 1
    return "".join(parts)


@dataclass(frozen=True)
class IgnoreRule:
    base: str
    expression: re.Pattern
    excluded: bool
    directory: bool

    def matches(self, path, directory):
        relative = path[len(self.base):] if path.startswith(self.base) else None
        return relative is not None and (not self.directory or directory) and self.expression.fullmatch(relative) is not None


def ignore_rules(directory, relative):
    path = directory / ".gitignore"
    try:
        details = os.lstat(path)
    except (FileNotFoundError, NotADirectoryError):
        return []
    if is_link(details) or not stat.S_ISREG(details.st_mode):
        return []
    rules = []
    for line in path.read_text(encoding="utf-8", errors="surrogateescape").splitlines():
        # A backslash protects a final space; ordinary final spaces are ignored.
        while line.endswith(" ") and not line.endswith("\\ "):
            line = line[:-1]
        if not line or line.startswith("#"):
            continue
        excluded = not line.startswith("!")
        pattern = line if excluded else line[1:]
        directory_only = pattern.endswith("/")
        pattern = pattern.removesuffix("/")
        anchored = pattern.startswith("/") or "/" in pattern
        pattern = pattern.removeprefix("/")
        if not pattern:
            continue
        expression = ("" if anchored else "(?:.*/)?") + wildcard(pattern)
        rules.append(IgnoreRule(relative + "/" if relative else "", re.compile(expression, re.IGNORECASE if os.name == "nt" else 0), excluded, directory_only))
    return rules


def ignored(path, directory, rules):
    result = False
    for rule in rules:
        if rule.matches(path, directory):
            result = rule.excluded
    return result


def selected_paths(root, paths, policy):
    """Apply current folder policy to named paths, including absent paths from a historical tree.

    Filtering HEAD with this same scope prevents ignored or explicitly excluded tracked files from becoming false
    deletions. Missing included files remain eligible for deletion reporting. Ignore files behind links are never read.
    """
    root = Path(root)
    names = set(policy["excluded_names"])
    excluded = tuple(str(path).strip("/") for path in policy["excluded_paths"])
    boundary = Boundary(root)

    def omitted(path):
        return path.rsplit("/", 1)[-1] in names or any(path == prefix or path.startswith(prefix + "/") for prefix in excluded)

    @cache
    def rules_for(directory):
        if not directory:
            return ignore_rules(root, "") if policy["respect_gitignore"] else []
        parent = directory.rpartition("/")[0]
        inherited = rules_for(parent)
        if inherited is None or omitted(directory) or ignored(directory, True, inherited):
            return None
        if boundary.gap(directory) is not None:
            return None
        return [*inherited, *ignore_rules(root / directory, directory)] if policy["respect_gitignore"] else inherited

    result = []
    for path in paths:
        rules = rules_for(path.rpartition("/")[0])
        if rules is not None and not omitted(path) and not ignored(path, False, rules):
            result.append(path)
    return result


def listing(root, policy):
    """List under exactly the supplied policy. No application defaults or Git-index exceptions are selected here."""
    root = Path(root)
    names = set(policy["excluded_names"])
    paths = tuple(str(path).strip("/") for path in policy["excluded_paths"])
    result = {}

    def visit(directory, relative, inherited):
        if relative and Boundary(root).gap(relative) is not None:
            result[relative] = LINK_MODE
            return
        rules = [*inherited, *ignore_rules(directory, relative)] if policy["respect_gitignore"] else []
        for target in sorted(directory.iterdir(), key=lambda item: item.name):
            path = f"{relative}/{target.name}" if relative else target.name
            if target.name in names or any(path == excluded or path.startswith(excluded + "/") for excluded in paths):
                continue
            details = os.lstat(target)
            linked = is_link(details)
            is_directory = stat.S_ISDIR(details.st_mode) and not linked
            if ignored(path, is_directory, rules):
                continue
            if linked:
                result[path] = LINK_MODE
            elif is_directory:
                visit(target, path, rules)
            elif stat.S_ISREG(details.st_mode):
                result[path] = None

    visit(root, "", [])
    return dict(sorted(result.items()))
