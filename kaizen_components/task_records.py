"""Task records."""
from __future__ import annotations

from kaizen_components.language_text import flag, word

from typing import Any
from kaizen_components import TOOL_VERSION
from kaizen_components.artifact_records import cited_files, record_file
from kaizen_components.db import fetch_all, fetch_one, new_id, now
from kaizen_components.denials import KaizenDenied
from kaizen_components.hashing import validate_text_fields
from kaizen_components.paths import read_text_file
from kaizen_components.text_search import like_pattern
from kaizen_components.glld_records import LIFECYCLE_TABLES, bounded_error_excerpt, insert_lifecycle_conn, normalize_category, normalize_priority, optional_text, revision_hash, validate_lifecycle_schema
from kaizen_components.orchestration.git_state import capture_git_state


def _text_arg(args: Any, name: str, default: str = "") -> str:
    """Resolves a text arg, falling back to `<name>_file` (read_text_file) then `default`."""
    value = getattr(args, name, None)
    if value is None:
        file_value = getattr(args, f"{name}_file", None)
        if file_value:
            return read_text_file(file_value)
        return default
    return value


def _base_fields(args: Any, *, kind: str, title_required: bool = True) -> dict[str, str]:
    """Assembles common lifecycle fields from args (title required unless `title_required=False`); validates summary/body."""
    title = _text_arg(args, "title", "")
    if title_required and not title:
        raise KaizenDenied(
            "DENIED_TITLE_REQUIRED",
            {"field": "title", "required_action": word('runtime.savmi.records.task_title', flag_input_json=flag('--input_json'))},
            exit_code=2,
        )
    fields = {
        "scope": getattr(args, "scope", None) or "project",
        "status": getattr(args, "status", None) or "active",
        "title": title,
        "summary": _text_arg(args, "summary", ""),
        "body": _text_arg(args, "body", ""),
        "source_task_id": getattr(args, "task_id", None) or "",
        "source_command": getattr(args, "operation", None) or "",
        "writer_role": getattr(args, "writer_role", None) or "agent",
    }
    validate_text_fields({"summary": fields["summary"], "body": fields["body"]},
                         record_type="task" if kind == "tasks" else kind)
    return fields


def _prepare_lifecycle_record(
    kind: str,
    args: Any,
    *,
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Validate and freeze one lifecycle creation before its write transaction begins."""

    _table, _rev_table, _rev_fk, prefix = LIFECYCLE_TABLES[kind]
    fields = _base_fields(args, kind=kind)
    extra = dict(extra or {})
    files = []
    if kind == "learning":
        files = cited_files(getattr(args, "evidence_paths", None), field="evidence_paths", required=False)
        category = normalize_category(getattr(args, "category", None))
        priority = normalize_priority(getattr(args, "priority", None))
        commit_sha, commit_dirty = capture_git_state()
        extra.update(
            category=category,
            priority=priority,
            surfaced_by_command=optional_text(args, "surfaced_by_command"),
            exit_code=getattr(args, "exit_code", None),
            error_excerpt=bounded_error_excerpt(args),
            commit_sha=commit_sha,
            commit_dirty=commit_dirty,
            repro=optional_text(args, "repro"),
        )
        evidence = {
            name: extra[name]
            for name in ("surfaced_by_command", "exit_code", "error_excerpt", "repro")
            if extra[name] is not None
        }
        validate_lifecycle_schema(kind, fields, {"category": category, "priority": priority, **evidence})
    else:
        validate_lifecycle_schema(kind, fields)
    record_id = new_id(prefix)
    revision_id = new_id(f"{prefix}r")
    created = now()
    content_hash = revision_hash(
        kind,
        record_id,
        summary=fields["summary"],
        body=fields["body"],
        status=fields["status"],
        timestamp=created,
        revision_number=1,
        triage=extra if kind == "learning" else None,
    )

    result = {
        "status": "OK",
        "id": record_id,
        "revision_id": revision_id,
        "content_hash": content_hash,
    }
    if kind == "learning":
        result.update(category=extra["category"], priority=extra["priority"])
    return {
        "kind": kind,
        "record_id": record_id,
        "revision_id": revision_id,
        "created": created,
        "fields": fields,
        "content_hash": content_hash,
        "extra": extra,
        "files": files,
        "result": result,
    }


def _insert_prepared_lifecycle_conn(conn: Any, prepared: dict[str, Any]) -> dict[str, Any]:
    """Insert a validated lifecycle creation on the caller's existing transaction, recording a LEARNING's cited files."""

    extra, result = dict(prepared["extra"]), dict(prepared["result"])
    if prepared["kind"] == "learning":
        extra["artifact_ids"] = result["artifact_ids"] = [
            record_file(conn, file, kind="evidence") for file in prepared["files"]]
    insert_lifecycle_conn(
        conn,
        prepared["kind"],
        record_id=prepared["record_id"],
        revision_id=prepared["revision_id"],
        created=prepared["created"],
        fields=prepared["fields"],
        content_hash=prepared["content_hash"],
        extra=extra,
    )
    return result


def list_records(table: str, args: Any) -> dict[str, Any]:
    """Recent records DESC (`--limit` default 20); `table` MUST be a trusted literal (identifier is f-string-interpolated, not bound)."""
    limit = int(getattr(args, "limit", None) or 20)
    rows = fetch_all(
        f"SELECT id, status, scope, title, summary, created_at FROM {table} "
        "ORDER BY created_at DESC LIMIT ?",
        (limit,),
    )
    records = [
        {"id": r[0], "status": r[1], "scope": r[2], "title": r[3], "summary": r[4], "created_at": r[5]}
        for r in rows
    ]
    return {"status": "OK", "records": records, "count": len(records)}


def query_records(table: str, args: Any) -> dict[str, Any]:
    """Escaped-LIKE search over title/summary/body; requires `--query`; same trusted-`table` caveat."""
    query = getattr(args, "query", None) or ""
    if not query:
        raise KaizenDenied("DENIED_QUERY_REQUIRED", {"required_action": word('runtime.savmi.records.task_query', flag_query=flag('--query'))}, exit_code=2)
    pattern = like_pattern(query)
    rows = fetch_all(
        f"SELECT id, status, scope, title, summary, created_at FROM {table} "
        "WHERE (title LIKE ? ESCAPE '\\' OR summary LIKE ? ESCAPE '\\' OR body LIKE ? ESCAPE '\\') "
        "ORDER BY created_at DESC LIMIT ?",
        (pattern, pattern, pattern, int(getattr(args, "limit", None) or 20)),
    )
    records = [
        {"id": r[0], "status": r[1], "scope": r[2], "title": r[3], "summary": r[4], "created_at": r[5]}
        for r in rows
    ]
    return {"status": "OK", "records": records, "count": len(records), "query": query}


def inspect_record(table: str, args: Any) -> dict[str, Any]:
    """Return a full head row plus ordered hash-chain history for lifecycle tables."""
    record_id = getattr(args, "id", None)
    if not record_id:
        raise KaizenDenied("DENIED_ID_REQUIRED", {"required_action": word('runtime.savmi.records.record_id', flag_id=flag('--id'))}, exit_code=2)
    row = fetch_one(f"SELECT * FROM {table} WHERE id = ?", (record_id,))
    if row is None:
        raise KaizenDenied("DENIED_RECORD_NOT_FOUND", {"id": record_id, "table": table}, exit_code=1)
    columns = [r[1] for r in fetch_all(f"PRAGMA table_info({table})")]
    record = dict(zip(columns, row))
    result: dict[str, Any] = {"status": "OK", "record": record}
    lifecycle = next((entry for entry in LIFECYCLE_TABLES.values() if entry[0] == table), None)
    if lifecycle is None:
        return result
    _head_table, rev_table, rev_fk, _prefix = lifecycle
    revision_columns = [r[1] for r in fetch_all(f"PRAGMA table_info({rev_table})")]
    revision_rows = fetch_all(
        f"SELECT {rev_table}.* FROM {rev_table} JOIN {table} root ON root.id = {rev_table}.{rev_fk} "
        f"WHERE {rev_table}.{rev_fk} = ? "
        f"ORDER BY {rev_table}.revision_number, {rev_table}.created_at, {rev_table}.id",
        (record_id,),
    )
    history: list[dict[str, Any]] = []
    prior_hash: str | None = None
    chain_valid = True
    for index, revision_row in enumerate(revision_rows):
        revision = dict(zip(revision_columns, revision_row))
        linked = revision.get("previous_hash") is None if index == 0 else revision.get("previous_hash") == prior_hash
        revision["chain_link_valid"] = linked
        chain_valid = chain_valid and linked
        prior_hash = revision.get("content_hash")
        history.append(revision)
    result.update(history=history, revision_count=len(history), revision_chain_valid=chain_valid)
    if table == "learning":
        if record.get("category") is None:
            record["category"] = normalize_category(None)
        if record.get("priority") is None:
            record["priority"] = normalize_priority(None)
    return result


def learned_context(learned_id: str) -> dict[str, Any]:
    """One lesson with the chain it sits in, behind `verify learned trace`.

    The record carries the LEARNING the lesson was promoted from and the GOTCHA promoted from the
    lesson when one exists, plus a one-line narrative, so a reader consumes the lesson and its origin
    in one read instead of stitching three. Read-only. A lesson whose LEARNING was never recorded is
    refused rather than served without its origin.
    """
    row = fetch_one(
        "SELECT id, title, summary, created_at, source_learning_id FROM learned WHERE id = ?",
        (learned_id,),
    )
    if row is None:
        raise KaizenDenied(
            "DENIED_RECORD_NOT_FOUND", {"id": learned_id, "table": "learned"}, exit_code=1
        )
    lesson_id, title, summary, created_at, source_learning_id = row
    learning = None
    if source_learning_id:
        learning = fetch_one(
            "SELECT id, title, summary FROM learning WHERE id = ?", (source_learning_id,),
        )
    if learning is None:
        raise KaizenDenied(
            "DENIED_LEARNED_LINEAGE_MISSING",
            {
                "id": lesson_id,
                "source_learning_id": source_learning_id,
                "required_action": word('runtime.savmi.records.learned_trace'),
            },
            exit_code=2,
        )
    chain: dict[str, Any] = {
        "learning": {"id": learning[0], "title": learning[1], "summary": learning[2]},
    }
    narrative_parts = [word('runtime.savmi.records.narrative_learning', value=f'{learning[2]}'), word('runtime.savmi.records.narrative_learned', summary=f'{summary}')]
    gotcha = fetch_one(
        "SELECT id, title, summary FROM gotcha WHERE source_learned_id = ? ORDER BY created_at, id LIMIT 1",
        (lesson_id,),
    )
    if gotcha:
        chain["gotcha"] = {"id": gotcha[0], "title": gotcha[1], "summary": gotcha[2]}
        narrative_parts.append(word('runtime.savmi.records.narrative_gotcha', value=f'{gotcha[2]}'))
    return {
        "status": "OK",
        "record": {
            "id": lesson_id,
            "title": title,
            "summary": summary,
            "created_at": created_at,
            "chain": chain,
            "narrative": " -> ".join(narrative_parts),
        },
    }


def version_payload() -> dict[str, Any]:
    """Returns TOOL_VERSION status payload (trivial; minor gap)."""
    return {"status": "OK", "tool_version": TOOL_VERSION}



__all__ = ['inspect_record', 'learned_context', 'list_records', 'query_records', 'version_payload']

