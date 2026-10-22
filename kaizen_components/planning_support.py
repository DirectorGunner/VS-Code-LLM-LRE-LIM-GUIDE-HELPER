"""Shared validation and provenance helpers for the CLI record operations."""

from __future__ import annotations

from kaizen_components.json_text import json_text
from kaizen_components.message_display import capture, exception
from kaizen_components.denial_display import attach_denial

from kaizen_components.language_text import flag, word

import base64
import binascii
import json
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable, Iterator

from .configuration_settings import integer
from .denials import KaizenDenied
from .hashing import utc_text_hash, validate_text_fields
from .paths import TOOL_ROOT, read_text_file
from .doctrine.machine_identity import machine_id_hash


# Each measurement a goal's prose is held to, the declared keys bounding it, and whether the bound
# value is itself over. A line count counts whole items, so its bound names the first count that is
# too many; a code-point count measures one span, so its bound names the longest span still allowed.
_GOAL_METRIC_BOUNDS: dict[str, tuple[str, str, bool]] = {
    "nonblank_lines": (
        "ingestable_document.target_nonblank_line_count",
        "ingestable_document.hard_nonblank_line_count",
        True,
    ),
    "longest_line_codepoints": (
        "ingestable_document.target_line_code_points",
        "ingestable_document.hard_line_code_points",
        False,
    ),
}


_PAYLOAD_MAX_BYTES = 8 * 1024 * 1024
# The search row bound lives in configuration.toml so an operator can raise it without a code change.
_ROWS_LIMIT_KEY = "record_search.rows_limit"
@dataclass(frozen=True)
class CreatorProvenance:
    """Creator provenance derived from trusted process context, never public payload data."""

    machine_id_hash: str
    creator_kind: str = "deterministic_tool"
    model_execution_id: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "model_execution_id": self.model_execution_id,
            "machine_id_hash": self.machine_id_hash,
            "creator_kind": self.creator_kind,
        }


_CURRENT_MODEL_EXECUTION_PROVENANCE: ContextVar[CreatorProvenance | None] = ContextVar(
    "kaizen_current_model_execution_provenance",
    default=None,
)


def creator_provenance() -> CreatorProvenance:
    """Return one atomic trusted provenance tuple, never a caller-composed mixture."""

    execution_provenance = _CURRENT_MODEL_EXECUTION_PROVENANCE.get()
    if execution_provenance is not None:
        return execution_provenance
    return CreatorProvenance(
        machine_id_hash=machine_id_hash(),
        creator_kind="deterministic_tool",
        model_execution_id=None,
    )


@contextmanager
def _trusted_model_execution_context(provenance: CreatorProvenance) -> Iterator[None]:
    """Bind an already validated model execution for the current process context.

    The validating public service lives in ``model_execution_records``. Keeping this
    primitive private prevents record payloads from becoming a provenance surface.
    ``ContextVar`` also keeps concurrent async invocations and nested contexts isolated.
    """

    if provenance.creator_kind != "model" or provenance.model_execution_id is None:
        raise RuntimeError("trusted model-execution provenance must name one model execution")
    token = _CURRENT_MODEL_EXECUTION_PROVENANCE.set(provenance)
    try:
        yield
    finally:
        _CURRENT_MODEL_EXECUTION_PROVENANCE.reset(token)


def load_payload(args: Any) -> dict[str, Any]:
    """Load one bounded strict JSON object from the bootstrap file surface."""

    inline = getattr(args, "payload_json", None)
    file_path = getattr(args, "payload_json_file", None)
    if inline is not None:
        raise KaizenDenied(
            "DENIED_PAYLOAD_FILE_REQUIRED",
            {"required_action": word('runtime.savmi.planning.payload_file', flag_input_json=flag('--input_json'))},
            exit_code=2,
        )
    if not file_path:
        return {}
    path = Path(file_path)
    try:
        payload_bytes = path.stat().st_size
    except OSError:
        payload_bytes = None
    if payload_bytes is not None and payload_bytes > _PAYLOAD_MAX_BYTES:
        raise KaizenDenied(
            "DENIED_PAYLOAD_TOO_LARGE",
            {"bytes": payload_bytes, "maximum_bytes": _PAYLOAD_MAX_BYTES},
            exit_code=2,
        )
    return strict_json_object(read_text_file(file_path))


def strict_json_object(raw: str) -> dict[str, Any]:
    """Parse one strict JSON object: a repeated key, NaN or Infinity, invalid JSON, or a value that is not an object
    is refused, the same way for a request file and for each line of a batch file."""

    def object_pairs(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        result: dict[str, Any] = {}
        for key, value in pairs:
            if key in result:
                raise exception(ValueError, 'runtime.neutral.json.duplicate', value=capture(key))
            result[key] = value
        return result

    try:
        payload = json.loads(
            raw,
            object_pairs_hook=object_pairs,
            parse_constant=lambda value: (_ for _ in ()).throw(exception(ValueError, 'runtime.neutral.json.nonfinite', value=capture(value))),
        )
    except (json.JSONDecodeError, ValueError) as error:
        reason = capture(error, conversion='s')
        raise attach_denial(KaizenDenied(
            "DENIED_PAYLOAD_JSON_INVALID",
            {"reason": reason.canonical, "required_action": word('runtime.savmi.planning.strict_object')},
            exit_code=2,
        ), reason=reason) from error
    if not isinstance(payload, dict):
        raise KaizenDenied(
            "DENIED_PAYLOAD_TYPE",
            {"required_action": word('runtime.savmi.planning.object_required')},
            exit_code=2,
        )
    return payload


def reject_unknown(payload: dict[str, Any], allowed: Iterable[str]) -> None:
    """Reject every action-irrelevant or internal field before effects."""

    allowed_set = frozenset(allowed)
    unknown = sorted(set(payload) - allowed_set)
    if unknown:
        raise KaizenDenied(
            "DENIED_PAYLOAD_FIELDS",
            {"unknown_fields": unknown, "allowed_fields": sorted(allowed_set),
             "required_action": word('runtime.savmi.planning.unknown_fields', flag_help=flag('--help'))},
            exit_code=2,
        )


def required_text(payload: dict[str, Any], field: str) -> str:
    value = payload.get(field)
    if not isinstance(value, str) or not value.strip():
        raise KaizenDenied(
            "DENIED_REQUIRED_FIELDS",
            {"fields": [field], "required_action": word('runtime.savmi.planning.text_required', field=field)},
            exit_code=2,
        )
    return value.strip()


def optional_text(payload: dict[str, Any], field: str, default: str = "") -> str:
    value = payload.get(field, default)
    if not isinstance(value, str):
        raise KaizenDenied(
            "DENIED_FIELD_TYPE",
            {"field": field, "expected": "string", "required_action": word('runtime.savmi.planning.text_type', field=field)},
            exit_code=2,
        )
    return value.strip()


def required_id(payload: dict[str, Any], field: str) -> str:
    return required_text(payload, field)


def named_ids(payload: dict[str, Any], field: str, code: str, what: str) -> list[str]:
    """The nonempty, deduplicated id list a purge names, or a denial under the caller's code."""

    named = payload.get(field)
    if (not isinstance(named, list) or not named
            or any(not isinstance(item, str) or not item.strip() for item in named)):
        raise KaizenDenied(
            code, {"required_action": word('runtime.savmi.planning.purge_ids', what=what)}, exit_code=2,
        )
    return list(dict.fromkeys(item.strip() for item in named))


def require_all(payload: dict[str, Any], *fields: str) -> None:
    """Deny once naming every missing field, instead of once per submission.

    Checking one field and refusing on it hides the rest: a caller missing three required fields
    submits three times and reads three denials, which is indistinguishable from a contract that
    changes between attempts. Call this before reading fields individually, so the first refusal
    carries the whole requirement.
    """

    missing = [
        field
        for field in fields
        if not isinstance(payload.get(field), str) or not payload[field].strip()
    ]
    if missing:
        raise KaizenDenied(
            "DENIED_REQUIRED_FIELDS",
            {
                "fields": missing,
                "required_action": word('runtime.savmi.planning.required_fields', fields=', '.join(missing)),
            },
            exit_code=2,
        )


def request_identity(payload: dict[str, Any], operation: str, action: str,
                     *, target: str | None = None) -> tuple[str, str]:
    """Return a required caller retry key and canonical exact-input hash."""

    request_id = required_id(payload, "request_id")
    if len(request_id) > 200:
        raise KaizenDenied("DENIED_REQUEST_ID_INVALID", {"maximum_codepoints": 200,
                           "required_action": word('runtime.savmi.planning.request_id_length')}, exit_code=2)
    return request_id, utc_text_hash({"version": 2, "operation": operation, "action": action,
                                      "target": target, "payload": payload})


def replay_receipt(conn: Any, request_id: str, operation: str, action: str,
                   payload_hash: str) -> dict[str, Any] | None:
    row = conn.execute(
        "SELECT operation,action,payload_hash,result_id,result_revision_id,result_hash,result_json "
        "FROM operation_receipt WHERE request_id=?",
        (request_id,),
    ).fetchone()
    if row is None:
        return None
    if (row[0], row[1], row[2]) != (operation, action, payload_hash):
        raise KaizenDenied(
            "DENIED_REQUEST_ID_CONFLICT",
            {"request_id": request_id, "recorded_operation": row[0], "recorded_action": row[1],
             "required_action": word('runtime.savmi.planning.request_id_conflict')},
            exit_code=2,
        )
    if row[6] is None:
        raise KaizenDenied(
            "DENIED_RECEIPT_RESULT_UNAVAILABLE",
            {"request_id": request_id, "result_id": row[3], "result_revision_id": row[4],
             "required_action": word('runtime.savmi.planning.receipt_incomplete')},
            exit_code=2,
        )
    try:
        result = json.loads(row[6])
    except (TypeError, ValueError):
        raise KaizenDenied("DENIED_RECEIPT_RESULT_INVALID", {"request_id": request_id}, exit_code=1) from None
    if not isinstance(result, dict):
        raise KaizenDenied("DENIED_RECEIPT_RESULT_INVALID", {"request_id": request_id}, exit_code=1)
    return {**result, "replayed": True}


def insert_receipt(conn: Any, *, request_id: str, operation: str, action: str,
                   payload_hash: str, result_id: str, result_revision_id: str | None,
                   result_hash: str, created_at: str, provenance: dict[str, Any],
                   result: dict[str, Any]) -> None:
    conn.execute(
        "INSERT INTO operation_receipt "
        "(request_id,operation,action,payload_hash,state,result_id,result_revision_id,"
        "result_hash,created_at,updated_at,model_execution_id,machine_id_hash,creator_kind,result_json)"
        " VALUES (?,?,?,?,'completed',?,?,?,?,?,?,?,?,?)",
        (
            request_id, operation, action, payload_hash, result_id, result_revision_id, result_hash,
            created_at, created_at, provenance["model_execution_id"], provenance["machine_id_hash"],
            provenance["creator_kind"], json_text(result, sort_keys=True),
        ),
    )


def positive_int(payload: dict[str, Any], field: str, *, default: int | None = None) -> int:
    value = payload.get(field, default)
    if type(value) is not int or value <= 0:
        raise KaizenDenied(
            "DENIED_FIELD_VALUE",
            {"field": field, "expected": word('runtime.core.answer.positive_integer'), "value": value,
             "required_action": word('runtime.savmi.planning.positive_integer', field=field)},
            exit_code=2,
        )
    return value


def page_limit(value: Any, *, default: int = 100, maximum: int | None = None) -> int:
    """Validate one bounded read-page size without accepting booleans as integers.

    The bound is record_search.rows_limit in configuration.toml unless the caller passes its own.
    """

    if maximum is None:
        maximum = integer(_ROWS_LIMIT_KEY)
    candidate = default if value is None else value
    if isinstance(candidate, str):
        try:
            candidate = int(candidate)
        except ValueError:
            candidate = None
    if type(candidate) is not int or candidate < 1 or candidate > maximum:
        raise KaizenDenied(
            "DENIED_LIMIT_INVALID",
            {"limit": value, "minimum": 1, "maximum": maximum},
            exit_code=2,
        )
    return candidate


def encode_page_cursor(scope: str, values: list[Any]) -> str:
    """Encode a small opaque keyset cursor bound to one exact read surface."""

    raw = json_text({"scope": scope, "values": values}, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def decode_page_cursor(cursor: Any, *, scope: str, value_count: int) -> list[Any] | None:
    """Decode and validate an opaque keyset cursor before constructing a query."""

    if cursor in (None, ""):
        return None
    if not isinstance(cursor, str) or len(cursor) > 4096:
        raise KaizenDenied(
            "DENIED_CURSOR_INVALID",
            {"scope": scope, "required_action": word('runtime.savmi.planning.cursor_exact')},
            exit_code=2,
        )
    try:
        padded = cursor + ("=" * (-len(cursor) % 4))
        raw = base64.b64decode(padded.encode("ascii"), altchars=b"-_", validate=True)
        payload = json.loads(raw.decode("utf-8"))
    except (UnicodeEncodeError, UnicodeDecodeError, binascii.Error, json.JSONDecodeError) as error:
        raise KaizenDenied(
            "DENIED_CURSOR_INVALID",
            {"scope": scope, "required_action": word('runtime.savmi.planning.cursor_exact')},
            exit_code=2,
        ) from error
    if (
        not isinstance(payload, dict)
        or set(payload) != {"scope", "values"}
        or payload.get("scope") != scope
        or not isinstance(payload.get("values"), list)
        or len(payload["values"]) != value_count
    ):
        raise KaizenDenied(
            "DENIED_CURSOR_INVALID",
            {"scope": scope, "required_action": word('runtime.savmi.planning.cursor_exact')},
            exit_code=2,
        )
    return payload["values"]


def dense_order(items: list[dict[str, Any]], field: str) -> None:
    observed = [positive_int(item, field) for item in items]
    expected = list(range(1, len(items) + 1))
    if observed != expected:
        raise KaizenDenied(
            "DENIED_ORDER_NOT_DENSE",
            {"field": field, "observed": observed, "expected": expected,
             "required_action": word('runtime.savmi.planning.contiguous_order', field=field, value=len(items))},
            exit_code=2,
        )


def validate_record_text(summary: str, body: str, *, record_type: str | None = None) -> None:
    validate_text_fields({"summary": summary, "body": body}, record_type=record_type)


def validate_goal_admission(fields: dict[str, str]) -> list[dict[str, Any]]:
    """Refuse a goal whose prose exceeds a declared bound; return the targets it merely passed."""

    from . import configuration_settings

    keys = tuple(
        key
        for target, hard, _exclusive in _GOAL_METRIC_BOUNDS.values()
        for key in (target, hard)
    )
    limits = configuration_settings.integers(*keys, leaf="goal admission")

    text = "\n".join(
        fields[name]
        for name in (
            "title", "summary", "goal_text", "scope_text", "assumptions", "acceptance_criteria",
        )
    )
    nonblank = [line for line in text.splitlines() if line.strip()]
    metrics = {
        "nonblank_lines": len(nonblank),
        "longest_line_codepoints": max((len(line) for line in nonblank), default=0),
    }

    def over(observed: int, limit: int, exclusive: bool) -> bool:
        return observed >= limit if exclusive else observed > limit

    violations = {
        metric: {"observed": metrics[metric], "limit": limits[hard], "declared_as": hard}
        for metric, (_target, hard, exclusive) in _GOAL_METRIC_BOUNDS.items()
        if over(metrics[metric], limits[hard], exclusive)
    }
    if violations:
        raise KaizenDenied(
            "DENIED_GOAL_DECOMPOSITION_REQUIRED",
            {
                "measurements": metrics,
                "violations": violations,
                "required_action": word('runtime.savmi.planning.goal_split'),
            },
            exit_code=2,
        )
    return [
        {"metric": metric, "observed": metrics[metric], "target": limits[target],
         "declared_as": target}
        for metric, (target, _hard, exclusive) in _GOAL_METRIC_BOUNDS.items()
        if over(metrics[metric], limits[target], exclusive)
    ]


__all__ = [
    "CreatorProvenance",
    "creator_provenance",
    "dense_order",
    "load_payload",
    "named_ids",
    "optional_text",
    "positive_int",
    "reject_unknown",
    "replay_receipt",
    "request_identity",
    "required_id",
    "required_text",
    "insert_receipt",
    "validate_goal_admission",
    "validate_record_text",
]
