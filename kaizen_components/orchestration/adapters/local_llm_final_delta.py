"""Decode the final text a local model streams, suppressing the tool protocol around it."""

from __future__ import annotations

import json


class _FinalDeltaExtractor:
    """Incrementally decode only a top-level ``{"final":"..."}`` string.

    Local providers stream their protocol wrapper, not display text. This tiny lexer suppresses tool
    objects, keys, arguments, fences, and JSON punctuation; malformed suffixes may leave an ephemeral
    partial which the later durable terminal/final event replaces, but never expose tool metadata.
    """

    _ESCAPES = {'"': '"', "\\": "\\", "/": "/", "b": "\b", "f": "\f",
                "n": "\n", "r": "\r", "t": "\t"}

    def __init__(self) -> None:
        self._phase = "prefix"
        self._prefix = ""
        self._key_raw = ""
        self._key_escape = False
        self._escape = False
        self._unicode = ""
        self._pending_high: int | None = None
        self._closed_object = False

    def feed(self, fragment: str) -> str:
        """Consumes one stream fragment; returns newly-decoded final display text ("" when suppressed/disabled/non-str)."""
        if self._phase == "disabled" or not isinstance(fragment, str) or not fragment:
            return ""
        out: list[str] = []
        for char in fragment:
            if self._phase == "prefix":
                if char == "{":
                    if self._prefix.strip().lower() not in ("", "```", "```json"):
                        self._phase = "disabled"
                    else:
                        self._phase = "key_start"
                    continue
                self._prefix += char
                if len(self._prefix) > 32:
                    self._phase = "disabled"
                continue
            if self._phase == "key_start":
                if char.isspace():
                    continue
                if char != '"':
                    self._phase = "disabled"
                    continue
                self._key_raw = '"'
                self._key_escape = False
                self._phase = "key"
                continue
            if self._phase == "key":
                self._key_raw += char
                if len(self._key_raw) > 128:
                    self._phase = "disabled"
                    continue
                if self._key_escape:
                    self._key_escape = False
                    continue
                if char == "\\":
                    self._key_escape = True
                    continue
                if char == '"':
                    try:
                        key = json.loads(self._key_raw)
                    except (TypeError, ValueError):
                        self._phase = "disabled"
                        continue
                    self._phase = "colon" if key == "final" else "disabled"
                continue
            if self._phase == "colon":
                if char.isspace():
                    continue
                self._phase = "value_start" if char == ":" else "disabled"
                continue
            if self._phase == "value_start":
                if char.isspace():
                    continue
                self._phase = "value" if char == '"' else "disabled"
                continue
            if self._phase == "value":
                self._consume_value_char(char, out)
                continue
            if self._phase == "suffix":
                if not self._closed_object:
                    if char.isspace():
                        continue
                    if char == "}":
                        self._closed_object = True
                    else:
                        self._phase = "disabled"
                elif not char.isspace() and char != "`":
                    self._phase = "disabled"
        return "".join(out)

    def _consume_value_char(self, char: str, out: list[str]) -> None:
        """Decodes one JSON-string char into out; disables on illegal escape / control char / mispaired surrogate."""
        if self._unicode:
            if char not in "0123456789abcdefABCDEF":
                self._phase = "disabled"
                return
            self._unicode += char
            if len(self._unicode) == 5:
                self._emit_code_unit(int(self._unicode[1:], 16), out)
                self._unicode = ""
                self._escape = False
            return
        if self._escape:
            if char == "u":
                self._unicode = "u"
                return
            decoded = self._ESCAPES.get(char)
            if decoded is None:
                self._phase = "disabled"
                return
            if self._pending_high is not None:
                self._phase = "disabled"
                return
            out.append(decoded)
            self._escape = False
            return
        if char == "\\":
            self._escape = True
            return
        if char == '"':
            self._phase = "suffix" if self._pending_high is None else "disabled"
            return
        if ord(char) < 0x20 or self._pending_high is not None:
            self._phase = "disabled"
            return
        out.append(char)

    def _emit_code_unit(self, value: int, out: list[str]) -> None:
        """Fold a \\uXXXX unit into output, pairing valid surrogate units."""
        if 0xD800 <= value <= 0xDBFF:
            if self._pending_high is not None:
                self._phase = "disabled"
            else:
                self._pending_high = value
            return
        if 0xDC00 <= value <= 0xDFFF:
            if self._pending_high is None:
                self._phase = "disabled"
                return
            high = self._pending_high
            self._pending_high = None
            out.append(chr(0x10000 + ((high - 0xD800) << 10) + value - 0xDC00))
            return
        if self._pending_high is not None:
            self._phase = "disabled"
            return
        out.append(chr(value))


__all__ = ["_FinalDeltaExtractor"]
