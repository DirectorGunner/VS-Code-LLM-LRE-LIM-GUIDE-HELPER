"""Write sanitization: the bare minimum at EVERY database write.

One choke point: ``write_tx`` hands every operation a :class:`SanitizingConnection`, so no
write call site can bypass these checks. Rules, each a typed refusal naming itself, never a
silent replacement, truncation, or reformat:

- text parameters must encode as valid UTF-8 (``DENIED_WRITE_INVALID_UTF8``);
- embedded null bytes are refused (``DENIED_WRITE_NULL_BYTE``);
- control characters other than tab, line feed, and carriage return are refused
  (``DENIED_WRITE_CONTROL_CHARACTERS``);
- binary parameters (vectors, blobs) pass untouched because they are not text;
- values are ONLY ever bound as parameters (this wrapper sees them as parameters by
  construction); identifiers never come from caller input: a caller-named table resolves
  against the schema-manifest allowlist via :func:`resolve_table_name` (the record purge already does).

Field-level character/word limits stay at the typed operation layer where the field and its
declared limit are known (``validate_character_limit`` and ``validate_word_limit`` name both).
This layer is not content review, secret detection, or policy enforcement.
"""

from __future__ import annotations

from typing import Any, Iterable

from ..denials import KaizenDenied

_ALLOWED_CONTROL = {0x09, 0x0A, 0x0D}


def sanitize_text_value(value: str) -> None:
    """Refuse text no database surface should ever store; accept without rewriting."""
    try:
        value.encode("utf-8")
    except UnicodeEncodeError as error:
        raise KaizenDenied(
            "DENIED_WRITE_INVALID_UTF8",
            {"rule": "text is validated UTF-8; invalid sequences are refused, never replaced",
             "position": error.start},
            exit_code=2,
        ) from error
    for index, char in enumerate(value):
        code = ord(char)
        if code == 0:
            raise KaizenDenied(
                "DENIED_WRITE_NULL_BYTE",
                {"rule": "embedded null bytes are refused", "position": index},
                exit_code=2,
            )
        if (code < 0x20 and code not in _ALLOWED_CONTROL) or code == 0x7F:
            raise KaizenDenied(
                "DENIED_WRITE_CONTROL_CHARACTERS",
                {"rule": "control characters are refused except tab, line feed, and "
                         "carriage return",
                 "position": index, "codepoint": f"U+{code:04X}"},
                exit_code=2,
            )


def _sanitize_parameters(parameters: Any) -> None:
    if parameters is None:
        return
    values: Iterable[Any]
    if isinstance(parameters, dict):
        values = parameters.values()
    elif isinstance(parameters, (tuple, list)):
        values = parameters
    else:
        values = (parameters,)
    for value in values:
        if isinstance(value, str):
            sanitize_text_value(value)


def resolve_table_name(name: Any) -> str:
    """Resolve a caller-named table against the schema-manifest allowlist, or refuse."""
    from ..db_schema import schema_manifest

    allowed = set(schema_manifest()["tables"])
    if not isinstance(name, str) or name.strip() not in allowed:
        raise KaizenDenied(
            "DENIED_TABLE_NOT_ALLOWED",
            {"table": name,
             "rule": "identifiers never come from caller input; the name must resolve "
                     "against the schema-manifest allowlist"},
            exit_code=2,
        )
    return name.strip()


class SanitizingConnection:
    """The connection every write operation receives: same surface, sanitized parameters."""

    __slots__ = ("_conn",)

    def __init__(self, conn: Any) -> None:
        object.__setattr__(self, "_conn", conn)

    def execute(self, sql: str, parameters: Any = ()) -> Any:
        _sanitize_parameters(parameters)
        return self._conn.execute(sql, parameters)

    def executemany(self, sql: str, seq_of_parameters: Iterable[Any]) -> Any:
        materialized = list(seq_of_parameters)
        for parameters in materialized:
            _sanitize_parameters(parameters)
        return self._conn.executemany(sql, materialized)

    def __getattr__(self, name: str) -> Any:
        return getattr(self._conn, name)

    def __setattr__(self, name: str, value: Any) -> None:
        setattr(self._conn, name, value)


__all__ = [
    "SanitizingConnection",
    "resolve_table_name",
    "sanitize_text_value",
]
