"""Distinguish flattened C++ parameter declarations from narrative parentheses."""

from __future__ import annotations

from ..classification.catalog import pattern as content_pattern

import re

from .cpp_patterns import (
    _CPP_EMBEDDED_DECLARATION_HEAD_RE,
    _CPP_EMBEDDED_TYPE_HEAD_RE,
    _CPP_EMBEDDED_TYPEDEF_RE,
    _CPP_FUNCTION_HEAD_FRAGMENT_RE,
    _CPP_OPERATOR_SIGNATURE_HEAD_RE,
    _CPP_PAREN_PARAMETER_FRAGMENT_RE,
    _CPP_STANDALONE_FUNCTION_DECLARATION_RE,
)
from .table_lexer import _cpp_raw_string_end
from .link_scanner import _link_data


_TYPE_WORD_RE = content_pattern("cpp.declaration.type_words")
_BARE_WORDS_RE = content_pattern("cpp.markdown.bare_words_re")
_PARAMETER_WORDS_RE = content_pattern("cpp.markdown.parameter_words_re")
_EXPLANATION_START_RE = content_pattern("cpp.markdown.explanation_start_re")


def _parameter_parts(value: str) -> list[str] | None:
    """Split top-level commas; an unmatched ')' closes the enclosing signature."""

    parts: list[str] = []
    start = 0
    parentheses = brackets = angles = 0
    quote: str | None = None
    escaped = False
    literal_end = 0
    for index, character in enumerate(value):
        if index < literal_end:
            continue
        if quote is not None:
            if escaped:
                escaped = False
            elif character == "\\":
                escaped = True
            elif character == quote:
                quote = None
            continue
        raw_end = _cpp_raw_string_end(value, index)
        if raw_end is not None:
            literal_end = raw_end if raw_end >= 0 else len(value)
            continue
        if character in {"'", '"'}:
            if character == "'" and index and value[index - 1].isdigit():
                continue
            quote = character
        elif character == "(":
            parentheses += 1
        elif character == ")":
            parentheses -= 1
            if parentheses < 0:
                return None
        elif character == "[":
            brackets += 1
        elif character == "]":
            brackets -= 1
        elif character == "<" and parentheses == brackets == 0:
            angles += 1
        elif character == ">" and parentheses == brackets == 0:
            angles = max(0, angles - 1)
        elif character == "," and parentheses == brackets == angles == 0:
            parts.append(value[start:index].strip())
            start = index + 1
    parts.append(value[start:].strip())
    return parts


def _parameter_declarator(part: str) -> str | None:
    """Mask nested type/declarator syntax, excluding a top-level default value."""
    result: list[str] = []
    index = angles = 0
    while index < len(part):
        character = part[index]
        if character in "([":
            end = _balanced_end(part, index, character, {"(": ")", "[": "]"}[character])
            if end is None:
                return None
            if not angles:
                result.append(" ")
            index = end
            continue
        if character == "<":
            angles += 1
        elif character == ">":
            if not angles:
                return None
            angles -= 1
        elif character == "=" and not angles:
            if part[index:index + 2] == "==" or part[index - 1:index] in {"!", "<", ">"}:
                return None
            break
        elif not angles:
            result.append(character)
        index += 1
    return None if angles else "".join(result).strip()


def _parameters_have_declaration_shape(value: str) -> bool:
    """Reject prose word lists, retaining ambiguous aliases and complex declarators.

    An unadorned parameter has a type and at most one name, in addition to C++
    type words and annotation macros. Nested declarators do not exempt adjacent
    English from that bound; default expressions are not parameter declarations.
    """

    parts = _parameter_parts(value)
    if parts is None:
        return False
    for part in parts:
        if content_pattern("cpp.predicate.878a40a6e5a40b81").match(part):
            return False
        if content_pattern("cpp.predicate.2c956d7320281ebc").match(part):
            return False
        declarator = _parameter_declarator(part)
        if declarator is None:
            return False
        builtin = content_pattern("cpp.predicate.c80abaced8a73d5a").match(declarator)
        if builtin and any(_TYPE_WORD_RE.fullmatch(word) is None and not word.isupper() and not word.startswith("_")
                           for word in builtin["prefix"].split()):
            return False
        if (not any(signal in part for signal in ("=", "<", "(", "[", '"', "'"))
                and content_pattern("cpp.predicate.bec619cb3da47478").search(part.replace("...", ""))):
            return False
        qualified = content_pattern("cpp.predicate.c3b0fccb6c9a225c").fullmatch(part)
        if qualified and any(_TYPE_WORD_RE.fullmatch(word) is None and not word.isupper() and not word.startswith("_")
                             for word in qualified["prefix"].split()):
            return False
        if not _PARAMETER_WORDS_RE.fullmatch(declarator):
            continue
        names = [
            word for word in declarator.split()
            if _TYPE_WORD_RE.fullmatch(word) is None and not word.isupper() and not word.startswith("_")
        ]
        if len(names) > 2:
            return False
    return True


def _head_has_type_evidence(head: str) -> bool:
    return bool(
        any(signal in head for signal in ("::", "_", "<", "&", "*"))
        or any(_TYPE_WORD_RE.fullmatch(word) is not None or content_pattern("cpp.declaration.specifiers").fullmatch(word) is not None
               for word in head.split())
        or content_pattern("cpp.predicate.a24c9e5886cea4c1").search(head)
    )


def _parameters_have_type_evidence(value: str) -> bool:
    parts = _parameter_parts(value)
    if parts is None:
        return False
    for part in parts:
        if any(signal in part for signal in ("&", "*", "=", "[", "(")):
            return True
        words = part.split()
        if any(_TYPE_WORD_RE.fullmatch(word) is not None for word in words) or len(words) >= 2:
            return True
    return len(parts) > 1


def _declaration_evidence(head: str, parameters: str, tail: str = "", *, has_body: bool = False) -> bool:
    if (_EXPLANATION_START_RE.match(parameters.strip())
            and not any(_TYPE_WORD_RE.fullmatch(word) is not None for word in head.split())
            and tail.strip() not in {";", "const", "const;"} and not has_body):
        return False
    return (_parameters_have_declaration_shape(parameters)
            and (_head_has_type_evidence(head) or _parameters_have_type_evidence(parameters)
                 or tail.strip() in {";", "const", "const;"}))


def _balanced_end(value: str, start: int, opener: str, closer: str) -> int | None:
    """Bound a C++ delimiter pair to one physical line, respecting nested literals."""
    depth = 0
    quote = None
    escaped = False
    # Documentation bodies carry real Markdown links; their URL bytes are not C++ comments.
    links = {link.start: link.end for link in _link_data(value)
             if link.complete and link.form == "inline" and not link.is_image} if opener == "{" else {}
    index = start
    while index < len(value):
        character = value[index]
        if character in "\r\n":
            return None
        if quote is not None:
            if escaped:
                escaped = False
            elif character == "\\":
                escaped = True
            elif character == quote:
                quote = None
        else:
            link_end = links.get(index)
            if link_end is not None:
                if any(char in "\r\n" for char in value[index:link_end]):
                    return None
                index = link_end
                continue
            if value.startswith("//", index):
                return None
            if value.startswith("/*", index):
                comment_end = value.find("*/", index + 2)
                if comment_end < 0 or any(char in "\r\n" for char in value[index:comment_end]):
                    return None
                index = comment_end + 2
                continue
            raw_end = _cpp_raw_string_end(value, index)
            if raw_end is not None:
                if raw_end < 0 or any(char in "\r\n" for char in value[index:raw_end]):
                    return None
                index = raw_end
                continue
            if character in {"'", '"'} and not (character == "'" and index and value[index - 1].isdigit()):
                quote = character
            elif character == opener:
                depth += 1
            elif character == closer:
                depth -= 1
                if depth == 0:
                    return index + 1
        index += 1
    return None


def _has_only_call_arguments(parameters: str) -> bool:
    """A list of bare calls/ellipsis cannot prove an adjacent prose word is a type."""
    parts = _parameter_parts(parameters)
    if not parts:
        return False
    for part in parts:
        if part == "...":
            continue
        match = content_pattern("cpp.predicate.c6eaa10bed17ffa2").match(part)
        if match is None or _balanced_end(part, match.end() - 1, "(", ")") != len(part):
            return False
    return True


def embedded_declaration_ranges(value: str) -> list[tuple[int, int]]:
    """Return evidence-backed declaration/body ranges without swallowing adjacent prose."""
    ranges = []
    for match in _CPP_EMBEDDED_TYPEDEF_RE.finditer(value):
        head = match["head"]
        if not (_head_has_type_evidence(head) or content_pattern("cpp.predicate.2d494a5dda22b8a6").fullmatch(head)):
            continue
        template_start = head.find("<")
        if template_start >= 0:
            template_end = _balanced_end(head, template_start, "<", ">")
            if template_end is None or not content_pattern("cpp.predicate.39d04f572e116e1f").fullmatch(head[template_end:]):
                continue
        ranges.append(match.span())
    for match in _CPP_EMBEDDED_TYPE_HEAD_RE.finditer(value):
        end = _balanced_end(value, match.end() - 1, "{", "}")
        if end is not None:
            ranges.append((match.start(), end + (value[end:end + 1] == ";")))
    for match in _CPP_EMBEDDED_DECLARATION_HEAD_RE.finditer(value):
        if content_pattern("cpp.predicate.2339c50c40b87182").search(value[:match.start()]):
            continue
        head = match["head"]
        template_start = head.find("<")
        if template_start >= 0:
            template_end = _balanced_end(head, template_start, "<", ">")
            if template_end is None or not content_pattern("cpp.predicate.379c81ebcae44ab4").fullmatch(head[template_end:]):
                continue
            if content_pattern("cpp.predicate.ef16dab576b584dd").search(head[template_start:template_end]):
                continue
        end = _balanced_end(value, match.end() - 1, "(", ")")
        if end is None:
            continue
        tail = content_pattern("cpp.predicate.eb3474dec35d6343").match(value[end:])
        tail_text = tail.group(0)
        parameters = value[match.end():end - 1]
        body_start = end + len(tail_text)
        while body_start < len(value) and value[body_start] in " \t":
            body_start += 1
        has_body = value[body_start:body_start + 1] == "{"
        if (not _head_has_type_evidence(head) and not head[:1].isupper()
                and _has_only_call_arguments(parameters) and not has_body):
            continue
        if not _declaration_evidence(match["head"], parameters, tail_text, has_body=has_body):
            continue
        end += len(tail_text)
        if (template_start > 0 and head[template_start - 1].isspace()
                and not _head_has_type_evidence(head[:template_start].strip())
                and not tail_text.strip() and value[body_start:body_start + 1] != "{"):
            continue
        if (not _head_has_type_evidence(match["head"]) and ";" not in tail_text
                and value[body_start:body_start + 1] != "{"):
            continue
        if (parameters.strip() and not _parameters_have_type_evidence(parameters)
                and not any(signal in match["head"] for signal in ("::", "<", "&", "*"))
                and not any(_TYPE_WORD_RE.fullmatch(word) is not None for word in match["head"].split())
                and not tail_text.strip() and value[body_start:body_start + 1] != "{"):
            continue
        if value[body_start:body_start + 1] == "{":
            body_end = _balanced_end(value, body_start, "{", "}")
            if body_end is None:
                continue
            end = body_end
        if not any(start <= match.start() and end <= stop for start, stop in ranges):
            ranges.append((match.start(), end))
    return sorted(ranges)


def is_parenthesized_parameter_fragment(value: str) -> bool:
    stripped = value.strip()
    return (_CPP_PAREN_PARAMETER_FRAGMENT_RE.fullmatch(stripped) is not None
            and not content_pattern("cpp.predicate.ec641f6470836331").match(stripped))


def _operator_constraint_end(value: str, start: int) -> int | None:
    """Bound primary constraints and boolean joins without accepting prose tails."""
    cursor = start
    while True:
        cursor += len(value[cursor:]) - len(value[cursor:].lstrip(" \t"))
        if value[cursor:cursor + 1] == "(":
            end = _balanced_end(value, cursor, "(", ")")
            if end is None:
                return None
            inner = value[cursor + 1:end - 1].strip()
            if not inner or (_BARE_WORDS_RE.fullmatch(inner) and len(inner.split()) > 1):
                return None
        else:
            name = content_pattern("cpp.predicate.4adfc727f058a20c").match(value[cursor:])
            if name is None:
                return None
            end = cursor + name.end()
            for opener, closer in (("<", ">"), ("(", ")")):
                next_start = end + len(value[end:]) - len(value[end:].lstrip(" \t"))
                if value[next_start:next_start + 1] == opener:
                    end = _balanced_end(value, next_start, opener, closer)
                    if end is None:
                        return None
        join = content_pattern("cpp.predicate.b56abd7c6724d6d9").match(value[end:])
        if join is None:
            return end
        cursor = end + join.end()


def _operator_suffix_end(value: str, start: int) -> int | None:
    cursor = start
    while True:
        cursor += len(value[cursor:]) - len(value[cursor:].lstrip(" \t"))
        if value.startswith("[[", cursor):
            end = _balanced_end(value, cursor, "[", "]")
            if end is None or not value[cursor:end].endswith("]]"):
                return None
            cursor = end
            continue
        token = content_pattern("cpp.predicate.6d25912110fca63a").match(value[cursor:])
        if token is None:
            return cursor
        cursor += token.end()
        cursor += len(value[cursor:]) - len(value[cursor:].lstrip(" \t"))
        if token[0] == "requires":
            return _operator_constraint_end(value, cursor)
        if token[0] == "noexcept" and value[cursor:cursor + 1] == "(":
            end = _balanced_end(value, cursor, "(", ")")
            if end is None or not value[cursor + 1:end - 1].strip():
                return None
            cursor = end


def is_operator_signature(value: str) -> bool:
    """Keep actual operator declarations without capturing an operator's prose explanation."""
    stripped = value.strip()
    match = _CPP_OPERATOR_SIGNATURE_HEAD_RE.match(stripped)
    if match is None:
        return False
    end = _balanced_end(stripped, match.end() - 1, "(", ")")
    if end is None:
        return False
    parameters = stripped[match.end():end - 1]
    if not _parameters_have_declaration_shape(parameters):
        return False
    if match["conversion"] is not None and parameters.strip() not in {"", "void"}:
        return False
    end = _operator_suffix_end(stripped, end)
    if end is None:
        return False
    remainder = stripped[end:].lstrip(" \t")
    if content_pattern("cpp.predicate.d0a1ae40f1543b2c").fullmatch(remainder):
        return True
    return remainder.startswith("{") and _balanced_end(remainder, 0, "{", "}") == len(remainder)


def is_standalone_function_declaration(value: str) -> bool:
    """Recognize a complete declaration without treating prose as parameters."""

    match = _CPP_STANDALONE_FUNCTION_DECLARATION_RE.fullmatch(value.strip())
    return match is not None and _declaration_evidence(
        match["head"], match["parameters"], value.strip()[match.end("parameters") + 1:]
    )


def is_function_head_fragment(value: str) -> bool:
    """Recognize a declaration whose outer parameter list has not closed."""

    match = _CPP_FUNCTION_HEAD_FRAGMENT_RE.fullmatch(value.strip())
    return match is not None and _declaration_evidence(match["head"], match["parameters"])
