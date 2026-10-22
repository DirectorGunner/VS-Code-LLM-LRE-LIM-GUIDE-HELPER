"""Compiled patterns recognising C++ and flattened-declaration syntax inside prose."""

from __future__ import annotations

from ..classification.catalog import pattern as content_pattern

import re


_DECLARATION_FRAGMENT_RE = content_pattern("cpp.markdown.declaration_fragment_re")


_FLATTENED_NAMESPACE_ENUM_RE = content_pattern("cpp.markdown.flattened_namespace_enum_re")


_CPP_IDENTIFIER_PATTERN = r"[A-Za-z_][A-Za-z0-9_]*"


_CPP_QUALIFIED_IDENTIFIER_PATTERN = (
    rf"{_CPP_IDENTIFIER_PATTERN}(?:::{_CPP_IDENTIFIER_PATTERN})*"
)


_CPP_INHERITANCE_EDGE_RE = content_pattern("cpp.markdown.cpp_inheritance_edge_re")


_CPP_TEMPLATE_ARGUMENT_PATTERN = (
    rf"(?:{_CPP_QUALIFIED_IDENTIFIER_PATTERN}|"
    rf"{_CPP_QUALIFIED_IDENTIFIER_PATTERN}[ \t]*"
    rf"<[ \t]*{_CPP_QUALIFIED_IDENTIFIER_PATTERN}[ \t]*>)"
)


_CPP_TEMPLATE_QUALIFIED_IDENTIFIER_RE = content_pattern("cpp.markdown.cpp_template_qualified_identifier_re")


_CPP_EMBEDDED_ASSIGNMENT_CALL_RE = content_pattern("cpp.markdown.cpp_embedded_assignment_call_re")


_CPP_EMBEDDED_CALL_ASSIGNMENT_RE = content_pattern("cpp.markdown.cpp_embedded_call_assignment_re")


_CPP_LEADING_QUALIFIED_ASSIGNMENT_RE = content_pattern("cpp.markdown.cpp_leading_qualified_assignment_re")


_CPP_MALFORMED_CALL_STATEMENT_RE = content_pattern("cpp.markdown.cpp_malformed_call_statement_re")


_CPP_LINKED_CONST_DECLARATION_RE = content_pattern("cpp.markdown.cpp_linked_const_declaration_re")


_CPP_FLATTENED_RETURN_SIGNATURE_RE = content_pattern("cpp.markdown.cpp_flattened_return_signature_re")


_CPP_EMBEDDED_MAX_CALL_RE = content_pattern("cpp.markdown.cpp_embedded_max_call_re")


_CPP_EMBEDDED_WHILE_CALL_EXAMPLE_RE = content_pattern("cpp.markdown.cpp_embedded_while_call_example_re")


_CPP_EMBEDDED_CALL_CHAIN_RE = content_pattern("cpp.markdown.cpp_embedded_call_chain_re")


_CPP_EMBEDDED_BOOL_VISITOR_SIGNATURE_RE = content_pattern("cpp.markdown.cpp_embedded_bool_visitor_signature_re")


_CPP_SYMBOLIC_ATOM_PATTERN = (
    r"[A-Z]{1,4}(?:\.[A-Za-z_][A-Za-z0-9_]*(?:\([^()\r\n]*\))?)*"
)


_CPP_EMBEDDED_SYMBOLIC_RELATION_RE = content_pattern("cpp.markdown.cpp_embedded_symbolic_relation_re")


_CPP_EMBEDDED_SHORT_SYMBOLIC_ARITHMETIC_RE = content_pattern("cpp.markdown.cpp_embedded_short_symbolic_arithmetic_re")


_CPP_EMBEDDED_MEMBER_ASSIGNMENT_ARITHMETIC_RE = content_pattern("cpp.markdown.cpp_embedded_member_assignment_arithmetic_re")


_CPP_BARYCENTRIC_CONTACT_MAPPING_RE = content_pattern("cpp.markdown.cpp_barycentric_contact_mapping_re")


_CPP_PREFIXED_MANAGED_ARRAY_TYPE_RE = content_pattern("cpp.markdown.cpp_prefixed_managed_array_type_re")


_CPP_FRAGMENT_TYPE_PATTERN = (
    rf"(?:typename[ \t]+)?(?:const[ \t]+)?"
    r"(?!(?:and|and_eq|bitand|bitor|compl|not|not_eq|or|or_eq|xor|xor_eq)\b)"
    rf"(?:void|bool|char|short|int|long|float|double|auto|size_t|"
    rf"u?int(?:8|16|32|64)|{_CPP_QUALIFIED_IDENTIFIER_PATTERN})"
    rf"(?:[ \t]*<[^{{}}\r\n]*?>)?(?:[ \t]*[&*])?"
)


_CPP_FUNCTION_DECLARATOR_PATTERN = (
    rf"(?:{_CPP_IDENTIFIER_PATTERN}::)*"
    rf"(?:operator[ \t]*\([ \t]*\)|{_CPP_IDENTIFIER_PATTERN})"
)


_CPP_OPERATOR_SIGNATURE_HEAD_RE = content_pattern("cpp.markdown.cpp_operator_signature_head_re")


_CPP_EMBEDDED_DECLARATION_HEAD_RE = content_pattern("cpp.markdown.cpp_embedded_declaration_head_re")


_CPP_EMBEDDED_TYPE_HEAD_RE = content_pattern("cpp.markdown.cpp_embedded_type_head_re")


_CPP_EMBEDDED_TYPEDEF_RE = content_pattern("cpp.markdown.cpp_embedded_typedef_re")


_CPP_FUNCTION_TYPE_PARAMETER_PATTERN = (
    rf"(?:const[ \t]+)?{_CPP_QUALIFIED_IDENTIFIER_PATTERN}"
    rf"(?:[ \t]*<[^(){{}}\r\n]*>)?(?:[ \t]*[&*])?"
    rf"(?:[ \t]+{_CPP_IDENTIFIER_PATTERN})?"
)


_CPP_EMBEDDED_FUNCTION_TYPE_SIGNATURE_RE = content_pattern("cpp.markdown.cpp_embedded_function_type_signature_re")


_CPP_LABELED_SIGNATURES_RE = content_pattern("cpp.markdown.cpp_labeled_signatures_re")


_CPP_STANDALONE_FUNCTION_DECLARATION_RE = content_pattern("cpp.markdown.cpp_standalone_function_declaration_re")


_CPP_TEMPLATE_TYPE_HEAD_RE = content_pattern("cpp.markdown.cpp_template_type_head_re")


_CPP_PARTIAL_TYPE_DECL_RE = content_pattern("cpp.markdown.cpp_partial_type_decl_re")


_CPP_BRACED_TYPE_DECL_RE = content_pattern("cpp.markdown.cpp_braced_type_decl_re")


_CPP_FLATTENED_USING_STRUCT_EXAMPLE_RE = content_pattern("cpp.markdown.cpp_flattened_using_struct_example_re")


_CPP_FLATTENED_MEMBER_CALL_EXAMPLE_RE = content_pattern("cpp.markdown.cpp_flattened_member_call_example_re")


_CPP_FLATTENED_LABELED_FOR_EXAMPLE_RE = content_pattern("cpp.markdown.cpp_flattened_labeled_for_example_re")


_CPP_FLATTENED_TERNARY_DECLARATIONS_RE = content_pattern("cpp.markdown.cpp_flattened_ternary_declarations_re")


_CPP_FLATTENED_TEMPLATE_STATIC_CAST_RE = content_pattern("cpp.markdown.cpp_flattened_template_static_cast_re")


_CPP_FLATTENED_LABELED_THREAD_EXAMPLE_RE = content_pattern("cpp.markdown.cpp_flattened_labeled_thread_example_re")


_CPP_FLATTENED_BUFFER_EXAMPLE_TAIL_RE = content_pattern("cpp.markdown.cpp_flattened_buffer_example_tail_re")


_CPP_FUNCTION_HEAD_FRAGMENT_RE = content_pattern("cpp.markdown.cpp_function_head_fragment_re")


_CPP_PAREN_PARAMETER_FRAGMENT_RE = content_pattern("cpp.markdown.cpp_paren_parameter_fragment_re")


_CPP_CALLBACK_ARGUMENT_LIST_RE = content_pattern("cpp.markdown.cpp_callback_argument_list_re")


_CPP_PARAMETER_TAIL_FRAGMENT_RE = content_pattern("cpp.markdown.cpp_parameter_tail_fragment_re")


_CPP_FUNCTION_TAIL_FRAGMENT_RE = content_pattern("cpp.markdown.cpp_function_tail_fragment_re")


_CPP_FLATTENED_CONSTRUCTOR_DEFINITION_RE = content_pattern("cpp.markdown.cpp_flattened_constructor_definition_re")


_CPP_SPECIALIZATION_FRAGMENT_RE = content_pattern("cpp.markdown.cpp_specialization_fragment_re")


_CPP_VARIABLE_DECL_FRAGMENT_RE = content_pattern("cpp.markdown.cpp_variable_decl_fragment_re")


_CPP_BRACED_VALUE_FRAGMENT_RE = content_pattern("cpp.markdown.cpp_braced_value_fragment_re")


_CPP_BASE_FRAGMENT_RE = content_pattern("cpp.markdown.cpp_base_fragment_re")


_CPP_PARAMETER_PATTERN = (
    rf"(?:const[ \t]+)?(?:::)?{_CPP_QUALIFIED_IDENTIFIER_PATTERN}"
    rf"(?:[ \t]*[&*])?[ \t]+{_CPP_IDENTIFIER_PATTERN}"
)


_FLATTENED_NESTED_NAMESPACE_FUNCTION_RE = content_pattern("cpp.markdown.flattened_nested_namespace_function_re")


_FLATTENED_SINGLE_NAMESPACE_SHIFT_OPERATOR_RE = content_pattern("cpp.markdown.flattened_single_namespace_shift_operator_re")


_CPP_QUOTED_UDL_RE = content_pattern("cpp.markdown.cpp_quoted_udl_re")


_CPP_NUMERIC_UDL_RE = content_pattern("cpp.markdown.cpp_numeric_udl_re")


_HEX_FLOAT_RE = content_pattern("cpp.markdown.hex_float_re")
