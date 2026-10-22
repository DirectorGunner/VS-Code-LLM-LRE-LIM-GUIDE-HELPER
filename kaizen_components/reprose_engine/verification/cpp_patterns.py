"""Compiled patterns recognising C++ literals, operators, and flattened declaration syntax."""

from __future__ import annotations

from ..classification.catalog import pattern as content_pattern

import re
from types import MappingProxyType


_HTML_ENTITY_RE = content_pattern("cpp.verification.html_entity_re")


_QUOTED_LITERAL_RE = content_pattern("cpp.verification.quoted_literal_re")


_CPP_RAW_LITERAL_RE = content_pattern("cpp.verification.cpp_raw_literal_re")


_CPP_PREFIXED_QUOTED_LITERAL_RE = content_pattern("cpp.verification.cpp_prefixed_quoted_literal_re")


_CPP_USER_DEFINED_LITERAL_RE = content_pattern("cpp.verification.cpp_user_defined_literal_re")


_HEX_FLOAT_RE = content_pattern("cpp.verification.hex_float_re")


_OPERATOR_SIGNATURE_RE = content_pattern("cpp.verification.operator_signature_re")


_OPERATOR_SYMBOL_RE = content_pattern("cpp.verification.operator_symbol_re")


_SINGLE_OPERATOR_RE = content_pattern("cpp.verification.single_operator_re")


_CPP_SCALAR_RE = content_pattern("cpp.verification.cpp_scalar_re")


_UNICODE_TOKEN_RE = content_pattern("cpp.verification.unicode_token_re")


_DOXYGEN_OPERAND_SHAPES = MappingProxyType(
    {
        **{
            command: "first"
            for command in (
                "addtogroup", "defgroup", "weakgroup",
                "page", "subpage", "section", "subsection",
                "subsubsection", "paragraph",
                "class", "concept", "def", "enum", "file", "interface",
                "namespace", "package", "protocol", "struct", "union",
                "category", "dir", "headerfile",
                "include", "includedoc", "includelineno", "dontinclude",
                "htmlinclude", "verbinclude", "latexinclude", "example", "dotfile",
                "mscfile", "diafile",
                "tparam", "p", "a", "retval", "exception", "throw",
                "throws", "cite", "copydoc", "copybrief", "copydetails",
                "related", "relatedalso", "relates", "relatesalso",
                "memberof", "extends", "implements", "link", "c",
                "xrefitem", "ref", "anchor",
                "if", "ifnot", "elseif", "cond",
                "TParam", "params", "template_param", "template", "output",
                "out", "jira", "apram", "oaran", "parame", "parma",
                "parm", "praram",
                "BaseDir", "CommandLine", "DeploymentName", "Description",
                "EngineMode", "EventName", "GameName", "HasLogFile",
                "HasMiniDumpFile", "PlatformName", "RawCallStack",
                "SourceContext", "Type",
            )
        },
        **{command: "param" for command in ("param", "Param", "PARAM")},
        "ingroup": "all",
        **{
            command: "references"
            for command in ("sa", "see", "See", "Seealso", "seealso")
        },
        **{
            command: "remainder"
            for command in (
                "fn", "property", "typedef", "var", "line", "skip",
                "skipline", "until", "Owner",
            )
        },
        **{
            command: "two"
            for command in (
                "snippet", "snippetlineno", "snippetdoc", "image",
            )
        },
    }
)


_UNICODE_OPERATOR_RE = content_pattern("cpp.verification.unicode_operator_re")


_TABLE_TERNARY_OPERAND = (
    r"(?:[A-Za-z_][A-Za-z0-9_]*"
    r"(?:(?:::|->|\.)[A-Za-z_][A-Za-z0-9_]*)*"
    r"|(?:0[xX][0-9A-Fa-f]+|\d+(?:\.\d+)?))"
)


_TABLE_TERNARY_EXPRESSION_RE = content_pattern("cpp.verification.table_ternary_expression_re")


_TABLE_COMMA_EXPRESSION_RE = content_pattern("cpp.verification.table_comma_expression_re")


_TABLE_BARYCENTRIC_CONTACT_MAPPING_RE = content_pattern("cpp.markdown.cpp_barycentric_contact_mapping_re")


_FLATTENED_NAMESPACE_DECL_RE = content_pattern("cpp.verification.flattened_namespace_decl_re")


_CPP_IDENTIFIER_PATTERN = r"[A-Za-z_][A-Za-z0-9_]*"


_CPP_QUALIFIED_IDENTIFIER_PATTERN = (
    rf"{_CPP_IDENTIFIER_PATTERN}(?:::{_CPP_IDENTIFIER_PATTERN})*"
)


_FLATTENED_INHERITANCE_EDGE_RE = content_pattern("cpp.verification.flattened_inheritance_edge_re")


_ENUM_VALUE_PATTERN = (
    rf"(?:[-+]?\d+(?:\.\d+)?|"
    rf"{_CPP_IDENTIFIER_PATTERN}(?:::{_CPP_IDENTIFIER_PATTERN})*|"
    rf'\({_CPP_IDENTIFIER_PATTERN}[ \t]*=[ \t]*"[^"\\\r\n]*"\))'
)


_ENUM_MEMBER_PATTERN = (
    rf"{_CPP_IDENTIFIER_PATTERN}"
    rf"(?:[ \t]*=[ \t]*{_ENUM_VALUE_PATTERN})?"
)


_FLATTENED_NAMESPACE_ENUM_RE = content_pattern("cpp.verification.flattened_namespace_enum_re")


_FLATTENED_STANDALONE_TYPE_DECL_RE = content_pattern("cpp.verification.flattened_standalone_type_decl_re")


_FLATTENED_USING_STRUCT_EXAMPLE_RE = content_pattern("cpp.markdown.cpp_flattened_using_struct_example_re")


_FLATTENED_MEMBER_CALL_EXAMPLE_RE = content_pattern("cpp.markdown.cpp_flattened_member_call_example_re")


_FLATTENED_LABELED_FOR_LOOP_RE = content_pattern("cpp.verification.flattened_labeled_for_loop_re")


_FLATTENED_TYPED_TERNARY_PAIR_RE = content_pattern("cpp.markdown.cpp_flattened_ternary_declarations_re")


_FLATTENED_TEMPLATE_STATIC_CAST_RE = content_pattern("cpp.verification.flattened_template_static_cast_re")


_FLATTENED_LABELED_THREAD_EXAMPLE_RE = content_pattern("cpp.markdown.cpp_flattened_labeled_thread_example_re")


_FUNCTIONAL_FLATTENED_BUFFER_EXAMPLE_TAIL_RE = content_pattern("cpp.markdown.cpp_flattened_buffer_example_tail_re")


_FLATTENED_TEMPLATE_SPECIALIZATION_FUNCTION_RE = content_pattern("cpp.verification.flattened_template_specialization_function_re")


_FLATTENED_PREFIXED_MANAGED_ARRAY_TYPE_RE = content_pattern("cpp.markdown.cpp_prefixed_managed_array_type_re")


_FLATTENED_TEMPLATE_QUALIFIED_IDENTIFIER_RE = content_pattern("cpp.verification.flattened_template_qualified_identifier_re")


_FUNCTIONAL_ASSIGNMENT_CALL_RE = content_pattern("cpp.markdown.cpp_embedded_assignment_call_re")


_FUNCTIONAL_CALL_ASSIGNMENT_RE = content_pattern("cpp.markdown.cpp_embedded_call_assignment_re")


_FUNCTIONAL_LEADING_ASSIGNMENT_RE = content_pattern("cpp.markdown.cpp_leading_qualified_assignment_re")


_FUNCTIONAL_MALFORMED_CALL_RE = content_pattern("cpp.markdown.cpp_malformed_call_statement_re")


_FUNCTIONAL_LINKED_CONST_DECLARATION_RE = content_pattern("cpp.markdown.cpp_linked_const_declaration_re")


_FLATTENED_LABELED_SIGNATURES_RE = content_pattern("cpp.verification.flattened_labeled_signatures_re")


_FUNCTIONAL_FLATTENED_RETURN_SIGNATURE_RE = content_pattern("cpp.markdown.cpp_flattened_return_signature_re")


_FUNCTIONAL_EMBEDDED_MAX_CALL_RE = content_pattern("cpp.markdown.cpp_embedded_max_call_re")


_FUNCTIONAL_EMBEDDED_CALL_CHAIN_RE = content_pattern("cpp.markdown.cpp_embedded_call_chain_re")


_FUNCTIONAL_EMBEDDED_BOOL_VISITOR_SIGNATURE_RE = content_pattern("cpp.markdown.cpp_embedded_bool_visitor_signature_re")


_FUNCTIONAL_TYPE_PARAMETER_PATTERN = (
    rf"(?:const[ \t]+)?{_CPP_IDENTIFIER_PATTERN}"
    rf"(?:::{_CPP_IDENTIFIER_PATTERN})*"
    rf"(?:[ \t]*<[^(){{}}\r\n]*>)?(?:[ \t]*[&*])?"
    rf"(?:[ \t]+{_CPP_IDENTIFIER_PATTERN})?"
)


_FUNCTIONAL_EMBEDDED_FUNCTION_TYPE_SIGNATURE_RE = content_pattern("cpp.markdown.cpp_embedded_function_type_signature_re")


_FUNCTIONAL_EMBEDDED_SYMBOLIC_RELATION_RE = content_pattern("cpp.verification.functional_embedded_symbolic_relation_re")
