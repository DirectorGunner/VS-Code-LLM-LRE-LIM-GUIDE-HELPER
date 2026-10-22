"""Compiled patterns for Markdown structure, inline tokens, links and paths. The publication marker and the other
lines an earlier staging step wrote are content templates, in ``common/staging_lines.toml``."""

from __future__ import annotations

import re


_HASH_RE = re.compile(r"[0-9a-f]{64}\Z")


_WORD_RE = re.compile(
    r"(?<!\w)\d+(?:[._-]\d+)+(?!\w)|[^\W_]+(?:['\u2019][^\W_]+)*",
    re.UNICODE,
)


_FENCE_OPEN_RE = re.compile(r"^( {0,3})(`{3,}|~{3,})([^\r\n]*)$")


_HEADING_RE = re.compile(r"^ {0,3}(#{1,6})(?:[ \t]+|$)")


_BLOCKQUOTE_RE = re.compile(r"^ {0,3}((?:>[ \t]?)+)")


_TABLE_DELIMITER_RE = re.compile(
    r"^\s*\|?\s*:?-{3,}:?\s*(?:\|\s*:?-{3,}:?\s*)+\|?\s*$"
)


_INDENTED_CODE_RE = re.compile(r"^(?: {4,}|\t)")


_REFERENCE_DEFINITION_RE = re.compile(
    r"^ {0,3}\[([^\]\r\n]+)\]:[ \t]*(?:<([^>\r\n]+)>|([^\s\r\n]+))",
    re.MULTILINE,
)


_REFERENCE_LINK_RE = re.compile(
    r"!?\[([^\]\r\n]+)\][ \t]*\[([^\]\r\n]*)\]"
)


_SHORTCUT_REFERENCE_RE = re.compile(r"!?\[([^\]\r\n]+)\]")


_INLINE_LINK_RE = re.compile(
    r"!?\[([^\]\r\n]*)\][ \t]*\(\s*(<[^>\r\n]+>|[^\s)\r\n]+)"
)


_THEMATIC_BREAK_RE = re.compile(
    r"^ {0,3}(?:(?:\*[ \t]*){3,}|(?:_[ \t]*){3,}|(?:-[ \t]*){3,})$"
)


_SETEXT_RE = re.compile(r"^ {0,3}(?:=+|-+)[ \t]*$")


_MARKDOWN_ESCAPE_RE = re.compile(r"\\[!\"#$%&'()*+,\-./:;<=>?@\[\\\]^_`{|}~]")


_RAW_HTML_CODE_RE = re.compile(
    r"<!--.*?-->|<\?.*?\?>|<!\[CDATA\[.*?\]\]>|<![A-Z][^>]*>|"
    r"</?[A-Za-z][A-Za-z0-9-]*(?:[ \t]+[^<>\r\n]*)?/?>",
    re.DOTALL,
)


_HTML_CODE_ELEMENT_RE = re.compile(
    r"<code\b[^>]*>.*?</code[ \t]*>", re.IGNORECASE | re.DOTALL
)


_INLINE_CODE_RE = re.compile(
    r"(?<!`)(`+)(?!`)(.+?)(?<!`)\1(?!`)", re.DOTALL
)


_LINK_TARGET_RE = re.compile(
    r"!?\[[^\]\r\n]*\]\(\s*(<[^>\r\n]+>|[^\s)\r\n]+)",
    re.UNICODE,
)


_AUTOLINK_RE = re.compile(r"<(?:https?://|mailto:)[^>\s]+>", re.IGNORECASE)


_BARE_URL_RE = re.compile(r"\b(?:https?|ftp)://[^\s<>`]+", re.IGNORECASE)


_PATH_RE = re.compile(
    r"(?<![\w])(?:"
    r"\\\\[^\\/\s<>|`]+[\\/][^\s<>|`]+"
    r"|~[\\/][^\s<>|`]+"
    r"|/(?:[^\s<>|`/]+/)*[^\s<>|`/]+"
    r"|[A-Za-z]:[\\/](?:[^\s<>|`]+)"
    r"|(?:\.\.?[\\/])(?:[^\s<>|`]+)"
    r"|(?=[^\s<>|`]*[A-Za-z_.])(?:[A-Za-z0-9_.-]+[\\/])+"
    r"(?:[A-Za-z0-9_.-]+)"
    r"|<[^<>\r\n]+[\\/][^<>\r\n]+>"
    r")",
    re.UNICODE,
)


_COMMAND_SWITCH_RE = re.compile(
    r"(?<![\w-])(?:--?[A-Za-z][A-Za-z0-9_-]*|/[A-Za-z][A-Za-z0-9_-]*)"
    r"(?==|[\s\"'`<>|,.;:!?()\[\]{}]|$)"
    r"(?:=[^\s\"'`<>|,.;:!?()\[\]{}]+)?"
)


_NUMERIC_TOKEN_END = r"(?=$|[^\w.]|\.(?=$|[^\w.]))"


_VERSION_RE = re.compile(
    r"(?<![\w.])(?:[vV]|[A-Z]{2,4})?\d+(?:\.\d+){1,3}"
    rf"(?:[-+][A-Za-z0-9](?:[A-Za-z0-9.-]*[A-Za-z0-9])?)?{_NUMERIC_TOKEN_END}"
)


# A spaced letter opening a " - " definition is a list key, as in "001-366 m - Month", not a
# unit. A dash before a bare number is a range, as in "5 m - 10 m", and the unit stays.
_LIST_KEY_END = r"(?![ \t]+[-\u2013\u2014][ \t]+(?![-+\u2212]?\d+(?:\.\d+)?(?![\w.])))"


_NUMBER_UNIT_RE = re.compile(
    r"(?<![\w.])[-+\u2212\u00b1]?(?:"
    r"0[xX][0-9A-Fa-f]+|0[bB][01]+|"
    r"(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][-+]?\d+)?"
    r")(?:[uUlLfF]+)?"
    r"(?:[ \t]?(?:%|\u00b0|ns|us|\u00b5s|ms|min|Hz|kHz|MHz|GHz|"
    rf"KiB|MiB|GiB|KB|MB|GB|bytes?|bits?|fps|px|pt|cm|mm|km|kg|[smhgB]{_LIST_KEY_END}))?"
    rf"{_NUMERIC_TOKEN_END}",
    re.IGNORECASE,
)


_COORDINATE_TUPLE_RE = re.compile(
    r"(?<![\w.])\("
    r"[-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][-+]?\d+)?"
    r"(?:[ \t]*,[ \t]*[-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][-+]?\d+)?){2}"
    r"\)(?![\w.])"
)


_COLON_NUMERIC_RE = re.compile(r"(?<![\w:])\d+(?::\d+)+(?![\w:])")


_ORDINAL_NUMERIC_RE = re.compile(r"(?<![\w])\d+(?:st|nd|rd|th)\b")


_COMPACT_ALPHANUMERIC_RE = re.compile(
    r"(?<![A-Za-z0-9_])(?=[A-Za-z0-9]*[A-Za-z])"
    r"(?=[A-Za-z0-9]*\d)[A-Za-z0-9]+(?![A-Za-z0-9_])"
)


_DEFAULT_LITERAL_RE = re.compile(
    r"\b(?:nullptr|NULL|true|false|None|INDEX_NONE)\b|\bdefault(?=[ \t]*:)",
)


_QUALIFIED_IDENTIFIER_RE = re.compile(
    r"\b[A-Za-z_]\w*(?:(?:::|->|\.)[A-Za-z_]\w*)+\b"
)
