"""Syntax colouring for the text boxes: JSON keys, strings, numbers, and literals in the inspector, and SQL keywords,
strings, and comments in the schema pane, every colour read from the active theme tokens."""

from __future__ import annotations

import re

from PySide6.QtGui import QColor, QFont, QSyntaxHighlighter, QTextCharFormat, QTextDocument

from .explorer_theme import ThemeTokens

_JSON_STRING = r'"(?:[^"\\]|\\.)*"'
JSON_RULES = (
    ("warning", re.compile(r'(?<![\w"])-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?(?![\w"])'), False),
    ("danger", re.compile(r"\b(?:true|false|null)\b"), False),
    ("success", re.compile(_JSON_STRING), False),
    ("accent", re.compile(_JSON_STRING + r"(?=\s*:)"), False),
)
SQL_KEYWORDS = (
    "ABORT", "AFTER", "ALL", "ALWAYS", "AND", "AS", "ASC", "AUTOINCREMENT", "BEFORE", "BEGIN", "BETWEEN", "BLOB", "BY",
    "CASCADE", "CASE", "CAST", "CHECK", "COLLATE", "CONSTRAINT", "CREATE", "DEFAULT", "DEFERRABLE", "DEFERRED",
    "DELETE", "DESC", "DISTINCT", "EACH", "ELSE", "END", "EXISTS", "FOR", "FOREIGN", "FROM", "GENERATED", "GLOB",
    "GROUP", "HAVING", "IF", "IN", "INDEX", "INITIALLY", "INNER", "INSERT", "INTEGER", "INTO", "IS", "JOIN", "KEY",
    "LEFT", "LIKE", "LIMIT", "NEW", "NOCASE", "NOT", "NULL", "NUMERIC", "OFFSET", "OLD", "ON", "OR", "ORDER",
    "PRIMARY", "RAISE", "REAL", "REFERENCES", "RESTRICT", "ROW", "ROWID", "SELECT", "SET", "STORED", "STRICT",
    "TABLE", "TEMP", "TEMPORARY", "TEXT", "THEN", "TRIGGER", "UNION", "UNIQUE", "UPDATE", "VALUES", "VIEW",
    "VIRTUAL", "WHEN", "WHERE", "WITHOUT",
)
SQL_RULES = (
    ("accent", re.compile(r"\b(?:" + "|".join(SQL_KEYWORDS) + r")\b", re.IGNORECASE), True),
    ("success", re.compile(r"'(?:[^']|'')*'"), False),
    ("text_muted", re.compile(r"--[^\n]*|/\*.*?\*/"), False),
)


class TokenHighlighter(QSyntaxHighlighter):
    """Every rule names a token colour, a pattern, and whether the match is bold; later rules paint over earlier."""

    RULES: tuple[tuple[str, re.Pattern[str], bool], ...] = ()

    def __init__(self, document: QTextDocument, tokens: ThemeTokens) -> None:
        super().__init__(document)
        self.formats: list[tuple[re.Pattern[str], QTextCharFormat]] = []
        self.set_tokens(tokens)

    def set_tokens(self, tokens: ThemeTokens) -> None:
        self.formats = []
        for token_name, pattern, bold in self.RULES:
            char_format = QTextCharFormat()
            char_format.setForeground(QColor(getattr(tokens, token_name)))
            if bold:
                char_format.setFontWeight(QFont.Weight.DemiBold)
            self.formats.append((pattern, char_format))
        self.rehighlight()

    def highlightBlock(self, block_text: str) -> None:
        for pattern, char_format in self.formats:
            for match in pattern.finditer(block_text):
                self.setFormat(match.start(), match.end() - match.start(), char_format)


class JsonHighlighter(TokenHighlighter):
    """Keys in accent, strings in success, numbers in warning, literals in danger."""

    RULES = JSON_RULES


class SqlHighlighter(TokenHighlighter):
    """Keywords in accent, strings in success, comments muted."""

    RULES = SQL_RULES
