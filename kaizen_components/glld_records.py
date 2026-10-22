"""LEARNING, LEARNED, and GOTCHA record helpers independent of the command surface."""

from __future__ import annotations

from kaizen_components.language_text import command, word

from collections.abc import Mapping
from typing import Any

from .configuration_settings import integer
from .denials import KaizenDenied
from .hashing import utc_text_hash
from .json_text import json_text
from .paths import read_text_file
from .schemas import get_schema, has_schema, registry_vocabulary, validate_record


DEFAULT_LEARNING_CATEGORY = "behavior"
DEFAULT_PRIORITY = "normal"
# The inline excerpt bound is declared in configuration.toml, counted in Unicode code points.
_ERROR_EXCERPT_KEY = "record_text.learning_error_excerpt_character_limit"
LIFECYCLE_TABLES = {
    "gotcha": ("gotcha", "gotcha_revision", "gotcha_id", "got"),
    "learning": ("learning", "learning_revision", "learning_id", "l"),
    "learned": ("learned", "learned_revision", "learned_id", "ld"),
    "tasks": ("tasks", "task_revision", "task_id", "t"),
}
# The write-once evidence a LEARNING carries, with the file forms of its text arguments.
LEARNING_EVIDENCE_ARGUMENTS = (
    "surfaced_by_command",
    "exit_code",
    "error_excerpt",
    "error_excerpt_file",
    "commit_sha",
    "commit_dirty",
    "repro",
    "repro_file",
    "evidence_paths",
)
# The statuses a revision may set. A LEARNING stays active until a later record supersedes it; a
# GOTCHA stays active until its fix resolves it or a later GOTCHA supersedes it.
REVISION_STATUSES: dict[str, tuple[str, ...]] = {
    "learning": ("active", "superseded"),
    "gotcha": ("active", "resolved", "superseded"),
}


def revision_hash(
    kind: str,
    record_id: str,
    *,
    summary: str,
    body: str,
    status: str,
    timestamp: str,
    revision_number: int,
    triage: dict[str, Any] | None = None,
) -> str:
    """Hash a lifecycle revision's mutable content plus its unique revision identity."""
    payload: dict[str, Any] = {
        "id": record_id,
        "summary": summary,
        "body": body,
        "status": status,
        "timestamp": timestamp,
        "revision_number": revision_number,
    }
    if kind == "learning" and triage is not None:
        payload.update(category=triage["category"], priority=triage["priority"])
    return utc_text_hash(payload)


def validate_lifecycle_schema(
    kind: str,
    fields: dict[str, Any],
    extra_fields: dict[str, Any] | None = None,
) -> None:
    """Validate fields declared by the current compact schema; later declarations activate in place."""
    if not has_schema(kind):
        return
    candidate = {
        "title": fields["title"],
        "summary": fields["summary"],
        "body": fields["body"],
        "scope": fields["scope"],
        "status": fields["status"],
        "writer_role": fields["writer_role"],
    }
    if fields["source_task_id"]:
        candidate["task_id"] = fields["source_task_id"]
    candidate.update(extra_fields or {})
    allowed = get_schema(kind)["fields"]
    validate_record(kind, {key: value for key, value in candidate.items() if key in allowed})


def insert_lifecycle_conn(
    conn: Any,
    kind: str,
    *,
    record_id: str,
    revision_id: str,
    created: str,
    fields: dict[str, Any],
    content_hash: str,
    extra: dict[str, Any],
) -> None:
    """Insert one lifecycle head and revision on an existing write transaction."""
    table, rev_table, rev_fk, _prefix = LIFECYCLE_TABLES[kind]
    columns = [
        "id", "created_at", "updated_at", "scope", "status", "title", "summary", "body",
        "source_command", "writer_role",
    ]
    values = [
        record_id, created, created, fields["scope"], fields["status"], fields["title"],
        fields["summary"], fields["body"], fields["source_command"], fields["writer_role"],
    ]
    if table != "tasks":
        columns.extend(["source_task_id", "artifact_ids_json"])
        values.extend([fields["source_task_id"] or None,
                       json_text(extra.get("artifact_ids", []), separators=(",", ":"))])
    if table == "gotcha":
        columns.extend(["source_learned_id", "fix_plan_id"])
        values.extend([extra.get("source_learned_id"), extra.get("fix_plan_id")])
    if table == "learning":
        columns.extend(
            [
                "category", "priority", "surfaced_by_command", "exit_code", "error_excerpt", "commit_sha",
                "commit_dirty", "repro",
            ]
        )
        values.extend(
            [
                extra["category"], extra["priority"], extra.get("surfaced_by_command"), extra.get("exit_code"),
                extra.get("error_excerpt"), extra.get("commit_sha"), extra.get("commit_dirty"), extra.get("repro"),
            ]
        )
    if table == "learned":
        columns.extend(["source_learning_id", "root_cause", "rejected_alternative", "evidence_ids", "evidence_hash"])
        values.extend([
            extra.get("source_learning_id"), extra.get("root_cause"), extra.get("rejected_alternative"),
            extra.get("evidence_ids"), extra.get("evidence_hash"),
        ])
    columns.extend(["content_hash", "current_revision_id"])
    values.extend([content_hash, revision_id])
    conn.execute(
        f"INSERT INTO {table} ({', '.join(columns)}) VALUES ({', '.join('?' for _ in values)})",
        tuple(values),
    )

    revision_columns = [
        "id", rev_fk, "created_at", "revision_number", "summary", "body", "status", "content_hash",
        "previous_hash", "source_command",
    ]
    revision_values: list[Any] = [
        revision_id, record_id, created, 1, fields["summary"], fields["body"], fields["status"],
        content_hash, None, fields["source_command"],
    ]
    if table == "learning":
        revision_columns.extend(["category", "priority"])
        revision_values.extend([extra["category"], extra["priority"]])
    conn.execute(
        f"INSERT INTO {rev_table} ({', '.join(revision_columns)}) "
        f"VALUES ({', '.join('?' for _ in revision_values)})",
        tuple(revision_values),
    )


def _enum_values(name: str) -> tuple[str, ...]:
    values = registry_vocabulary.KAIZEN_ENUMS.get(name, ())
    return tuple(str(value) for value in values)


def normalize_category(value: Any) -> str:
    """Return an exact LEARNING category, applying the behavior fallback."""
    category = DEFAULT_LEARNING_CATEGORY if value is None else value
    allowed = _enum_values("learning_category")
    if not isinstance(category, str) or category not in allowed:
        raise KaizenDenied(
            "DENIED_LEARNING_CATEGORY_INVALID",
            {
                "category": category,
                "allowed": list(allowed),
                "required_action": word('core.verify.evidence.category', record_kind=word("area.learning").upper()),
            },
            exit_code=2,
        )
    return category


def normalize_priority(value: Any) -> str:
    """Return an exact shared priority, applying the normal default."""
    priority = DEFAULT_PRIORITY if value is None else value
    allowed = _enum_values("priority")
    if not isinstance(priority, str) or priority not in allowed:
        raise KaizenDenied(
            "DENIED_PRIORITY_INVALID",
            {
                "priority": priority,
                "allowed": list(allowed),
                "required_action": word('core.verify.evidence.priority'),
            },
            exit_code=2,
        )
    return priority


def revision_status(kind: str, value: Any) -> str | None:
    """Return the status a revision of ``kind`` may set, or None when the revision keeps the current one."""
    allowed = REVISION_STATUSES.get(kind)
    if value is None or allowed is None:
        return value
    if not isinstance(value, str) or value not in allowed:
        raise KaizenDenied(
            "DENIED_STATUS_INVALID",
            {
                "status": value,
                "allowed": list(allowed),
                "required_action": word('core.verify.evidence.status', record_kind=word("area." + kind).upper(), field_status=word("field.status")),
            },
            exit_code=2,
        )
    return value


def optional_text(args: Any, name: str) -> str | None:
    """Resolve an optional text value and its matching ``_file`` argument."""
    value = getattr(args, name, None)
    if value is not None:
        return value
    file_value = getattr(args, f"{name}_file", None)
    if file_value:
        return read_text_file(file_value)
    return None


def bounded_error_excerpt(args: Any) -> str | None:
    """Resolve LEARNING error evidence and deny text past the configured inline excerpt limit."""

    value = optional_text(args, "error_excerpt")
    if value is None:
        return None
    maximum = integer(_ERROR_EXCERPT_KEY)
    if len(value) > maximum:
        raise KaizenDenied(
            "DENIED_LEARNING_ERROR_EXCERPT_TOO_LARGE",
            {
                "actual_chars": len(value),
                "max_chars": maximum,
                "required_action": (
                    word('core.verify.evidence.excerpt', maximum=f'{maximum}')
                ),
            },
            exit_code=2,
        )
    return value


def category_definition(category: str) -> str | None:
    definitions = getattr(registry_vocabulary, "LEARNING_CATEGORY_DEFINITIONS", {})
    return definitions.get(category) if isinstance(definitions, Mapping) else None


def deny_evidence_edit(args: Any) -> None:
    """Refuse any LEARNING revision that mutates write-once evidence."""
    attempted: list[str] = []
    for name in LEARNING_EVIDENCE_ARGUMENTS:
        value = getattr(args, name, None)
        if value is None or value == []:
            continue
        attempted.append(name)
    if attempted:
        raise KaizenDenied(
            "DENIED_LEARNING_EVIDENCE_IMMUTABLE",
            {
                "fields": sorted(set(attempted)),
                "required_action": word('core.verify.evidence.immutable', record_kind=word("area.learning").upper(), command_purge=command("manage", "database", "purge")),
            },
            exit_code=2,
        )


__all__ = [
    "DEFAULT_LEARNING_CATEGORY",
    "DEFAULT_PRIORITY",
    "LEARNING_EVIDENCE_ARGUMENTS",
    "LIFECYCLE_TABLES",
    "REVISION_STATUSES",
    "bounded_error_excerpt",
    "category_definition",
    "deny_evidence_edit",
    "insert_lifecycle_conn",
    "normalize_category",
    "normalize_priority",
    "optional_text",
    "revision_hash",
    "revision_status",
    "validate_lifecycle_schema",
]
