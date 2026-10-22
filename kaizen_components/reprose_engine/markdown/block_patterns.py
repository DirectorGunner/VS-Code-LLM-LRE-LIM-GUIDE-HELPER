"""Compiled patterns for Markdown block structure, inline tokens, and reference constructs."""

from __future__ import annotations

from ..classification.catalog import pattern as content_pattern

import re


_ATX_HEADING_RE = content_pattern("common.markdown.atx_heading_re")


_SETEXT_RE = content_pattern("common.markdown.setext_re")


_FENCE_OPEN_RE = content_pattern("common.markdown.fence_open_re")


_HTML_BLOCK_OPEN_RE = content_pattern("common.markdown.html_block_open_re")


_HTML_COMMENT_OPEN_RE = content_pattern("common.markdown.html_comment_open_re")


_HTML_CODE_OPEN_RE = content_pattern("common.markdown.html_code_open_re")


_HTML_CODE_CLOSE_RE = content_pattern("common.markdown.html_code_close_re")


_STANDARD_ATTRIBUTION_RE = content_pattern("common.markdown.standard_attribution_re")


_TABLE_DELIMITER_RE = content_pattern("common.markdown.table_delimiter_re")


_LINK_ONLY_RE = content_pattern("common.markdown.link_only_re")


_REFERENCE_DEF_RE = content_pattern("common.markdown.reference_def_re")


_REFERENCE_DESTINATION_ONLY_RE = content_pattern("common.markdown.reference_destination_only_re")


_REFERENCE_TITLE_CONTINUATION_RE = content_pattern("common.markdown.reference_title_continuation_re")


_MACRO_LINE_RE = content_pattern("common.markdown.macro_line_re")


_CODE_PREFIX_RE = content_pattern("common.markdown.code_prefix_re")


_HTML_TOKEN_RE = content_pattern("common.markdown.html_token_re")


_HTML_CODE_RE = content_pattern("common.markdown.html_code_re")


_URL_RE = content_pattern("common.markdown.url_re")


_PATH_TOKEN_RE = content_pattern("common.markdown.path_token_re")


_ENTITY_RE = content_pattern("common.markdown.entity_re")


_IDENTIFIER_WITH_UNDERSCORE_RE = content_pattern("common.markdown.identifier_with_underscore_re")


_CPP_POINTER_TOKEN_RE = content_pattern("common.markdown.cpp_pointer_token_re")


_MACRO_TOKEN_RE = content_pattern("common.markdown.macro_token_re")


_LOWERCASE_MACRO_RE = content_pattern("common.markdown.lowercase_macro_re")


_PRIMITIVE_TYPE_TOKEN_RE = content_pattern("common.markdown.primitive_type_token_re")


_QUOTED_METADATA_RE = content_pattern("common.markdown.quoted_metadata_re")


_STRUCTURAL_PATCH_PREFIX_RE = content_pattern("common.markdown.structural_patch_prefix_re")
