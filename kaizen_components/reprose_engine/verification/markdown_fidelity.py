"""Report malformed Markdown and multiline inline constructs a rewrite introduced or broke."""

from __future__ import annotations

import re
from collections.abc import Sequence
from .cpp_patterns import (
    _TABLE_BARYCENTRIC_CONTACT_MAPPING_RE,
    _TABLE_COMMA_EXPRESSION_RE,
    _TABLE_TERNARY_EXPRESSION_RE,
)
from .markdown_patterns import _FENCE_OPEN_RE
from .prose_patterns import _TABLE_DEPRECATION_PROSE_RE, _TECH_IDENTIFIER_RE
from .owned_ranges import (
    _markdown_owned_ranges,
    _shared_table_cell_ranges,
    _verification_container_view,
)
from .text_signatures import _embedded_functional_statement_signature
from .text_signature_spans import (
    _matching_markdown_bracket,
    _matching_parenthesis,
    _multiline_code_signature,
    _verifier_inline_code_ranges,
)
from .unicode_security import _is_escaped_character
from .verdicts import Finding, _finding


_TABLE_QUEUE_DESCRIPTION_PROSE_RE = re.compile(
    r"[ \t]*Fast,[ \t]+transactionally-safe[ \t]+"
    r"multi-producer/single-consumer[ \t]+unbounded[ \t]+"
    r"concurrent[ \t]+queue\.[ \t]*"
)
_TABLE_VALUE_CLAUSE_PROSE_RE = re.compile(
    rf"[ \t]*{_TECH_IDENTIFIER_RE.pattern},[ \t]+at[ \t]+"
    r"[+-]?[0-9]+(?:\.[0-9]+)?,[ \t]+now[ \t]+causes[ \t]+"
    rf"{_TECH_IDENTIFIER_RE.pattern}[ \t]+to[ \t]+[a-z]+[ \t]+rather[ \t]+than[ \t]+"
    rf"{_TECH_IDENTIFIER_RE.pattern}[ \t]+at[ \t]+"
    r"[+-]?[0-9]+(?:\.[0-9]+)?\.[ \t]*"
)


def _multiline_link_signature(
    text: str,
) -> tuple[tuple[str, bool, str, str], ...]:
    signature: list[tuple[str, bool, str, str]] = []
    for owned in _markdown_owned_ranges(text):
        if owned.kind != "paragraph" or owned.line_index == owned.line_end_index:
            continue
        value = text[owned.start : owned.end]
        code_ranges = tuple(
            (start, end)
            for start, end, _width, _content in _verifier_inline_code_ranges(value)
        )
        index = 0
        while index < len(value):
            image = value.startswith("![", index)
            bracket_start = index + 1 if image else index
            if (
                bracket_start >= len(value)
                or value[bracket_start] != "["
                or _is_escaped_character(value, bracket_start)
                or any(start <= bracket_start < end for start, end in code_ranges)
            ):
                index += 1
                continue
            label_end = _matching_markdown_bracket(
                value, bracket_start, code_ranges=code_ranges
            )
            if label_end is None:
                index = bracket_start + 1
                continue
            label = value[bracket_start + 1 : label_end]
            after = label_end + 1
            while after < len(value) and value[after] in " \t\r\n":
                after += 1
            kind = "shortcut"
            target = label
            syntax_end = label_end + 1
            if after < len(value) and value[after] == "(":
                destination_end = _matching_parenthesis(value, after)
                if destination_end is not None:
                    kind = "inline"
                    target = value[after + 1 : destination_end]
                    syntax_end = destination_end + 1
            elif after < len(value) and value[after] == "[":
                reference_end = _matching_markdown_bracket(
                    value, after, code_ranges=code_ranges
                )
                if reference_end is not None:
                    kind = "reference"
                    target = value[after + 1 : reference_end]
                    syntax_end = reference_end + 1
            syntax = value[index:syntax_end]
            if "\n" in syntax or "\r" in syntax:
                # Visible labels are prose when the source parser exposes a
                # copyright-eligible label.  The link kind, image marker, and
                # destination/reference identity remain exact.  Collapsed and
                # shortcut references use the visible label as their target,
                # so that label remains protected.
                protected_label = ""
                protected_target = target
                if kind == "shortcut" or (kind == "reference" and not target):
                    protected_label = label
                    protected_target = label
                signature.append(
                    (kind, image, protected_label, protected_target)
                )
            index = max(syntax_end, bracket_start + 1)
    return tuple(signature)


def _unmatched_reference_tail_signature(
    text: str,
) -> tuple[tuple[bool, str], ...]:
    """Freeze malformed link/reference openers through their owned tail.

    A complete link or image label followed only by optional horizontal
    whitespace and an unclosed ``[`` or ``(`` is not ordinary bracket prose:
    it is a malformed reference or inline link whose identity/destination
    otherwise leaks into editable prose.  The signature is derived from
    pristine Markdown ranges, skips escaped/code-owned delimiters, and protects
    the exact remainder of the paragraph, heading, or cell.  Balanced links
    and a lone unmatched bracket or parenthesis are deliberately outside this
    rule.
    """

    signature: list[tuple[bool, str]] = []
    for owned in _markdown_owned_ranges(text):
        value = text[owned.start : owned.end]
        code_ranges = tuple(
            (start, end)
            for start, end, _width, _content in _verifier_inline_code_ranges(value)
        )
        index = 0
        while index < len(value):
            image = value.startswith("![", index)
            bracket_start = index + 1 if image else index
            if (
                bracket_start >= len(value)
                or value[bracket_start] != "["
                or _is_escaped_character(value, bracket_start)
                or any(
                    start <= bracket_start < end
                    for start, end in code_ranges
                )
            ):
                index += 1
                continue
            label_end = _matching_markdown_bracket(
                value, bracket_start, code_ranges=code_ranges
            )
            if label_end is None:
                index = bracket_start + 1
                continue
            after = label_end + 1
            while after < len(value) and value[after] in " \t":
                after += 1
            if (
                after >= len(value)
                or value[after] not in "[("
                or _is_escaped_character(value, after)
                or any(start <= after < end for start, end in code_ranges)
            ):
                index = label_end + 1
                continue
            if value[after] == "[":
                syntax_end = _matching_markdown_bracket(
                    value, after, code_ranges=code_ranges
                )
            else:
                syntax_end = _matching_parenthesis(value, after)
            if syntax_end is None:
                signature.append((image, value[index:]))
                break
            index = syntax_end + 1
    return tuple(signature)


def _table_delimiter_positions(value: str) -> tuple[int, ...]:
    """Return only pipe positions the shared lexer treats as cell boundaries."""

    ranges = _shared_table_cell_ranges(value)
    if ranges is None:
        return ()
    gaps = [(0, ranges[0][0])]
    gaps.extend(
        (left[1], right[0])
        for left, right in zip(ranges, ranges[1:])
    )
    gaps.append((ranges[-1][1], len(value)))
    return tuple(
        index
        for start, end in gaps
        for index in range(start, end)
        if value[index] == "|" and not _is_escaped_character(value, index)
    )


def _matching_code_group(
    value: str, start: int, opening: str, closing: str
) -> int | None:
    """Match a code group while ignoring quoted string/character contents."""

    depth = 1
    quote: str | None = None
    index = start + 1
    while index < len(value):
        character = value[index]
        if quote is not None:
            if character == "\\":
                index += 2
                continue
            if character == quote:
                quote = None
            index += 1
            continue
        if character in {'"', "'"}:
            quote = character
        elif character == opening:
            depth += 1
        elif character == closing:
            depth -= 1
            if depth == 0:
                return index
        index += 1
    return None


def _table_angle_group_expression(
    content: str,
    opening: int,
    closing: int,
    delimiters: Sequence[int],
) -> str | None:
    """Return a whole-cell technical angle expression split by a pipe.

    A bare angle pair in narrative is too ambiguous to protect on its own.
    Require the same boundary evidence used by table ownership: the angle group
    must cross a physical delimiter and the complete would-be cell must be a
    compact identifier expression.  Uppercase/type-like heads may end at the
    closing angle; lowercase comparison chains require a trailing operand.
    """

    if not any(opening < delimiter < closing for delimiter in delimiters):
        return None
    left_boundary = max(
        (delimiter for delimiter in delimiters if delimiter < opening),
        default=-1,
    )
    right_boundary = min(
        (delimiter for delimiter in delimiters if delimiter > closing),
        default=len(content),
    )
    cell_start = left_boundary + 1
    cell_end = right_boundary
    while cell_start < opening and content[cell_start] in " \t":
        cell_start += 1
    while cell_end > closing + 1 and content[cell_end - 1] in " \t":
        cell_end -= 1

    left = content[cell_start:opening].strip()
    right = content[closing + 1 : cell_end].strip()
    identifier = r"[A-Za-z_][A-Za-z0-9_:]*"
    if re.fullmatch(identifier, left) is None:
        return None
    if right and re.fullmatch(identifier, right) is None:
        return None
    type_head = left.rsplit("::", 1)[-1]
    if not right and not type_head[:1].isupper():
        return None

    inner = content[opening + 1 : closing]
    if re.fullmatch(r"[A-Za-z0-9_:.<>,*&+/%!?=()\[\]{}| \t-]+", inner) is None:
        return None
    if re.search(r"[A-Za-z0-9_]", inner) is None:
        return None
    return content[cell_start:cell_end]


def _table_overflow_technical_signature(
    text: str,
) -> tuple[tuple[str, str], ...]:
    """Protect technical expressions split by a table delimiter.

    The shared table lexer intentionally defines Markdown cell geometry.  This
    independent layer catches code-shaped overflow forms that must not be
    treated as unrelated narrative cells: balanced grouping/cast/brace/bracket
    expressions, complete ternaries, and comma expressions whose middle
    operator is an unescaped table delimiter.
    """

    signature: list[tuple[str, str]] = []
    fence: tuple[str, int] | None = None
    for line_with_ending in text.splitlines(keepends=True):
        body = line_with_ending.rstrip("\r\n")
        _content_start, content, _container_key, indented = (
            _verification_container_view(body)
        )
        if fence is not None:
            character, minimum = fence
            if re.fullmatch(
                rf" {{0,3}}{re.escape(character)}{{{minimum},}}[ \t]*",
                content,
            ):
                fence = None
            continue
        opening = _FENCE_OPEN_RE.match(content)
        if opening is not None:
            marker = opening.group(2)
            fence = (marker[0], len(marker))
            continue
        if indented:
            continue
        delimiters = _table_delimiter_positions(content)
        if not delimiters:
            continue
        cell_ranges = _shared_table_cell_ranges(content)
        if cell_ranges is not None:
            for start, end in cell_ranges:
                cell = content[start:end].strip()
                if _TABLE_BARYCENTRIC_CONTACT_MAPPING_RE.fullmatch(cell):
                    signature.append(("barycentric-contact-map", cell))
        code_ranges = tuple(
            (start, end)
            for start, end, _width, _code in _verifier_inline_code_ranges(content)
        )
        group_pairs = {"(": ")", "{": "}", "[": "]"}
        index = 0
        while index < len(content):
            opening_character = content[index]
            if opening_character not in group_pairs or any(
                start <= index < end for start, end in code_ranges
            ):
                index += 1
                continue
            close = _matching_code_group(
                content,
                index,
                opening_character,
                group_pairs[opening_character],
            )
            if close is None:
                index += 1
                continue
            if any(index < delimiter < close for delimiter in delimiters):
                expression_start = index
                while expression_start > 0 and (
                    content[expression_start - 1].isalnum()
                    or content[expression_start - 1] in "_:.><-"
                ):
                    expression_start -= 1
                signature.append(
                    (
                        f"group-{opening_character}",
                        content[expression_start : close + 1],
                    )
                )
            index = close + 1
        index = 0
        while index < len(content):
            if content[index] != "<" or any(
                start <= index < end for start, end in code_ranges
            ):
                index += 1
                continue
            close = _matching_code_group(content, index, "<", ">")
            if close is None or any(
                start < close + 1 and index < end
                for start, end in code_ranges
            ):
                index += 1
                continue
            expression = _table_angle_group_expression(
                content, index, close, delimiters
            )
            if expression is not None:
                signature.append(("group-<", expression))
            index = close + 1
        for match in _TABLE_TERNARY_EXPRESSION_RE.finditer(content):
            start, end = match.span(1)
            pipe = content.find("|", start, end)
            if pipe in delimiters:
                signature.append(("ternary", match.group(1)))
        for match in _TABLE_COMMA_EXPRESSION_RE.finditer(content):
            start, end = match.span(1)
            pipe = content.find("|", start, end)
            if pipe in delimiters:
                # A deprecation notice is not a bitwise/comma expression across columns.
                if _TABLE_DEPRECATION_PROSE_RE.match(content, pipe + 1):
                    continue
                # Only a complete raw description cell establishes these prose forms.
                if any(
                    cell_start == pipe + 1
                    and (
                        _TABLE_QUEUE_DESCRIPTION_PROSE_RE.fullmatch(content[cell_start:cell_end])
                        or _TABLE_VALUE_CLAUSE_PROSE_RE.fullmatch(content[cell_start:cell_end])
                    )
                    for cell_start, cell_end in cell_ranges or ()
                ):
                    continue
                signature.append(("comma", match.group(1)))
    return tuple(signature)


def _malformed_markdown_fidelity_findings(
    source: str, candidate: str
) -> list[Finding]:
    findings: list[Finding] = []
    source_statements = _embedded_functional_statement_signature(source)
    candidate_statements = _embedded_functional_statement_signature(candidate)
    if source_statements != candidate_statements:
        findings.append(
            _finding(
                "FID",
                "FID_FUNCTIONAL_CODE_PATCH",
                "An embedded source assignment or call statement changed.",
                source_count=len(source_statements),
                candidate_count=len(candidate_statements),
            )
        )
    source_references = _unmatched_reference_tail_signature(source)
    candidate_references = _unmatched_reference_tail_signature(candidate)
    if source_references != candidate_references:
        findings.append(
            _finding(
                "MD",
                "MD_MALFORMED_REFERENCE_DRIFT",
                "A malformed link/reference/image opener or its protected tail changed.",
                source_count=len(source_references),
                candidate_count=len(candidate_references),
            )
        )
    source_overflow = _table_overflow_technical_signature(source)
    candidate_overflow = _table_overflow_technical_signature(candidate)
    if source_overflow != candidate_overflow:
        findings.append(
            _finding(
                "FID",
                "FID_TABLE_TECHNICAL_EXPRESSION_DRIFT",
                "A technical expression split by table geometry changed.",
                source_count=len(source_overflow),
                candidate_count=len(candidate_overflow),
                source_signature=source_overflow,
                candidate_signature=candidate_overflow,
            )
        )
    return findings


def _multiline_inline_fidelity_findings(
    source: str, candidate: str
) -> list[Finding]:
    findings: list[Finding] = []
    source_code = _multiline_code_signature(source)
    candidate_code = _multiline_code_signature(candidate)
    if source_code != candidate_code:
        findings.append(
            _finding(
                "FID",
                "FID_MULTILINE_INLINE_CODE_DRIFT",
                "Multiline inline-code contents or exact backtick runs changed.",
                source_count=len(source_code),
                candidate_count=len(candidate_code),
            )
        )
    source_links = _multiline_link_signature(source)
    candidate_links = _multiline_link_signature(candidate)
    if source_links != candidate_links:
        findings.append(
            _finding(
                "FID",
                "FID_MULTILINE_LINK_DRIFT",
                "Multiline link targets, kinds, protected labels, or sequence changed.",
                source_count=len(source_links),
                candidate_count=len(candidate_links),
            )
        )
    return findings
