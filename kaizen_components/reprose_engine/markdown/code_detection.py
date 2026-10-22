"""Decide whether text is rewriteable prose or functional code, declaration, formula, or link."""

from __future__ import annotations

from ..classification.catalog import active_catalog, pattern as content_pattern

import re
from ..classification.ownership import preserved_file, preserved_line
from .cpp_patterns import (
    _CPP_BARYCENTRIC_CONTACT_MAPPING_RE,
    _CPP_BASE_FRAGMENT_RE,
    _CPP_BRACED_TYPE_DECL_RE,
    _CPP_BRACED_VALUE_FRAGMENT_RE,
    _CPP_CALLBACK_ARGUMENT_LIST_RE,
    _CPP_EMBEDDED_ASSIGNMENT_CALL_RE,
    _CPP_EMBEDDED_BOOL_VISITOR_SIGNATURE_RE,
    _CPP_EMBEDDED_CALL_ASSIGNMENT_RE,
    _CPP_EMBEDDED_CALL_CHAIN_RE,
    _CPP_EMBEDDED_FUNCTION_TYPE_SIGNATURE_RE,
    _CPP_EMBEDDED_MAX_CALL_RE,
    _CPP_EMBEDDED_MEMBER_ASSIGNMENT_ARITHMETIC_RE,
    _CPP_EMBEDDED_SHORT_SYMBOLIC_ARITHMETIC_RE,
    _CPP_EMBEDDED_SYMBOLIC_RELATION_RE,
    _CPP_EMBEDDED_WHILE_CALL_EXAMPLE_RE,
    _CPP_FLATTENED_BUFFER_EXAMPLE_TAIL_RE,
    _CPP_FLATTENED_CONSTRUCTOR_DEFINITION_RE,
    _CPP_FLATTENED_LABELED_FOR_EXAMPLE_RE,
    _CPP_FLATTENED_LABELED_THREAD_EXAMPLE_RE,
    _CPP_FLATTENED_MEMBER_CALL_EXAMPLE_RE,
    _CPP_FLATTENED_RETURN_SIGNATURE_RE,
    _CPP_FLATTENED_TEMPLATE_STATIC_CAST_RE,
    _CPP_FLATTENED_TERNARY_DECLARATIONS_RE,
    _CPP_FLATTENED_USING_STRUCT_EXAMPLE_RE,
    _CPP_FUNCTION_TAIL_FRAGMENT_RE,
    _CPP_INHERITANCE_EDGE_RE,
    _CPP_LABELED_SIGNATURES_RE,
    _CPP_LEADING_QUALIFIED_ASSIGNMENT_RE,
    _CPP_LINKED_CONST_DECLARATION_RE,
    _CPP_MALFORMED_CALL_STATEMENT_RE,
    _CPP_PARAMETER_TAIL_FRAGMENT_RE,
    _CPP_PARTIAL_TYPE_DECL_RE,
    _CPP_PREFIXED_MANAGED_ARRAY_TYPE_RE,
    _CPP_SPECIALIZATION_FRAGMENT_RE,
    _CPP_TEMPLATE_QUALIFIED_IDENTIFIER_RE,
    _CPP_TEMPLATE_TYPE_HEAD_RE,
    _CPP_VARIABLE_DECL_FRAGMENT_RE,
    _DECLARATION_FRAGMENT_RE,
    _FLATTENED_NAMESPACE_ENUM_RE,
    _FLATTENED_NESTED_NAMESPACE_FUNCTION_RE,
    _FLATTENED_SINGLE_NAMESPACE_SHIFT_OPERATOR_RE,
    _HEX_FLOAT_RE,
)
from .document_model import _PROSE_RUN_WORDS, _WORD_RE
from .declaration_syntax import (
    _balanced_end,
    _declaration_evidence,
    embedded_declaration_ranges,
    is_function_head_fragment,
    is_operator_signature,
    is_parenthesized_parameter_fragment,
    is_standalone_function_declaration,
)
from .doxygen_scan import _starts_known_doxygen_word_command
from .link_scanner import _link_data, _visible_markdown_text
from .block_patterns import (
    _CODE_PREFIX_RE,
    _LOWERCASE_MACRO_RE,
    _MACRO_LINE_RE,
    _PRIMITIVE_TYPE_TOKEN_RE,
    _QUOTED_METADATA_RE,
    _REFERENCE_DEF_RE,
    _STANDARD_ATTRIBUTION_RE,
)
from .text_scanning import _merge_ranges


_SIGNATURE_SPECIFIER_RE = content_pattern("cpp.markdown.signature_specifier_re")
_SIGNATURE_TYPE_RE = content_pattern("cpp.markdown.signature_type_re")
_SIGNATURE_NAME_RE = content_pattern("cpp.markdown.signature_name_re")
_SIGNATURE_TAIL_RE = content_pattern("cpp.markdown.signature_tail_re")
_FLATTENED_CLASS_BODY_RE = content_pattern("cpp.markdown.flattened_class_body_re")
_FLATTENED_NAMESPACE_BODY_RE = content_pattern("cpp.markdown.flattened_namespace_body_re")
_ACCESS_LABELLED_INITIALIZER_RE = content_pattern("cpp.markdown.access_labelled_initializer_re")


def _eligible_visible_prose(value: str) -> bool:
    """Match the verifier's Gate-B-sized visible prose eligibility."""

    visible = _visible_markdown_text(value)
    return (
        sum(1 for _ in _WORD_RE.finditer(visible)) >= _PROSE_RUN_WORDS
        and not _is_functional_line(visible)
    )


def _is_functional_path(rel: str) -> bool:
    return preserved_file(rel)


def _is_link_only(value: str) -> bool:
    links = [link for link in _link_data(value) if link.complete]
    if not links:
        return False
    cursor = 0
    for link in links:
        if content_pattern("cpp.predicate.2bfca266f33b3688").fullmatch(value[cursor : link.start]) is None:
            return False
        cursor = link.end
    return content_pattern("cpp.predicate.2bfca266f33b3688").fullmatch(value[cursor:]) is not None


def _is_cpp_signature(value: str) -> bool:
    if _is_signature_text(value):
        return True
    # Linked type names can carry the same syntax evidence as plain identifiers.
    linked_expression = False
    for link in reversed(_link_data(value)):
        if (link.complete and link.form == "inline" and not link.is_image
                and value[link.label_start:link.label_end].strip()):
            label = value[link.label_start:link.label_end]
            linked_expression |= _SIGNATURE_NAME_RE.fullmatch(label.strip()) is None
            value = value[:link.start] + label + value[link.end:]
    # A linked call can be a declarator, but a call mention does not own its prose tail.
    return (not linked_expression or _CODE_PREFIX_RE.match(value.strip()) is not None) and _is_signature_text(value)


def _is_signature_text(value: str) -> bool:
    stripped = value.strip()
    if not stripped or "(" not in stripped or ")" not in stripped:
        return False
    if stripped.endswith((".", "!", "?")):
        return False
    if content_pattern("cpp.predicate.0d4d7342a5785fc2").match(stripped):
        return False
    head_end = _template_head_end(stripped)
    if head_end is not None:
        remainder = stripped[head_end:].lstrip("> \t")
        return bool(remainder) and _is_cpp_signature(remainder)
    prefix = _CODE_PREFIX_RE.match(stripped)
    if prefix and prefix.groupdict().get("initializer"):
        return True
    if prefix or content_pattern("cpp.predicate.517fc7e6f58c5562").match(stripped):
        opening = stripped.index("(")
        closing = _balanced_end(stripped, opening, "(", ")")
        if closing is not None and _declaration_evidence(
            stripped[:opening], stripped[opening + 1:closing - 1], stripped[closing:],
        ):
            return True
        # Exports may omit nested function-type punctuation; require source-syntax evidence.
        parameter_end = closing - 1 if closing is not None else stripped.rfind(")")
        parameters = stripped[opening + 1:parameter_end]
        key = "cpp.markdown.exported_parameters_re"
        return key in active_catalog().patterns and content_pattern(key).fullmatch(parameters) is not None
    if content_pattern("cpp.predicate.d8eb0af33bcf4b48").match(stripped):
        return is_operator_signature(stripped)
    before, _, tail = stripped.partition("(")
    before = before.strip()
    if content_pattern("cpp.predicate.24610bf57b5f5bb4").fullmatch(before):
        return True
    return _is_typed_signature_head(before) and _SIGNATURE_TAIL_RE.fullmatch(tail) is not None


def _template_head_end(value: str) -> int | None:
    """Return the index just past a leading ``template<...>`` head, matching nested brackets."""

    match = content_pattern("cpp.predicate.84c8af4f90f1c254").match(value)
    if match is None:
        return None
    depth = 1
    for index in range(match.end(), len(value)):
        if value[index] == "<":
            depth += 1
        elif value[index] == ">":
            depth -= 1
            if depth == 0:
                return index + 1
    return None


def _is_typed_signature_head(before: str) -> bool:
    """Accept ``<type tokens> <name>`` only when the tokens carry C++ evidence.

    Every token before the name must be a specifier, a primitive, an API macro, or a
    capitalized or qualified identifier, and the head must show a template argument
    list, a qualification, a reference or pointer, or a specifier.  Plain English such
    as ``Returns the location`` fails both tests.
    """

    flat = before
    while True:
        reduced = re.sub(r"<[^<>()]*>", " ", flat)
        if reduced == flat:
            break
        flat = reduced
    if "<" in flat or ">" in flat:
        return False
    tokens = re.sub(r"\s*::\s*", "::", flat).split()
    if len(tokens) < 2:
        return False
    name = tokens[-1]
    if not (_SIGNATURE_NAME_RE.fullmatch(name) or name.startswith("operator")):
        return False
    evidence = any(signal in before for signal in ("<", "::", "&", "*"))
    for token in tokens[:-1]:
        token = token.rstrip("&*")
        if not token:
            continue
        if _SIGNATURE_SPECIFIER_RE.fullmatch(token):
            evidence = True
            continue
        if _SIGNATURE_TYPE_RE.fullmatch(token) is None:
            return False
    return evidence


def _is_formula(value: str) -> bool:
    stripped = value.strip()
    if (stripped.startswith("$$") and stripped.endswith("$$")) or (
        stripped.startswith("\\[") and stripped.endswith("\\]")
    ):
        return True
    if content_pattern("cpp.predicate.d0af9566c5dc0102").fullmatch(stripped):
        return True
    if _HEX_FLOAT_RE.fullmatch(stripped):
        return True
    if _mathematical_alternative_ranges(stripped) == [(0, len(stripped))]:
        return True
    if content_pattern("cpp.formula.series").fullmatch(stripped):
        return True
    return bool(content_pattern("cpp.formula.operations").fullmatch(stripped))


def _has_balanced_braces(value: str) -> bool:
    depth = 0
    saw_open = False
    quote: str | None = None
    escaped = False
    for char in value:
        if quote is not None:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == quote:
                quote = None
            continue
        if char in {'"', "'"}:
            quote = char
        elif char == "{":
            saw_open = True
            depth += 1
        elif char == "}":
            depth -= 1
            if depth < 0:
                return False
    return saw_open and depth == 0 and quote is None


def _is_flattened_declaration(value: str) -> bool:
    if _FLATTENED_NAMESPACE_ENUM_RE.fullmatch(
        value
    ) or _FLATTENED_NESTED_NAMESPACE_FUNCTION_RE.fullmatch(
        value
    ) or _FLATTENED_SINGLE_NAMESPACE_SHIFT_OPERATOR_RE.fullmatch(value):
        return True
    if content_pattern("cpp.predicate.42e8f87b74fc7b80").match(value):
        return bool(content_pattern("cpp.predicate.95be4fb54b1a71cd").search(value) and _has_balanced_braces(value))
    if content_pattern("cpp.predicate.6661b3889abb9980").match(value):
        if not (content_pattern("cpp.predicate.95be4fb54b1a71cd").search(value) and _has_balanced_braces(value)):
            return False
        body = value[value.find("{") + 1 : value.rfind("}")].strip()
        return bool(content_pattern("cpp.predicate.cc4306a104905ecd").search(body) or _is_cpp_signature(body))
    return bool(
        content_pattern("cpp.predicate.7ad9a80aa29a7e5d").match(value)
        and content_pattern("cpp.predicate.adf0cb6107f11371").search(value)
        and (value.endswith(";") or _has_balanced_braces(value))
    )


def _is_cpp_declaration_fragment(value: str) -> bool:
    """Recognize incomplete but still functional C++ declaration text.

    API reference tables sometimes flatten one declaration across cells or lines.
    Those fragments are source syntax even when they are not complete enough
    for the ordinary signature parser.  Keep this parser-side classifier
    deliberately anchored so narrative uses of words such as ``union`` or
    ``template`` remain prose.
    """

    stripped = value.strip()
    if (is_standalone_function_declaration(stripped) or is_function_head_fragment(stripped)
            or is_parenthesized_parameter_fragment(stripped)):
        return True
    if any(
        pattern.fullmatch(stripped) is not None
        for pattern in (
            _CPP_TEMPLATE_TYPE_HEAD_RE,
            _CPP_PARTIAL_TYPE_DECL_RE,
            _CPP_BRACED_TYPE_DECL_RE,
            _CPP_LABELED_SIGNATURES_RE,
            _CPP_CALLBACK_ARGUMENT_LIST_RE,
            _CPP_PARAMETER_TAIL_FRAGMENT_RE,
            _CPP_FUNCTION_TAIL_FRAGMENT_RE,
            _CPP_FLATTENED_CONSTRUCTOR_DEFINITION_RE,
            _CPP_FLATTENED_TEMPLATE_STATIC_CAST_RE,
            _CPP_SPECIALIZATION_FRAGMENT_RE,
            _CPP_VARIABLE_DECL_FRAGMENT_RE,
            _CPP_BRACED_VALUE_FRAGMENT_RE,
            _CPP_BASE_FRAGMENT_RE,
        )
    ):
        return True
    return bool(
        stripped.startswith("namespace ")
        and "{" in stripped
        and stripped.endswith("}")
        and content_pattern("cpp.predicate.e44f15dab14a71e7").search(stripped)
        and any(signal in stripped for signal in (",", "=", "::", "<"))
    )


def _is_arithmetic_expression(value: str) -> bool:
    """Recognize arithmetic atoms/calls without treating adjacent English as operands."""
    expression = content_pattern("cpp.arithmetic.expression")
    inner = content_pattern("cpp.arithmetic.inner")
    reduced = value.strip()
    subtraction = "-" in reduced and bool(content_pattern("cpp.arithmetic.subtraction").search(reduced))
    if (not content_pattern("cpp.predicate.c15d8f7083727582").search(reduced) and not subtraction) or any(mark in reduced for mark in "\r\n"):
        return False
    while "(" in reduced or ")" in reduced:
        match = inner.search(reduced)
        if match is None:
            return False
        arguments = match["body"].split(",") if match["callee"] else [match["body"]]
        if not (match["callee"] and not match["body"].strip()) and any(
            expression.fullmatch(argument.strip()) is None for argument in arguments
        ):
            return False
        reduced = reduced[:match.start()] + "V" + reduced[match.end():]
    return expression.fullmatch(reduced) is not None


def _mathematical_alternative_ranges(value: str) -> list[tuple[int, int]]:
    """Keep an exact arithmetic choice; ordinary narrative alternatives stay prose."""
    ranges = []
    for match in content_pattern("cpp.predicate.cc77a281dc3c1e22").finditer(value):
        start = match.start()
        if ranges and start < ranges[-1][1]:
            continue
        end = _balanced_end(value, start, "(", ")")
        if end is None or not _is_arithmetic_expression(value[start + 1:end - 1]):
            continue
        alternative_end = end
        while (join := content_pattern("cpp.predicate.fdb88788abf5d1d2").match(value[alternative_end:])) is not None:
            next_start = alternative_end + join.end()
            next_end = _balanced_end(value, next_start, "(", ")")
            if next_end is None or not _is_arithmetic_expression(value[next_start + 1:next_end - 1]):
                break
            alternative_end = next_end
        if alternative_end != end:
            ranges.append((start, alternative_end))
    return ranges


def _pragma_invocation_ranges(value: str) -> list[tuple[int, int]]:
    """Keep complete pragma string arguments source-owned, including escaped prose."""

    ranges = []
    for match in content_pattern("cpp.predicate.d17938975fbd1a8a").finditer(value):
        end = _balanced_end(value, match.end() - 1, "(", ")")
        if end is None:
            continue
        argument = value[match.end():end - 1]
        if content_pattern("cpp.predicate.95a7eb5e5dfdd5f6").fullmatch(argument) is not None:
            ranges.append((match.start(), end))
    return ranges


def _version_aside_ranges(value: str) -> list[tuple[int, int]]:
    """Keep acronym/version bytes owned while allowing an independent prose tail."""

    ranges = []
    for match in content_pattern("cpp.predicate.41dc0a90892e26aa").finditer(value):
        tail = value[match.end():]
        if tail.startswith((" ", "\t")) and _eligible_visible_prose(tail):
            ranges.append(match.span())
    return ranges


def _cpp_statement_ranges(value: str) -> list[tuple[int, int]]:
    """Return narrow source-owned C++ statement/example ranges."""

    ranges = [
        match.span()
        for pattern in (
            _CPP_TEMPLATE_QUALIFIED_IDENTIFIER_RE,
            _CPP_EMBEDDED_ASSIGNMENT_CALL_RE,
            _CPP_EMBEDDED_CALL_ASSIGNMENT_RE,
            _CPP_LEADING_QUALIFIED_ASSIGNMENT_RE,
            _CPP_MALFORMED_CALL_STATEMENT_RE,
            _CPP_LINKED_CONST_DECLARATION_RE,
            _CPP_FLATTENED_RETURN_SIGNATURE_RE,
            _CPP_EMBEDDED_MAX_CALL_RE,
            _CPP_EMBEDDED_WHILE_CALL_EXAMPLE_RE,
            _CPP_EMBEDDED_CALL_CHAIN_RE,
            _CPP_EMBEDDED_BOOL_VISITOR_SIGNATURE_RE,
            _CPP_EMBEDDED_FUNCTION_TYPE_SIGNATURE_RE,
            _CPP_EMBEDDED_SYMBOLIC_RELATION_RE,
            _CPP_EMBEDDED_SHORT_SYMBOLIC_ARITHMETIC_RE,
            _CPP_EMBEDDED_MEMBER_ASSIGNMENT_ARITHMETIC_RE,
            _CPP_FLATTENED_BUFFER_EXAMPLE_TAIL_RE,
        )
        for match in pattern.finditer(value)
    ]
    return _merge_ranges([
        *ranges, *embedded_declaration_ranges(value),
        *_mathematical_alternative_ranges(value), *_pragma_invocation_ranges(value),
        *_version_aside_ranges(value),
    ])


def _is_functional_line(value: str) -> bool:
    stripped = value.strip()
    if not stripped:
        return True
    if preserved_line(stripped):
        return True
    if _REFERENCE_DEF_RE.match(value):
        return True
    if content_pattern("cpp.predicate.da3aae3d4cc042eb").fullmatch(value):
        return True
    if stripped.startswith(("/", "./", "../", "```", "~~~")):
        return True
    if stripped.startswith("\\") and not _starts_known_doxygen_word_command(stripped):
        return True
    if content_pattern("cpp.predicate.743dd3e0479e93f1").match(stripped):
        return True
    # A ``template<`` head, a flattened class body, or an access-labelled member
    # initializer is source syntax even when inline scanning cut the line into fragments.
    if content_pattern("cpp.predicate.84c8af4f90f1c254").match(stripped):
        return True
    if _FLATTENED_CLASS_BODY_RE.match(stripped) or _FLATTENED_NAMESPACE_BODY_RE.match(stripped):
        return True
    if _ACCESS_LABELLED_INITIALIZER_RE.match(stripped) and any(
        signal in stripped for signal in ("{", ";", ") :")
    ):
        return True
    if _cpp_statement_ranges(stripped) == [(0, len(stripped))]:
        return True
    if _CPP_INHERITANCE_EDGE_RE.fullmatch(stripped):
        return True
    if _CPP_PREFIXED_MANAGED_ARRAY_TYPE_RE.fullmatch(stripped):
        return True
    if (
        _CPP_FLATTENED_USING_STRUCT_EXAMPLE_RE.fullmatch(stripped)
        or _CPP_FLATTENED_MEMBER_CALL_EXAMPLE_RE.fullmatch(stripped)
        or _CPP_FLATTENED_LABELED_FOR_EXAMPLE_RE.fullmatch(stripped)
        or _CPP_FLATTENED_TERNARY_DECLARATIONS_RE.fullmatch(stripped)
        or _CPP_FLATTENED_LABELED_THREAD_EXAMPLE_RE.fullmatch(stripped)
    ):
        return True
    if content_pattern("cpp.predicate.891751a3e17b199f").match(stripped) or content_pattern("cpp.predicate.12c4e01348f65619").match(stripped):
        return True
    if content_pattern("cpp.predicate.9a8d0adac02a793c").fullmatch(stripped):
        return True
    if content_pattern("cpp.predicate.87970f2482e26fde").fullmatch(stripped):
        return True
    if _CPP_BARYCENTRIC_CONTACT_MAPPING_RE.fullmatch(stripped):
        return True
    if content_pattern("cpp.predicate.283a0cc780fa68b8").fullmatch(stripped):
        return True
    if stripped in {"{", "}", "};"} or _DECLARATION_FRAGMENT_RE.fullmatch(stripped):
        return True
    if (
        _MACRO_LINE_RE.match(stripped)
        and not any(start == 0 for start, _ in _version_aside_ranges(stripped))
    ) or _LOWERCASE_MACRO_RE.fullmatch(stripped):
        return True
    if (
        _is_cpp_signature(stripped)
        or _is_cpp_declaration_fragment(stripped)
        or _is_formula(stripped)
        or _is_link_only(stripped)
        or _is_flattened_declaration(stripped)
    ):
        return True
    if content_pattern("cpp.predicate.de2df5cae2a75884").fullmatch(stripped):
        return True
    if content_pattern("cpp.predicate.43e9908ea0c5bd36").fullmatch(stripped) and any(
        char.isupper() for char in stripped[1:]
    ):
        return True
    return False


def _rewriteable_visible_label_ranges(source: str) -> tuple[tuple[int, int], ...]:
    """Return all non-identity visible labels when the whole unit qualifies."""

    if not _eligible_visible_prose(source):
        return ()
    return tuple(
        (link.label_start, link.label_end)
        for link in _link_data(source)
        if link.label_is_rewriteable
    )
