"""Bounded matching primitives for declarative source-range ownership.

Besides the regular expression, literal, delimited and combined kinds, ``fence_copy`` finds the copy of a fenced code
block that a documentation export writes right after it: the first line that is not blank after the block's closing
fence, whose text with every run of whitespace collapsed to one space is the block's. A rule in a ``block`` container
declares it; the kind takes no field of its own.
"""
from __future__ import annotations

from kaizen_components.message_display import capture as owned_capture, exception as display_exception

import re
from .bounded_regex import ClassificationError, Pattern

# A fence opens with three or more backticks or tildes, and a line of at least as many of the same mark closes it.
_FENCE_OPEN = re.compile(r"[ \t]*(`{3,}|~{3,})")


def _regex(node, patterns, key):
    definition = patterns.get(node.get("pattern_ref"), {})
    expression = node.get("pattern", definition.get("expression"))
    if not isinstance(expression, str):
        raise display_exception(ClassificationError, 'template.validation.match.pattern', rule_id=owned_capture(key))
    return Pattern(expression, node.get("flags", definition.get("flags", 0)), key)


def validate_match(node, patterns, key):
    kind = node["kind"]
    fields = {
        "regex": {"pattern", "pattern_ref", "flags", "capture", "mode"},
        "repeated_regex": {"pattern", "pattern_ref", "flags", "capture", "minimum_matches", "separator"},
        "literal": {"values", "mode"}, "sequence": {"values", "mode"},
        "balanced": {"open", "close"}, "block": {"open", "close"}, "fence_copy": set(),
        "all": {"children"}, "any": {"children"}, "not": {"children"},
    }
    unused = set(node) - fields[kind] - {"kind", "max_chars", "whole_unit"}
    if unused:
        raise display_exception(
            ClassificationError,
            'template.validation.match.fields',
            rule_id=owned_capture(key),
            kind=owned_capture(kind),
            fields=owned_capture(sorted(unused)),
        )
    if kind in {"regex", "repeated_regex"}:
        if ("pattern" in node) == ("pattern_ref" in node):
            raise display_exception(
                ClassificationError,
                'template.validation.match.exclusive_pattern',
                rule_id=owned_capture(key),
            )
        expression = _regex(node, patterns, key)
        if expression.search("") is not None:
            raise display_exception(ClassificationError, 'template.validation.match.empty', rule_id=owned_capture(key))
        capture = node.get("capture")
        if capture and capture not in expression.groupindex:
            raise display_exception(
                ClassificationError,
                'template.validation.match.capture',
                rule_id=owned_capture(key),
                capture_name=owned_capture(capture),
            )
        if kind == "repeated_regex":
            Pattern(node.get("separator", r"[ \t]+"), rule_id=key)
    elif kind in {"all", "any", "not"}:
        children = node.get("children", ())
        if not children or kind == "not" and len(children) != 1:
            raise display_exception(
                ClassificationError,
                'template.validation.match.children',
                rule_id=owned_capture(key),
                kind=owned_capture(kind),
            )
        for child in children:
            validate_match(child, patterns, key)
    elif kind in {"balanced", "block"}:
        if not node.get("open") or not node.get("close"):
            raise display_exception(ClassificationError, 'template.validation.match.delimiters', rule_id=owned_capture(key))
        if node["open"] == node["close"] and kind == "balanced":
            raise display_exception(ClassificationError, 'template.validation.match.balanced', rule_id=owned_capture(key))
    elif kind in {"literal", "sequence"}:
        if not node.get("values") or any(not value for value in node["values"]):
            raise display_exception(ClassificationError, 'template.validation.match.literals', rule_id=owned_capture(key))


def _repeated(node, text, patterns, key):
    expression = _regex(node, patterns, key)
    separator = Pattern(node.get("separator", r"[ \t]+"), rule_id=key)
    groups, current, end = [], [], None
    for match in expression.finditer(text):
        if end is not None and separator.fullmatch(text[end:match.start()]) is None:
            groups.append(current)
            current = []
        selected = match.span(node.get("capture", 0))
        if selected[0] < 0 or selected[0] == selected[1]:
            raise display_exception(
                ClassificationError,
                'template.validation.match.repeated_capture',
                rule_id=owned_capture(key),
            )
        current.append(selected)
        end = match.end()
    groups.append(current)
    return [item for group in groups if len(group) >= node.get("minimum_matches", 2) for item in group]


def _delimited(node, text, key):
    opener, closer = node["open"], node["close"]
    result, cursor = [], 0
    while (start := text.find(opener, cursor)) >= 0:
        index, depth, quote, escaped = start + len(opener), 1, None, False
        ceiling = min(len(text), start + node.get("max_chars", 65536))
        while index < ceiling:
            char = text[index]
            if node["kind"] == "balanced" and quote:
                if escaped:
                    escaped = False
                elif char == "\\":
                    escaped = True
                elif char == quote:
                    quote = None
            elif text.startswith(closer, index):
                depth -= 1
                index += len(closer)
                if depth == 0:
                    break
                continue
            elif node["kind"] == "balanced" and text.startswith(opener, index):
                depth += 1
                index += len(opener)
                continue
            elif node["kind"] == "balanced" and char in "\"'":
                quote = char
            index += 1
        if depth:
            raise display_exception(
                ClassificationError,
                'template.validation.match.delimited_range',
                rule_id=owned_capture(key),
                start=owned_capture(start),
            )
        result.append((start, index))
        cursor = index
    return result


def _closes(line, mark):
    stripped = line.strip()
    return len(stripped) >= len(mark) and set(stripped) == {mark[0]}


def fence_copy_lines(lines):
    """The 0-based numbers of the lines, given without their line endings, that copy the fenced code block above them:
    the first line that is not blank after a block's closing fence, opening no fence, whose text with every run of
    whitespace collapsed to one space is the block's. What follows the line does not matter, since an export can put a
    list number it broke right below it. An unclosed fence runs to the end and is followed by nothing."""

    found, index, total = [], 0, len(lines)
    while index < total:
        opened = _FENCE_OPEN.match(lines[index])
        if opened is None:
            index += 1
            continue
        mark, body = opened.group(1), []
        index += 1
        while index < total and not _closes(lines[index], mark):
            body.append(lines[index])
            index += 1
        index += 1
        after = index
        while after < total and not lines[after].strip():
            after += 1
        if after >= total or _FENCE_OPEN.match(lines[after]):
            continue
        block = " ".join(" ".join(body).split())
        if block and " ".join(lines[after].split()) == block:
            found.append(after)
    return found


def fence_copies(text):
    """The range of each line ``fence_copy_lines`` finds in a text, from its first to its last character that is not
    whitespace."""

    lines, starts, position = [], [], 0
    for line in text.split("\n"):
        starts.append(position)
        lines.append(line.rstrip("\r"))
        position += len(line) + 1
    ranges = []
    for number in fence_copy_lines(lines):
        line = lines[number]
        ranges.append((starts[number] + len(line) - len(line.lstrip()), starts[number] + len(line.rstrip())))
    return ranges


def match_ranges(node, text: str, patterns, key: str):
    ranges = _match_ranges(node, text, patterns, key)
    return [(0, len(text))] if ranges and node.get("whole_unit") else ranges


def _match_ranges(node, text: str, patterns, key: str):
    kind = node["kind"]
    # A linear scan of lines, which the regular expression bound does not concern, so a document of any size is read.
    if kind == "fence_copy":
        return fence_copies(text)
    if len(text) > node.get("max_chars", 262144):
        raise display_exception(ClassificationError, 'template.validation.match.unit_bound', rule_id=owned_capture(key))
    if kind == "any":
        return sorted(set(item for child in node["children"] for item in match_ranges(child, text, patterns, key)))
    if kind == "all":
        children = [match_ranges(child, text, patterns, key) for child in node["children"]]
        return children[0] if all(children) else []
    if kind == "not":
        return [] if match_ranges(node["children"][0], text, patterns, key) else [(0, len(text))]
    if kind == "repeated_regex":
        return _repeated(node, text, patterns, key)
    if kind in {"balanced", "block"}:
        return _delimited(node, text, key)
    if kind == "literal":
        expression = Pattern("|".join(re.escape(value) for value in sorted(node["values"], key=len, reverse=True)), rule_id=key)
    elif kind == "sequence":
        expression = Pattern(r"[ \t]+".join(re.escape(value) for value in node["values"]), rule_id=key)
    else:
        expression = _regex(node, patterns, key)
    mode = node.get("mode", "find")
    if mode == "find":
        matches = expression.finditer(text)
    else:
        found = getattr(expression, mode)(text)
        matches = () if found is None else (found,)
    result = []
    for found in matches:
        start, end = found.span(node.get("capture", 0))
        if start < 0 or end <= start:
            raise display_exception(ClassificationError, 'template.validation.match.owned_range', rule_id=owned_capture(key))
        result.append((start, end))
    return result
