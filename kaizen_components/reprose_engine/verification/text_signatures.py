"""Derive visible text, inline-code, delimiter-matching, and multiline-construct signatures."""

from __future__ import annotations

import html
import re
from collections.abc import Callable, Collection, Mapping, Sequence
from typing import Any
from ..markdown.declaration_syntax import embedded_declaration_ranges, is_standalone_function_declaration
from .cpp_patterns import (
    _FLATTENED_INHERITANCE_EDGE_RE,
    _FLATTENED_LABELED_FOR_LOOP_RE,
    _FLATTENED_LABELED_SIGNATURES_RE,
    _FLATTENED_LABELED_THREAD_EXAMPLE_RE,
    _FLATTENED_MEMBER_CALL_EXAMPLE_RE,
    _FLATTENED_NAMESPACE_DECL_RE,
    _FLATTENED_NAMESPACE_ENUM_RE,
    _FLATTENED_PREFIXED_MANAGED_ARRAY_TYPE_RE,
    _FLATTENED_STANDALONE_TYPE_DECL_RE,
    _FLATTENED_TEMPLATE_QUALIFIED_IDENTIFIER_RE,
    _FLATTENED_TEMPLATE_SPECIALIZATION_FUNCTION_RE,
    _FLATTENED_TEMPLATE_STATIC_CAST_RE,
    _FLATTENED_TYPED_TERNARY_PAIR_RE,
    _FLATTENED_USING_STRUCT_EXAMPLE_RE,
    _FUNCTIONAL_ASSIGNMENT_CALL_RE,
    _FUNCTIONAL_CALL_ASSIGNMENT_RE,
    _FUNCTIONAL_EMBEDDED_BOOL_VISITOR_SIGNATURE_RE,
    _FUNCTIONAL_EMBEDDED_CALL_CHAIN_RE,
    _FUNCTIONAL_EMBEDDED_FUNCTION_TYPE_SIGNATURE_RE,
    _FUNCTIONAL_EMBEDDED_MAX_CALL_RE,
    _FUNCTIONAL_EMBEDDED_SYMBOLIC_RELATION_RE,
    _FUNCTIONAL_FLATTENED_BUFFER_EXAMPLE_TAIL_RE,
    _FUNCTIONAL_FLATTENED_RETURN_SIGNATURE_RE,
    _FUNCTIONAL_LEADING_ASSIGNMENT_RE,
    _FUNCTIONAL_LINKED_CONST_DECLARATION_RE,
    _FUNCTIONAL_MALFORMED_CALL_RE,
)
from .owned_ranges import _markdown_owned_ranges
from .text_signature_spans import _matching_parenthesis, _verifier_inline_code_ranges
from .unicode_security import _is_escaped_character


def _is_flattened_functional_code(value: str) -> bool:
    return is_standalone_function_declaration(value) or any(
        pattern.fullmatch(value) is not None
        for pattern in (
            _FLATTENED_NAMESPACE_DECL_RE,
            _FLATTENED_NAMESPACE_ENUM_RE,
            _FLATTENED_INHERITANCE_EDGE_RE,
            _FLATTENED_STANDALONE_TYPE_DECL_RE,
            _FLATTENED_USING_STRUCT_EXAMPLE_RE,
            _FLATTENED_MEMBER_CALL_EXAMPLE_RE,
            _FLATTENED_LABELED_FOR_LOOP_RE,
            _FLATTENED_TYPED_TERNARY_PAIR_RE,
            _FLATTENED_TEMPLATE_STATIC_CAST_RE,
            _FLATTENED_LABELED_THREAD_EXAMPLE_RE,
            _FLATTENED_TEMPLATE_SPECIALIZATION_FUNCTION_RE,
            _FLATTENED_PREFIXED_MANAGED_ARRAY_TYPE_RE,
            _FLATTENED_TEMPLATE_QUALIFIED_IDENTIFIER_RE,
            _FLATTENED_LABELED_SIGNATURES_RE,
        )
    )


def _is_narrative_operator_parenthetical(
    text: str, match: re.Match[str]
) -> bool:
    """Exclude ``operator words (explanation)`` from conversion signatures."""

    value = match.group(0)
    reserved = r"operator[ \t]*(?:new(?:\[\])?|delete(?:\[\])?|co_await)"
    if re.fullmatch(reserved, value) is not None:
        return False
    conversion = r"operator[ \t]+(?:const[ \t]+)?[A-Za-z_]\w*"
    if re.fullmatch(conversion, value) is None:
        return False
    open_index = match.end()
    while open_index < len(text) and text[open_index] in " \t":
        open_index += 1
    close_index = _matching_parenthesis(text, open_index)
    return close_index is not None and bool(text[open_index + 1 : close_index].strip())


def _word_occurrences(text: str) -> list[tuple[str, str, int, int]]:
    """Return normalized ASCII words with their exact character ranges."""

    return [
        (match.group(0).lower(), match.group(0), match.start(), match.end())
        for match in re.finditer(r"[A-Za-z']+", text)
    ]


def _longest_common_word_run(
    source: list[tuple[str, str, int, int]],
    candidate: list[tuple[str, str, int, int]],
) -> dict[str, Any]:
    """Describe the longest consecutive shared word run (O(n*m) DP)."""

    if not source or not candidate:
        return {"run_length": 0, "words": []}
    best = source_end = candidate_end = 0
    previous = [0] * (len(candidate) + 1)
    for source_index in range(1, len(source) + 1):
        current = [0] * (len(candidate) + 1)
        for candidate_index in range(1, len(candidate) + 1):
            if source[source_index - 1][0] == candidate[candidate_index - 1][0]:
                current[candidate_index] = previous[candidate_index - 1] + 1
                if current[candidate_index] > best:
                    best = current[candidate_index]
                    source_end, candidate_end = source_index, candidate_index
        previous = current
    if not best:
        return {"run_length": 0, "words": []}
    source_start, candidate_start = source_end - best, candidate_end - best
    return {
        "run_length": best,
        "words": [row[1] for row in source[source_start:source_end]],
        "candidate_words": [row[1] for row in candidate[candidate_start:candidate_end]],
        "source_word_range": [source_start, source_end],
        "candidate_word_range": [candidate_start, candidate_end],
        "source_char_range": [source[source_start][2], source[source_end - 1][3]],
        "candidate_char_range": [
            candidate[candidate_start][2], candidate[candidate_end - 1][3]
        ],
    }


_RECAST_WORD_RE = re.compile(r"[A-Za-z]+")
_RECAST_SKIP = frozenset(
    "a an any are as at be been being by can did do does during for from has have if in "
    "is it may no not of on or should than that the then this to was we were will with "
    "whether".split()
)
_ACTION_STEMS = {
    "called": "call", "calls": "call", "calling": "call",
    "did": "perform", "do": "perform", "does": "perform",
    "performed": "perform", "performing": "perform", "performs": "perform",
    "invoked": "invoke", "invokes": "invoke", "invoking": "invoke",
    "supported": "support", "supports": "support", "supporting": "support",
    "used": "use", "uses": "use", "using": "use",
}


def _action_stem(word: str) -> str:
    return _ACTION_STEMS.get(word.casefold(), word.casefold())


def _clause(text: str, position: int) -> str:
    start = max(text.rfind(mark, 0, position) for mark in ".!?;\r\n") + 1
    ends = [index for mark in ".!?;\r\n" if (index := text.find(mark, position)) >= 0]
    return text[start : min(ends) if ends else len(text)]


def _anchors(text: str, action: str | None = None) -> set[str]:
    action_stem = _action_stem(action) if action is not None else None
    return {
        word
        for raw in _RECAST_WORD_RE.findall(text)
        if (word := raw.casefold()) not in _RECAST_SKIP
        and _action_stem(word) != action_stem
    }


def _same_action_and_scope(
    left_text: str,
    left_match: re.Match[str],
    right_text: str,
    right_match: re.Match[str],
    *,
    right_action: str | None = None,
) -> bool:
    left_action = left_match.group("action")
    expected = _action_stem(left_action)
    left_position = left_match.start("action")
    right_position = (
        right_match.start("action")
        if "action" in right_match.re.groupindex
        else right_match.start()
    )
    right_clause = _clause(right_text, right_position)
    actual = right_action or next(
        (
            word for word in _RECAST_WORD_RE.findall(right_clause)
            if _action_stem(word) == expected
        ),
        None,
    )
    if actual is None or _action_stem(actual) != expected:
        return False
    common = _anchors(_clause(left_text, left_position), left_action) & _anchors(
        right_clause, actual
    )
    return len(common) >= 2


def _paired_action_recast(
    left: str,
    right: str,
    left_pattern: str,
    right_pattern: str,
) -> int:
    left_matches = tuple(re.finditer(left_pattern, left, re.IGNORECASE))
    right_matches = tuple(re.finditer(right_pattern, right, re.IGNORECASE))
    paired = bool(left_matches) and len(left_matches) == len(right_matches) and all(
        _same_action_and_scope(left, left_match, right, right_match)
        for left_match, right_match in zip(left_matches, right_matches)
    )
    return len(left_matches) if paired else 0


def _paired_scope_recast(
    left: str, right: str, left_pattern: str, right_pattern: str
) -> int:
    left_matches = tuple(re.finditer(left_pattern, left, re.IGNORECASE))
    right_matches = tuple(re.finditer(right_pattern, right, re.IGNORECASE))
    if not left_matches or len(left_matches) != len(right_matches):
        return 0
    for left_match, right_match in zip(left_matches, right_matches):
        left_prefix = left[: left_match.start()]
        right_prefix = right[: right_match.start()]
        left_anchors = _anchors(_clause(left_prefix, len(left_prefix)))
        right_anchors = _anchors(_clause(right_prefix, len(right_prefix)))
        if len(left_anchors) < 2 or left_anchors != right_anchors:
            return 0
    return len(left_matches)


def _modal_clause(text: str, start: int) -> str:
    tail = text[start:]
    boundary = re.search(
        r"[!?;\r\n]|\.(?:[ \t]+|$)|,[ \t]*(?:if|and|but)\b|\bwhether\b",
        tail[1:], re.IGNORECASE,
    )
    return tail[:boundary.start() + 1] if boundary else tail


def _modal_scope(value: str, action: str, marker: str) -> tuple[str, ...] | None:
    """Retain ordered scope words and identifier/numeric distinctions."""

    value = re.sub(r"\bor[ \t]+not\b", " ", value, flags=re.IGNORECASE)
    words = re.findall(r"[A-Za-z_][A-Za-z_0-9]*|[0-9]+(?:\.[0-9]+)*", value)
    if sum(_action_stem(word) == action for word in words) != 1:
        return None
    grammar = {"a", "an", "are", "be", "is", "that", "the", "this", "to",
               "was", "we", "were", "whether", marker}
    return tuple(
        word if "_" in word or any(char.isupper() or char.isdigit() for char in word[1:])
        else word.casefold()
        for word in words
        if word.casefold() not in grammar and _action_stem(word) != action
    )


def _modal_prose_markers(text: str, start: int, clause: str, marker: str) -> bool:
    ranges = _verifier_inline_code_ranges(text)
    if any(begin <= start < end for begin, end, _width, _content in ranges):
        return False
    spellings = {marker, marker.title()} | ({"SHOULD"} if marker == "should" else set())
    for match in re.finditer(rf"\b{marker}\b", clause, re.IGNORECASE):
        position = start + match.start()
        if match.group(0) not in spellings or text[max(0, position - 2):position] == "::":
            return False
        if any(begin <= position < end for begin, end, _width, _content in ranges):
            return False
    return True


def _intended_call_timing(left: str, left_match: re.Match[str], right: str, right_start: int) -> bool:
    def sentence(text: str, position: int) -> str:
        boundaries = list(re.finditer(r"[!?\r\n]|\.(?=[ \t]|$)", text))
        start = max((part.end() for part in boundaries if part.end() <= position), default=0)
        end = min((part.start() for part in boundaries if part.start() >= position), default=len(text))
        return text[start:end]

    source = re.fullmatch(
        r"[ \t]*intended[ \t]+to[ \t]+be[ \t]+called[ \t]+as[ \t]+part[ \t]+of[ \t]+"
        r"(?P<phase>.+?)(?:[ \t]+process)?[ \t]*",
        sentence(left, left_match.start()), re.IGNORECASE,
    )
    candidate = re.fullmatch(
        r"[ \t]*call[ \t]+(?:it[ \t]+)?during[ \t]+(?P<phase>.+?)[ \t]*",
        sentence(right, right_start), re.IGNORECASE,
    )
    return bool(source and candidate and source.group("phase") == candidate.group("phase"))


def _paired_modal_recast(
    left: str, right: str, left_pattern: str, right_pattern: str, marker: str,
) -> tuple[int, int]:
    """Discount only matched occurrences; retained markers belong to their action."""

    left_matches = tuple(re.finditer(left_pattern, left, re.IGNORECASE))
    right_matches = tuple(re.finditer(right_pattern, right, re.IGNORECASE))
    if not left_matches or len(left_matches) != len(right_matches):
        return 0, 0
    source_count = candidate_count = 0
    for left_match, right_match in zip(left_matches, right_matches):
        left_clause = _modal_clause(left, left_match.start())
        right_start = (right_match.start("action") if "action" in right_match.re.groupindex
                       else right_match.start())
        right_clause = _modal_clause(right, right_start)
        retained = len(re.findall(rf"\b{marker}\b", right_clause, re.IGNORECASE))
        if len(re.findall(rf"\b{marker}\b", left_clause, re.IGNORECASE)) != 1 or retained > 1:
            continue
        if not (_modal_prose_markers(left, left_match.start(), left_clause, marker)
                and _modal_prose_markers(right, right_start, right_clause, marker)):
            continue
        expected = _action_stem(left_match.group("action"))
        if marker == "should":
            pattern = (r"\bshould[ \t]+(?P<action>[A-Za-z_][A-Za-z_0-9]*)" if retained else
                       r"^whether[ \t]+(?:or[ \t]+not[ \t]+)?"
                       r"(?:(?:we|to)[ \t]+)*(?P<action>[A-Za-z_][A-Za-z_0-9]*)")
            action_match = re.search(pattern, right_clause, re.IGNORECASE)
            if not retained:
                passive = re.fullmatch(
                    r"whether[ \t]+.+?[ \t]+(?:is|are)[ \t]+"
                    r"(?P<action>called|used|invoked|performed|supported)[ \t]*",
                    right_clause, re.IGNORECASE,
                )
                action_match = passive or action_match
            actual = action_match.group("action") if action_match else None
        else:
            actual = right_match.group("action")
            if retained and not re.search(r"\b(?:is|are|was|were)[ \t]+intended[ \t]*$",
                                          right_clause, re.IGNORECASE):
                continue
        if actual is None or _action_stem(actual) != expected:
            continue
        left_scope = _modal_scope(left_clause, expected, marker)
        if not left_scope or left_scope != _modal_scope(right_clause, expected, marker):
            if (marker != "intended" or expected != "call" or retained
                    or not _intended_call_timing(left, left_match, right, right_start)):
                continue
        source_count += 1
        candidate_count += retained
    return source_count, candidate_count


def _modal_synonym_pairs(
    source: str, candidate: str, strengths: Mapping[str, int], prose_only: Callable[[str], str],
    synonyms: Collection[str] | None = None,
) -> list[dict[str, Any]]:
    """Pair occurrences only within the same exact actor/action/complement clause; ``synonyms`` are the modals that
    pair with each other as one permission, the catalog's possibility modals unless given."""

    if synonyms is None:
        from .meaning_words import words

        synonyms = words().modal_synonyms
    pattern = re.compile(r"\b(?:" + "|".join(re.escape(word) for word in strengths) + r")\b", re.IGNORECASE)

    def occurrences(text: str) -> dict[tuple, list[dict[str, object]]]:
        ranges = _verifier_inline_code_ranges(text)
        visible = list(text)
        for start, end, _width, _content in ranges:
            visible[start:end] = " " * (end - start)
        projection = "".join(visible)
        boundaries = list(re.finditer(r"[!?;,\r\n]|\.(?=[ \t]|$)", projection))
        groups: dict[tuple, list[dict[str, object]]] = {}
        for match in pattern.finditer(text):
            word = match.group(0).casefold()
            if word not in synonyms or prose_only(match.group(0)).strip().casefold() != word:
                continue
            if text[max(0, match.start() - 2):match.start()] == "::":
                continue
            if any(start <= match.start() < end for start, end, _width, _content in ranges):
                continue
            start = max((part.end() for part in boundaries if part.end() <= match.start()), default=0)
            end = min((part.start() for part in boundaries if part.start() >= match.end()), default=len(text))
            clause = text[start:end]
            if (len(pattern.findall(clause)) != 1
                    or len(re.findall(rf"\b{word}\b", prose_only(clause), re.IGNORECASE)) != 1):
                continue
            action = re.match(r"[ \t]+(?:not[ \t]+)?(?P<action>[A-Za-z_][A-Za-z_0-9]*)",
                              text[match.end():end])
            if action is None:
                continue
            action_start = match.end() + action.start("action")
            if any(begin <= action_start < limit for begin, limit, _width, _content in ranges):
                continue
            scope = re.sub(r"[ \t]+", " ", text[start:match.start()] + text[match.end():end]).strip()
            sentence_start = max((part.end() for part in boundaries
                                  if part.group() not in {",", ";"} and part.end() <= match.start()), default=0)
            sentence_end = min((part.start() for part in boundaries
                                if part.group() not in {",", ";"} and part.start() >= match.end()), default=len(text))
            surroundings = (text[sentence_start:start], text[end:sentence_end])
            row = {"word": word, "start": match.start(), "end": match.end(),
                   "action": action.group("action"), "scope": scope, "surroundings": surroundings}
            key = (strengths[word], action.group("action"), scope)
            groups.setdefault(key, []).append(row)
        return groups

    def same_surroundings(left_row: dict, right_row: dict) -> bool:
        left_prefix, left_suffix = left_row["surroundings"]
        right_prefix, right_suffix = right_row["surroundings"]
        if left_suffix != right_suffix:
            return False
        if left_prefix == right_prefix:
            return True
        source_phrase, candidate_phrase = "being movable ", "can be moved "
        if left_prefix.count(source_phrase) != 1 or right_prefix.count(candidate_phrase) != 1:
            return False
        source_start, candidate_start = left_prefix.index(source_phrase), right_prefix.index(candidate_phrase)
        if (source_start != candidate_start or left_prefix[:source_start] != right_prefix[:candidate_start]
                or (source_start and not left_prefix[source_start - 1].isspace())
                or not left_prefix[source_start + len(source_phrase):].strip(" ,\t\r\n")):
            return False
        for text, position in ((left_prefix, source_start), (right_prefix, candidate_start)):
            if any(start <= position < end for start, end, _width, _content in _verifier_inline_code_ranges(text)):
                return False
        return (left_prefix[source_start + len(source_phrase):]
                == right_prefix[candidate_start + len(candidate_phrase):])

    left, right = occurrences(source), occurrences(candidate)
    pairs: list[dict[str, object]] = []
    for key, source_rows in left.items():
        candidate_rows = list(right.get(key, ()))
        remaining = []
        for row in source_rows:
            identical = next((index for index, other in enumerate(candidate_rows)
                              if other["word"] == row["word"] and same_surroundings(row, other)), None)
            if identical is None:
                remaining.append(row)
            else:
                candidate_rows.pop(identical)
        for source_row in remaining:
            match = next((index for index, row in enumerate(candidate_rows)
                          if row["word"] != source_row["word"] and same_surroundings(source_row, row)), None)
            if match is not None:
                pairs.append({"source": source_row, "candidate": candidate_rows.pop(match)})
    return pairs


def _semantic_recasts(source: str, candidate: str) -> dict[str, int]:
    """Prove only bounded action-and-scope-preserving prose recasts."""

    whether_pattern = (
        r"\bwhether[ \t]+(?:we[ \t]+)?should[ \t]+(?P<action>[A-Za-z]+)"
    )
    whether, whether_candidate = _paired_modal_recast(
        source,
        candidate,
        whether_pattern,
        r"\bwhether\b",
        "should",
    )
    intended_pattern = (
        r"\bintended[ \t]+to[ \t]+be[ \t]+(?P<action>called|used|invoked)\b"
    )
    imperative_pattern = r"(?:^|[.!?][ \t]+)(?P<action>call|use|invoke)\b"
    intended, intended_candidate = _paired_modal_recast(
        source, candidate, intended_pattern, imperative_pattern, "intended",
    )
    need_pattern = r"\bneed(?:s|ed)?[ \t]+to[ \t]+(?P<action>[A-Za-z]+)"
    required_pattern = r"\brequired\b"
    need_to_required = _paired_action_recast(
        source, candidate, need_pattern, required_pattern
    )
    required_to_need = _paired_action_recast(
        candidate, source, need_pattern, required_pattern
    )
    rollback_pattern = (
        r"\b(?:(?:is|are|was|were)[ \t]+)?left out of[ \t]+"
        r"(?:the[ \t]+)?rollback\b"
    )
    rollback = _paired_scope_recast(
        source, candidate, r"\b(?:won't|will not) be rolled back\b", rollback_pattern
    )
    not_no = _paired_action_recast(
        source,
        candidate,
        r"\b(?:do|does|did)[ \t]+not[ \t]+(?P<action>[A-Za-z]+)",
        r"\b(?P<action>[A-Za-z]+)[ \t]+no\b",
    )
    return {
        "whether_should": whether,
        "whether_should_candidate": whether_candidate,
        "intended_imperative": intended,
        "intended_imperative_candidate": intended_candidate,
        "required_source": required_to_need,
        "required_candidate": need_to_required,
        "rollback_exclusion": rollback,
        "not_no": not_no,
    }


def _embedded_functional_statement_signature(value: str) -> tuple[str, ...]:
    """Independently retain embedded assignment/call example bytes."""
    from ..classification.ownership import matching_rules

    signature: list[tuple[int, int, str]] = []
    cell_ranges = tuple(
        owned for owned in _markdown_owned_ranges(value) if owned.kind == "cell"
    )
    for pattern in (
        _FUNCTIONAL_ASSIGNMENT_CALL_RE,
        _FUNCTIONAL_CALL_ASSIGNMENT_RE,
        _FUNCTIONAL_LEADING_ASSIGNMENT_RE,
        _FUNCTIONAL_MALFORMED_CALL_RE,
        _FUNCTIONAL_LINKED_CONST_DECLARATION_RE,
        _FUNCTIONAL_FLATTENED_RETURN_SIGNATURE_RE,
        _FUNCTIONAL_EMBEDDED_MAX_CALL_RE,
        _FUNCTIONAL_EMBEDDED_CALL_CHAIN_RE,
        _FUNCTIONAL_EMBEDDED_BOOL_VISITOR_SIGNATURE_RE,
        _FUNCTIONAL_EMBEDDED_FUNCTION_TYPE_SIGNATURE_RE,
        _FUNCTIONAL_EMBEDDED_SYMBOLIC_RELATION_RE,
        _FUNCTIONAL_FLATTENED_BUFFER_EXAMPLE_TAIL_RE,
    ):
        for match in pattern.finditer(value):
            outside_delimiter = any(
                match.start() <= cell.end < match.end()
                and cell.end < len(value)
                and value[cell.end] == "|"
                and value[match.start() : cell.end].count("(")
                == value[match.start() : cell.end].count(")")
                and value[match.start() : cell.end].count("[")
                == value[match.start() : cell.end].count("]")
                for cell in cell_ranges
            )
            if outside_delimiter:
                continue
            signature.append((match.start(), match.end(), match.group(0)))
    for start, end in embedded_declaration_ranges(value):
        if not any(start <= cell.end < end and value[cell.end:cell.end + 1] == "|"
                   for cell in cell_ranges):
            signature.append((start, end, value[start:end]))
    for match in matching_rules(value, container="inline"):
        if match.action == "preserve" and not any(start <= match.start and end >= match.end for start, end, _ in signature):
            signature.append((match.start, match.end, value[match.start:match.end]))
    signature.sort(key=lambda item: (item[0], item[1], item[2]))
    return tuple(item[2] for item in signature)
