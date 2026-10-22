"""Register a provider transcript and reconcile its appended bytes into the session plane.

Two writers. ``register`` records that a transcript exists, binds it to its provider plane, and
imports everything present at that moment. ``reconcile`` re-reads a registered transcript, proves
the already-imported prefix is unchanged, and imports only what was appended since.

Both are task-free. A required task binding would make the automatic path impossible, and the audit
record is the ``import_attempt`` row every run writes, not a task link.
"""

from __future__ import annotations

from kaizen_components.json_text import json_text
from kaizen_components.language_text import flag, word

from typing import Any, NoReturn

from ..db import new_id, now, read_retry, write_tx
from ..denials import KaizenDenied
from ..hashing import utc_text_hash
from ..planning_support import (
    creator_provenance,
    reject_unknown,
)
from ..doctrine.machine_identity import machine_id_hash
from .claude_code import writer as claude_code
from .codex import writer as codex
from .parsers import PARSER_VERSIONS, PROVIDERS, detect_provider, parse
from .verification import read_transcript, source_set_digest, verify_growth
from .source_paths import resolve_source_path
from .storage import SESSION_TABLES, campaign_connection, resolve_source, source_sql

PLANES: dict[str, Any] = {"claude": claude_code, "codex": codex}


def _deny(code: str, **fields: Any) -> NoReturn:
    raise KaizenDenied(code, fields, exit_code=2)


def _require_provider(provider: Any) -> str:
    if provider not in PROVIDERS:
        _deny("DENIED_IMPORT_PROVIDER_UNKNOWN", provider=provider, allowed=list(PROVIDERS),
              required_action=word('runtime.manage.session.provider_unknown', value=f"{', '.join(PROVIDERS)}", flag_provider=flag('--provider')))
    return str(provider)


def _classify(conn: Any, native_session_id: str) -> str:
    """Whether a Kaizen-driven session wrote this transcript, or something outside Kaizen did.

    A driven session records the provider's own session id as its vendor resume key, so a match
    there is the one piece of evidence that ties a transcript to the Kaizen chain. Without a
    match the transcript is external, which is the honest default: registering a file by path
    proves who wrote it only when a durable row already says so.
    """
    row = conn.execute(
        "SELECT 1 FROM kaizen_agent_sessions WHERE (vendor_session_root_id = ? "
        "OR vendor_thread_id = ?) AND controller = 'kaizen_controlled'",
        (native_session_id, native_session_id)).fetchone()
    return "kaizen_controlled" if row else "externally_controlled"


def _observed(provider: str, session: Any, data: bytes, transcript_path: str,
              verified_bytes: int, verified_sha256: str, classification: str) -> dict[str, Any]:
    """The observed columns every provider session row carries, from one verified read."""
    growth = verify_growth(data, verified_bytes, verified_sha256, session.native_session_id)
    return {
        "transcript_path": transcript_path,
        "parser_version": PARSER_VERSIONS[provider],
        "controller_classification": classification,
        "source_machine_id_hash": machine_id_hash(),
        "observed_byte_length": growth["observed_byte_length"],
        "verified_prefix_bytes": growth["observed_byte_length"],
        "verified_prefix_sha256": _full_sha256(data),
        "state": "active",
        "grown_bytes": growth["grown_bytes"],
    }


def _full_sha256(data: bytes) -> str:
    import hashlib

    return hashlib.sha256(data).hexdigest()


def _record_attempt(conn: Any, *, provider: str, native_session_id: str, digest: str,
                    counts: dict[str, int], result_class: str,
                    diagnostic: str | None = None, state: str = "applied",
                    source_path: str | None = None) -> dict[str, Any]:
    provenance = creator_provenance().as_dict()
    attempt_id, created_at = new_id("ima"), now()
    candidates = sum(value for key, value in counts.items() if key != "skipped")
    payload = {
        "id": attempt_id, "state": state, "provider": provider,
        "native_session_id": native_session_id, "source_set_digest": digest,
        "parser_versions": json_text(PARSER_VERSIONS, sort_keys=True),
        "source_ids": json_text([source_path or native_session_id]),
        "candidate_count": candidates + counts.get("skipped", 0), "imported_count": candidates,
        "ignored_count": counts.get("skipped", 0), "error_count": int(state == "failed"),
        "result_class": result_class, "diagnostic": diagnostic,
        "applied_at": created_at if state == "applied" else None, "created_at": created_at,
    }
    payload["content_hash"] = utc_text_hash({**payload, **provenance})
    payload.update(provenance)
    columns = ", ".join(payload)
    markers = ", ".join("?" for _ in payload)
    conn.execute(f"INSERT INTO import_attempt ({columns}) VALUES ({markers})",
                 tuple(payload.values()))
    return {"id": attempt_id, "created_at": created_at, "content_hash": payload["content_hash"]}


def _finalize_attempt(conn: Any, attempt: dict[str, Any], counts: dict[str, int], imported: bool) -> None:
    cursor = conn.execute("SELECT * FROM import_attempt WHERE id = ?", (attempt["id"],))
    payload = dict(zip((column[0] for column in cursor.description), cursor.fetchone()))
    count = sum(value for key, value in counts.items() if key != "skipped")
    skipped = counts.get("skipped", 0)
    values = {"candidate_count": count + skipped, "imported_count": count,
              "ignored_count": skipped, "result_class": "imported" if imported else "replayed"}
    payload.update(values)
    content_hash = utc_text_hash({key: value for key, value in payload.items() if key != "content_hash"})
    values["content_hash"] = content_hash
    assignments = ", ".join(f"{key} = ?" for key in values)
    conn.execute(f"UPDATE import_attempt SET {assignments} WHERE id = ?", (*values.values(), attempt["id"]))
    attempt["content_hash"] = content_hash


def _failure_attempt(conn: Any, context: dict[str, Any], error: KaizenDenied) -> dict[str, Any]:
    provider, identity = context["provider"], context.get("native_session_id", "")
    data = context.get("data")
    digest = source_set_digest(provider, identity, PARSER_VERSIONS[provider], data) if data is not None else \
        utc_text_hash({"provider": provider, "source_path": context["path"], "source_unreadable": True})
    conflict = error.code in {"DENIED_TRANSCRIPT_SHRANK", "DENIED_TRANSCRIPT_PREFIX_CHANGED",
                              "DENIED_IMPORT_SESSION_IDENTITY_CHANGED", "DENIED_PROVIDER_SOURCE_CONFLICT"}
    return _record_attempt(conn, provider=provider, native_session_id=identity, digest=digest,
                           counts={}, result_class="conflict" if conflict else "error",
                           state="failed", source_path=context["path"], diagnostic=error.code)


def _audit_failure(context: dict[str, Any], error: KaizenDenied) -> None:
    """Report unavailable failure auditing without replacing the primary refusal."""
    if not context.get("started"):
        return
    try:
        attempt = write_tx(lambda conn, _: _failure_attempt(conn, context, error),
                           session_import_providers=(context["provider"],))
    except Exception as cause:
        diagnostic = {"error_type": type(cause).__name__,
                      "required_action": word('runtime.manage.session.audit_unavailable')}
        if isinstance(cause, KaizenDenied):
            diagnostic["code"] = cause.code
            diagnostic["required_action"] = cause.fields.get("required_action", diagnostic["required_action"])
        error.fields["audit_failure"] = diagnostic
    else:
        error.fields["attempt_id"] = attempt["id"]


def _write_import(operation: Any, context: dict[str, Any], providers: tuple[str, ...]) -> dict[str, Any]:
    """Audit attributable refusals after the provider transaction has rolled back."""
    try:
        return write_tx(operation, session_import_providers=providers)
    except KaizenDenied as error:
        _audit_failure(context, error)
        error.fields.setdefault("required_action", word('runtime.manage.session.import_source_refusal'))
        raise
    except Exception as cause:
        error = KaizenDenied("DENIED_IMPORT_INTERNAL_ERROR", {
            "error_type": type(cause).__name__,
            "required_action": word('runtime.manage.session.import_internal_failure'),
        }, exit_code=1)
        _audit_failure(context, error)
        raise error from cause


def _prior_prefix(conn: Any, provider: str, native_session_id: str) -> tuple[int, str]:
    """The prefix already verified for this session, or nothing when it is new.

    Looked up after parsing rather than passed in, so register and reconcile verify identically:
    re-registering an already-imported transcript proves its prefix exactly as a reconcile does.
    """
    source = resolve_source(conn, provider, native_session_id)
    if source is None:
        return 0, ""
    return int(source.row["verified_prefix_bytes"] or 0), str(source.row["verified_prefix_sha256"] or "")


def _import_one(conn: Any, provider: str, transcript_path: str,
                expected_identity: str | None = None, context: dict[str, Any] | None = None,
                *, auto_group: bool = True) -> dict[str, Any]:
    context = context if context is not None else {}
    context.clear()
    context.update(provider=provider, path=transcript_path, native_session_id=expected_identity or "",
                   started=expected_identity is not None, auto_group=auto_group)
    transcript_path = str(resolve_source_path(provider, transcript_path))
    context["path"] = transcript_path
    context["started"] = True
    return _import_source(conn, provider, transcript_path, expected_identity, context)


def _import_source(conn: Any, provider: str, transcript_path: str,
                   expected_identity: str | None, context: dict[str, Any]) -> dict[str, Any]:
    """Parse and write one transcript, returning the per-table counts and the attempt row."""
    plane = PLANES[provider]
    data = read_transcript(transcript_path)
    context["data"] = data
    if expected_identity is not None:
        verified_bytes, verified_sha256 = _prior_prefix(conn, provider, expected_identity)
        verify_growth(data, verified_bytes, verified_sha256, expected_identity)
    detected = detect_provider(data)
    if detected is not None and detected != provider:
        _deny("DENIED_IMPORT_PROVIDER_MISMATCH", provider=provider, detected_provider=detected,
              path=transcript_path,
              required_action=word('runtime.manage.session.provider_mismatch', detected=f'{detected}', detected_2=f'{detected}', flag_provider=flag('--provider')))
    session = parse(provider, data, transcript_path)
    if not session.native_session_id:
        _deny("DENIED_IMPORT_SESSION_IDENTITY_MISSING", path=transcript_path, provider=provider,
              required_action=word('runtime.manage.session.identity_missing'))
    if expected_identity is not None and session.native_session_id != expected_identity:
        _deny("DENIED_IMPORT_SESSION_IDENTITY_CHANGED", provider=provider, path=transcript_path,
              expected_identity=expected_identity, observed_identity=session.native_session_id,
              required_action=word('runtime.manage.session.identity_changed'))
    context["native_session_id"] = session.native_session_id
    verified_bytes, verified_sha256 = _prior_prefix(conn, provider, session.native_session_id)
    observed = _observed(provider, session, data, transcript_path, verified_bytes,
                         verified_sha256, _classify(conn, session.native_session_id))
    grown = observed.pop("grown_bytes")
    source = resolve_source(conn, provider, session.native_session_id)
    writer = conn
    if source is not None and source.campaign:
        from .campaign_schema import ensure_campaign_schema

        ensure_campaign_schema(conn, provider)
        writer = campaign_connection(conn, provider)
    session_id, created = plane.upsert_session(writer, session, observed, now())
    seen = set() if created else plane.imported_lines(writer, session_id)
    digest = source_set_digest(provider, session.native_session_id,
                               PARSER_VERSIONS[provider], data)
    attempt = _record_attempt(
        conn, provider=provider, native_session_id=session.native_session_id, digest=digest,
        counts={}, result_class="imported", source_path=transcript_path)
    counts = plane.write_records(writer, session_id, attempt["id"], session, seen)
    plane.write_session_children(writer, session_id, session, counts)
    imported = sum(value for key, value in counts.items() if key != "skipped")
    _finalize_attempt(conn, attempt, counts, bool(created or grown or imported))
    result = {
        "session_id": session_id, "native_session_id": session.native_session_id,
        "provider": provider, "created": created, "attempt_id": attempt["id"],
        "grown_bytes": grown, "rows": counts,
        "imported_rows": imported, "skipped_records": counts.get("skipped", 0),
        "findings": list(session.findings), "content_hash": attempt["content_hash"],
        "created_at": attempt["created_at"],
    }
    from .group_assignment import auto_attach

    if context.get("auto_group", True):
        auto_attach(conn, result, session)
    return result


def register_session(payload: dict[str, Any]) -> dict[str, Any]:
    """Record one transcript and import everything it holds right now."""
    reject_unknown(payload, ("source_path", "provider", "group_id"))
    provider = _require_provider(payload.get("provider"))
    source_path = payload.get("source_path")
    if not isinstance(source_path, str) or not source_path.strip():
        _deny("DENIED_IMPORT_SOURCE_PATH_REQUIRED",
              required_action=word('runtime.manage.session.source_path_required'))
    source_path = str(resolve_source_path(provider, source_path.strip()))
    context: dict[str, Any] = {}

    def operation(conn: Any, _attempt: int) -> dict[str, Any]:
        imported = _import_one(conn, provider, str(source_path).strip(), context=context,
                               auto_group="group_id" not in payload)
        if "group_id" in payload:
            from .campaign_groups import attach_session

            attach_session(conn, payload["group_id"], imported)
        return {"status": "OK", **imported}

    return _write_import(operation, context, (provider,))


def _registered(conn: Any, provider: str, session_id: str | None) -> list[dict[str, Any]]:
    """Registered sessions on one plane, as the rows reconcile needs to re-read them.

    Drift is not filtered here. Whether a transcript grew is only knowable by reading the file,
    and an unchanged file costs one parse that inserts nothing.
    """
    table = source_sql(conn, SESSION_TABLES[provider])
    clause, values = "", []
    if session_id:
        clause = " WHERE id = ? OR native_session_id = ?"
        values = [session_id, session_id]
    rows = conn.execute(
        f"SELECT id, native_session_id, transcript_path FROM {table}{clause} "
        "ORDER BY last_seen_at DESC, id DESC", tuple(values)).fetchall()
    identities, row_ids = set(), set()
    for row in rows:
        if row[0] in row_ids or row[1] in identities:
            _deny("DENIED_PROVIDER_SOURCE_CONFLICT", provider=provider, native_session_id=row[1],
                  required_action=word('runtime.manage.session.source_conflict'))
        row_ids.add(row[0])
        identities.add(row[1])
    columns = ("id", "native_session_id", "transcript_path")
    return [dict(zip(columns, row)) for row in rows]


def reconcile_sessions(payload: dict[str, Any]) -> dict[str, Any]:
    """Import the appended tail of one registered session, or of every registered session.

    Neither argument present is a denial, so a bare ``reconcile`` never sweeps by implication.
    """
    reject_unknown(payload, ("by_session_id", "all", "provider"))
    session_id = payload.get("by_session_id")
    sweep = bool(payload.get("all", False))
    if bool(session_id) == sweep:
        _deny("DENIED_RECONCILE_TARGET_REQUIRED",
              required_action=word('runtime.manage.session.reconcile_target'))
    provider = payload.get("provider")
    providers = [_require_provider(provider)] if provider else list(PROVIDERS)
    context: dict[str, Any] = {}

    def operation(conn: Any, _attempt: int) -> dict[str, Any]:
        results, refusals = [], []
        for plane in providers:
            for row in _registered(conn, plane, session_id if session_id else None):
                conn.execute("SAVEPOINT provider_session_import")
                try:
                    imported_session = _import_one(conn, plane, str(row["transcript_path"]),
                                                   str(row["native_session_id"]), context)
                except KaizenDenied as error:
                    conn.execute("ROLLBACK TO SAVEPOINT provider_session_import")
                    conn.execute("RELEASE SAVEPOINT provider_session_import")
                    if not sweep:
                        raise
                    attempt = _failure_attempt(conn, context, error)
                    refusals.append({**error.fields, "session_id": row["id"], "code": error.code,
                                     "native_session_id": row["native_session_id"], "attempt_id": attempt["id"],
                                     "required_action": error.fields.get("required_action",
                                         word('runtime.manage.session.import_source_refusal'))})
                else:
                    conn.execute("RELEASE SAVEPOINT provider_session_import")
                    results.append(imported_session)
        if session_id and not results and not refusals:
            _deny("DENIED_PROVIDER_SESSION_UNKNOWN", by_session_id=session_id,
                  required_action=word('runtime.manage.session.provider_session_missing'))
        imported = sum(item["imported_rows"] for item in results)
        summary = {
            "status": "OK", "reconciled": len(results),
            "imported_rows": imported, "grown_bytes": sum(i["grown_bytes"] for i in results),
            "refused": refusals, "sessions": results if not sweep else [
                {key: item[key] for key in ("session_id", "native_session_id", "provider",
                                            "grown_bytes", "imported_rows")}
                for item in results if item["imported_rows"]],
        }
        return summary

    return _write_import(operation, context, tuple(providers))


def import_status(limit: int = 50) -> dict[str, Any]:
    """Bounded status over import attempts, newest first."""
    columns = ("id", "state", "provider", "native_session_id", "result_class",
               "source_set_digest", "candidate_count", "imported_count", "ignored_count",
               "error_count", "created_at", "applied_at")

    def reader(conn: Any) -> dict[str, Any]:
        rows = conn.execute(
            f"SELECT {', '.join(columns)} FROM import_attempt "
            "ORDER BY created_at DESC, id DESC LIMIT ?", (limit,)).fetchall()
        return {"status": "OK", "records": [dict(zip(columns, row)) for row in rows],
                "count": len(rows)}

    return read_retry(reader)


__all__ = ["import_status", "reconcile_sessions", "register_session"]
