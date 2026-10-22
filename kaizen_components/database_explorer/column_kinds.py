"""Column kinds: what each column of a table holds, inferred once per table from the declared type, the column
name, the CHECK constraints of the table DDL, and the first page of values, plus the wording a cell of each kind
shows and the tone a status word carries. No toolkit import, so the inference runs in the smoke mode and in tests.

The rules follow the measured control database (RESEARCH.md in the improvement-loops work directory): id and *_id
columns are identifiers, *_hash and *_sha256 columns are digests, *_at columns are timestamps, CHECK IN (0, 1)
columns are booleans, a string CHECK IN list is an enumeration, *_json columns hold JSON, and summary, body, and
title columns hold prose. A sample decides the rest: ISO 8601 values make a timestamp, JSON objects make a JSON
column, a few distinct values under a kind-like name make an enumeration, and a long line makes long text.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Sequence

from .explorer_text import text
from .read_contract import ColumnInfo, TableSchema

KIND_IDENTIFIER = "identifier"
KIND_HASH = "hash"
KIND_TIMESTAMP = "timestamp"
KIND_BOOLEAN = "boolean"
KIND_ENUMERATION = "enumeration"
KIND_JSON = "json"
KIND_NUMBER = "number"
KIND_PATH = "path"
KIND_LONG_TEXT = "long_text"
KIND_BLOB = "blob"
KIND_TEXT = "text"
KINDS = (KIND_IDENTIFIER, KIND_HASH, KIND_TIMESTAMP, KIND_BOOLEAN, KIND_ENUMERATION, KIND_JSON, KIND_NUMBER,
         KIND_PATH, KIND_LONG_TEXT, KIND_BLOB, KIND_TEXT)
MONOSPACE_KINDS = frozenset((KIND_IDENTIFIER, KIND_HASH, KIND_TIMESTAMP, KIND_PATH))
CHIP_KINDS = frozenset((KIND_ENUMERATION, KIND_BOOLEAN))
TONE_SUCCESS = "success"
TONE_WARNING = "warning"
TONE_DANGER = "danger"
TONE_NEUTRAL = "neutral"
ENUMERATION_LIMIT = 16
ENUMERATION_VALUE_LENGTH = 48
JSON_PARSE_LENGTH = 65_536
LONG_LINE_LENGTH = 120
HASH_PREFIX_LENGTH = 12
DISPLAY_LENGTH = 120
ELLIPSIS = "…"
BOOLEAN_CHOICES = frozenset(("0", "1"))
TRUE_WORDS = frozenset(("1", "true", "yes"))
FALSE_WORDS = frozenset(("0", "false", "no"))
_IDENTIFIER_NAME = re.compile(r"^id$|_id$", re.IGNORECASE)
_HASH_NAME = re.compile(r"^(hash|digest|sha256)$|_(hash|sha256|digest)$|hash", re.IGNORECASE)
_KEY_LIKE_NAME = re.compile(r"(^|_)(id|hash|sha256|digest|key|token|uuid)$|hash", re.IGNORECASE)
_TIMESTAMP_NAME = re.compile(r"_at$", re.IGNORECASE)
_TIMESTAMP_TYPE = re.compile(r"DATE|TIME", re.IGNORECASE)
_BOOLEAN_NAME = re.compile(r"^(is|has)_|_enabled$", re.IGNORECASE)
_ENUMERATION_NAME = re.compile(r"^(kind|type|status|state|role|verdict)$|_(kind|type|status|state|role|verdict)$",
                               re.IGNORECASE)
_JSON_NAME = re.compile(r"_json$", re.IGNORECASE)
_NUMBER_TYPE = re.compile(r"INT|REAL|NUM|DOUBLE|FLOAT|DEC", re.IGNORECASE)
_NUMBER_NAME = re.compile(r"_(count|number|bytes|ms)$", re.IGNORECASE)
_PATH_NAME = re.compile(r"^(path|cwd)$|_(path|url)$", re.IGNORECASE)
_LONG_TEXT_NAME = re.compile(r"^(summary|body|title)$|_(body|summary|text)$", re.IGNORECASE)
_BLOB_TYPE = re.compile(r"BLOB", re.IGNORECASE)
_NUMERIC_TEXT = re.compile(r"^-?\d+(?:\.\d+)?$")
_ISO_TIMESTAMP = re.compile(
    r"^\d{4}-\d{2}-\d{2}(?:[T ]\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?:Z|[+-]\d{2}:?\d{2})?)?$")
_CHECK_IN = re.compile(r"CHECK\s*\(\s*\"?([A-Za-z_][A-Za-z0-9_]*)\"?\s+IN\s*\(", re.IGNORECASE)
_JSON_VALID = re.compile(r"json_valid\s*\(\s*\"?([A-Za-z_][A-Za-z0-9_]*)\"?", re.IGNORECASE)
_SUCCESS_WORDS = frozenset((
    "completed", "complete", "finalized", "finalised", "ready", "approved", "solved", "valid", "correct", "installed",
    "published", "active", "answered", "accepted", "committed", "applied", "imported", "aligned", "matching", "passed",
    "pass", "ok", "released", "excellent", "done", "success", "succeeded", "true", "yes", "destination_matching",
))
_DANGER_WORDS = frozenset((
    "failed", "failure", "canceled", "cancelled", "rejected", "invalid", "wrong_target", "dangling_link", "missing",
    "error", "conflict", "incomplete", "interrupted", "aborted", "stopped", "terminal_failure", "mismatch",
    "mismatched", "poor", "absent", "deleted", "marked_failed", "destination_absent", "destination_mismatched",
    "broken", "denied", "fail",
))
_WARNING_WORDS = frozenset((
    "running", "building", "streaming", "open", "pending", "prepared", "claimed", "draft", "in-review", "in_review",
    "uncertain", "unknown", "started", "superseded", "previewed", "preview", "staged", "unpublished", "reopened",
    "replayed", "acceptable", "retired", "waiting", "queued", "paused", "partial", "warning", "empty",
))


@dataclass(frozen=True)
class ColumnKind:
    name: str
    kind: str
    declared_type: str
    choices: tuple[str, ...] = ()


def check_choices(sql: str) -> dict[str, tuple[str, ...]]:
    """Every CHECK (column IN (...)) list of a table DDL keyed by the lowercased column name, values unquoted, with
    quoted commas, parentheses, and doubled quotes read as part of a value."""
    choices: dict[str, tuple[str, ...]] = {}
    for match in _CHECK_IN.finditer(sql):
        values: list[str] = []
        current: list[str] = []
        position, quoted, depth = match.end(), False, 0
        while position < len(sql):
            char = sql[position]
            if quoted:
                if char == "'" and sql[position + 1:position + 2] == "'":
                    current.append("'")
                    position += 1
                elif char == "'":
                    quoted = False
                else:
                    current.append(char)
            elif char == "'":
                quoted = True
            elif char == "(":
                depth += 1
                current.append(char)
            elif char == ")" and depth == 0:
                values.append("".join(current).strip())
                break
            elif char == ")":
                depth -= 1
                current.append(char)
            elif char == ",":
                values.append("".join(current).strip())
                current = []
            else:
                current.append(char)
            position += 1
        choices[match.group(1).lower()] = tuple(value for value in values if value)
    return choices


def json_valid_columns(sql: str) -> frozenset[str]:
    """The lowercased names of the columns a json_valid CHECK covers."""
    return frozenset(match.group(1).lower() for match in _JSON_VALID.finditer(sql))


def parse_json(text_value: str) -> Any:
    """The parsed JSON object or array a text value holds, else None; scalars stay text, and a value longer than
    JSON_PARSE_LENGTH characters is not parsed at all."""
    if len(text_value) > JSON_PARSE_LENGTH:
        return None
    stripped = text_value.strip()
    if not stripped or stripped[0] not in "{[":
        return None
    try:
        parsed = json.loads(stripped)
    except ValueError:
        return None
    return parsed if isinstance(parsed, (dict, list)) else None


def is_key_like(name: str) -> bool:
    """Whether a column name reads as an identifier or digest, so it takes the monospace font and a copy button."""
    return bool(_KEY_LIKE_NAME.search(name))


def infer_kinds(schema: TableSchema, rows: Sequence[Sequence[Any]] = ()) -> tuple[ColumnKind, ...]:
    """One kind per column of the schema, from the DDL constraints, the names, the types, and the sampled rows."""
    sql = schema.table.sql or ""
    choices = check_choices(sql)
    json_checked = json_valid_columns(sql)
    kinds = []
    for position, column in enumerate(schema.columns):
        samples = [row[position] for row in rows if position < len(row) and row[position] is not None]
        lowered = column.name.lower()
        kinds.append(infer_kind(column, choices.get(lowered, ()), lowered in json_checked, samples))
    return tuple(kinds)


def infer_kind(column: ColumnInfo, choices: Sequence[str], json_checked: bool, samples: Sequence[Any]) -> ColumnKind:
    """The kind of one column; the most specific evidence wins, a name pattern before a declared type."""
    name, declared = column.name, column.declared_type
    if _BLOB_TYPE.search(declared) or any(isinstance(sample, (bytes, bytearray, memoryview)) for sample in samples):
        return ColumnKind(name, KIND_BLOB, declared)
    if set(choices) == BOOLEAN_CHOICES or _BOOLEAN_NAME.search(name):
        return ColumnKind(name, KIND_BOOLEAN, declared)
    if choices and not all(_NUMERIC_TEXT.match(choice) for choice in choices):
        return ColumnKind(name, KIND_ENUMERATION, declared, tuple(choices))
    if _IDENTIFIER_NAME.search(name):
        return ColumnKind(name, KIND_IDENTIFIER, declared)
    if _HASH_NAME.search(name):
        return ColumnKind(name, KIND_HASH, declared)
    if _TIMESTAMP_NAME.search(name) or _TIMESTAMP_TYPE.search(declared) or _every_sample(samples, _is_timestamp):
        return ColumnKind(name, KIND_TIMESTAMP, declared)
    if _JSON_NAME.search(name) or json_checked or _every_sample(samples, _is_json_document):
        return ColumnKind(name, KIND_JSON, declared)
    if _NUMBER_TYPE.search(declared) or _NUMBER_NAME.search(name):
        return ColumnKind(name, KIND_NUMBER, declared)
    if _PATH_NAME.search(name):
        return ColumnKind(name, KIND_PATH, declared)
    if _ENUMERATION_NAME.search(name):
        distinct = sorted({str(sample) for sample in samples})
        if distinct and len(distinct) <= ENUMERATION_LIMIT and all(_is_enumeration_value(value) for value in distinct):
            return ColumnKind(name, KIND_ENUMERATION, declared, tuple(distinct))
    if _LONG_TEXT_NAME.search(name) or any(_is_long_line(sample) for sample in samples):
        return ColumnKind(name, KIND_LONG_TEXT, declared)
    return ColumnKind(name, KIND_TEXT, declared)


def kind_display(kind: str, value: Any, limit: int = DISPLAY_LENGTH) -> str:
    """The cell wording of one value under its column kind; null and binary values name themselves."""
    if value is None or isinstance(value, (bytes, bytearray, memoryview)):
        return one_line(value, limit)
    if kind == KIND_NUMBER:
        return number_text(value)
    if kind == KIND_BOOLEAN:
        return boolean_text(value)
    if kind == KIND_HASH:
        return hash_text(value)
    if kind == KIND_JSON:
        return json_summary(value, limit)
    if kind == KIND_TIMESTAMP:
        return timestamp_text(value)
    return one_line(value, limit)


def kind_tone(value: Any) -> str:
    """The tone a status word or boolean carries: success, warning, danger, or neutral."""
    word = str(value).strip().lower()
    if word in TRUE_WORDS or word in _SUCCESS_WORDS:
        return TONE_SUCCESS
    if word in _DANGER_WORDS:
        return TONE_DANGER
    if word in _WARNING_WORDS:
        return TONE_WARNING
    return TONE_NEUTRAL


def one_line(value: Any, limit: int = DISPLAY_LENGTH) -> str:
    """One line of at most limit characters; null and binary values name themselves."""
    if value is None:
        return text("inspector.kind.null")
    if isinstance(value, (bytes, bytearray, memoryview)):
        return text("inspector.kind.blob", size=len(value))
    whole = str(value)
    line = whole.splitlines()[0] if whole else ""
    return line if len(line) <= limit else line[: limit - 1] + ELLIPSIS


def number_text(value: Any) -> str:
    """An integer or float with thousands separators; anything else as one line."""
    if isinstance(value, bool):
        return str(int(value))
    if isinstance(value, int):
        return f"{value:,}"
    if isinstance(value, float):
        return f"{value:,}"
    return one_line(value)


def boolean_text(value: Any) -> str:
    word = str(value).strip().lower()
    if word in TRUE_WORDS:
        return text("kind.yes")
    if word in FALSE_WORDS:
        return text("kind.no")
    return one_line(value)


def hash_text(value: Any) -> str:
    """A digest abbreviated to its first characters; the whole value stays on the tooltip."""
    whole = one_line(value)
    return whole if len(whole) <= HASH_PREFIX_LENGTH + 1 else whole[:HASH_PREFIX_LENGTH] + ELLIPSIS


def json_summary(value: Any, limit: int = DISPLAY_LENGTH) -> str:
    """An object or array named by its member count; a value that does not parse shows as one line."""
    parsed = parse_json(str(value))
    if isinstance(parsed, dict):
        return text("kind.json_object", count=len(parsed))
    if isinstance(parsed, list):
        return text("kind.json_array", count=len(parsed))
    return one_line(value, limit)


def timestamp_text(value: Any) -> str:
    """An ISO 8601 value with the date and time separated by one space and a trailing Z spelled out as UTC."""
    whole = one_line(value)
    if not _ISO_TIMESTAMP.match(whole):
        return whole
    spaced = whole.replace("T", " ")
    return text("kind.timestamp_utc", value=spaced[:-1]) if spaced.endswith("Z") else spaced


def parse_timestamp(value: Any) -> datetime | None:
    """The aware datetime an ISO 8601 text names, a naive value read as UTC; anything else is None."""
    if not isinstance(value, str):
        return None
    whole = value.strip()
    if not _ISO_TIMESTAMP.match(whole):
        return None
    try:
        parsed = datetime.fromisoformat(whole[:-1] + "+00:00" if whole.endswith("Z") else whole)
    except ValueError:
        return None
    return parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=timezone.utc)


def relative_age(value: Any, now: datetime) -> str:
    """How long before or after the clock a timestamp lies, in the largest whole unit; empty for a non-timestamp."""
    stamp = parse_timestamp(value)
    if stamp is None:
        return ""
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    seconds = (now - stamp).total_seconds()
    ahead = seconds < 0
    seconds = abs(seconds)
    if seconds < 60:
        return text("age.just_now")
    for unit, size in (("year", 365 * 86400), ("month", 30 * 86400), ("day", 86400), ("hour", 3600), ("minute", 60)):
        if seconds >= size:
            count = int(seconds // size)
            span = text(f"age.{unit}") if count == 1 else text(f"age.{unit}s", count=count)
            return text("age.ahead" if ahead else "age.ago", value=span)
    return text("age.just_now")


def _every_sample(samples: Sequence[Any], test) -> bool:
    return bool(samples) and all(test(sample) for sample in samples)


def _is_timestamp(sample: Any) -> bool:
    return isinstance(sample, str) and _ISO_TIMESTAMP.match(sample.strip()) is not None


def _is_json_document(sample: Any) -> bool:
    return isinstance(sample, str) and parse_json(sample) is not None


def _is_enumeration_value(value: str) -> bool:
    return 0 < len(value) <= ENUMERATION_VALUE_LENGTH and "\n" not in value


def _is_long_line(sample: Any) -> bool:
    if not isinstance(sample, str) or not sample:
        return False
    return len(sample.splitlines()[0]) > LONG_LINE_LENGTH
