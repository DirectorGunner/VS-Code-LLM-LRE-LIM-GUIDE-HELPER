"""Typed preview/apply command for separating registered campaign evidence."""

from __future__ import annotations

from kaizen_components.message_display import capture, text

from ..db import new_id, now, read_retry, write_tx
from ..hashing import utc_text_hash
from ..planning_support import reject_unknown
from .campaign_move import columns, deny, fingerprint, relocate_sources, selections, validate_members
from .campaign_schema import ensure_campaign_schema, ensure_receipt_schema
from .storage import PROVIDER_TABLES, TABLE_MAP
from .writer_support import insert_row


def _preview(conn):
    from .schema_admission import admit_import
    from .group_schema import validate_groups

    validate_groups(conn)
    evidence = {}
    for provider in PROVIDER_TABLES:
        admit_import(conn, provider)
        validate_members(conn, provider)
        selected, params = selections(provider)
        evidence[provider] = {table: fingerprint(conn, table, where, params)
                              for table, where in selected.items()}
    membership = fingerprint(conn, "provider_session_member")
    groups = fingerprint(conn, "provider_session_group")
    shape = {name: list(columns(conn, name)) for names in PROVIDER_TABLES.values()
             for source in names for name in (source, TABLE_MAP[source])}
    stamp = list(conn.execute("SELECT schema_version,migration_id FROM schema_version "
                              "WHERE id='current'").fetchone())
    digest = utc_text_hash({"evidence": evidence, "membership": membership, "groups": groups,
                            "shape": shape, "schema": stamp})
    return {"status": "OK", "applied": False, "preview_digest": digest,
            "groups": groups["rows"], "members": membership["rows"], "tables": evidence,
            "rows_to_move": sum(row["rows"] for tables in evidence.values() for row in tables.values())}


def separate_campaign_storage(payload):
    """Bind relocation to a current read snapshot; apply through the normal transactional writer."""
    reject_unknown(payload, ("apply", "preview_digest"))
    apply = payload.get("apply", False)
    if type(apply) is not bool:
        deny(text('runtime.manage.session_intake.move.apply_boolean', apply=capture(text('field.apply'))))
    if apply and not isinstance(payload.get("preview_digest"), str):
        deny(text('runtime.manage.session_intake.move.preview_required', apply=capture(text('field.apply')), preview_digest=capture(text('field.preview_digest'))))

    def preview(conn):
        conn.execute("SAVEPOINT campaign_storage_preview")
        try:
            return _preview(conn)
        finally:
            conn.execute("ROLLBACK TO campaign_storage_preview")
            conn.execute("RELEASE campaign_storage_preview")

    def operation(conn, _attempt):
        result = _preview(conn)
        if payload["preview_digest"] != result["preview_digest"]:
            deny(text('runtime.manage.session_intake.move.preview_changed'), preview_digest=result["preview_digest"])
        migration_id, stamp = new_id("rsm"), now()
        ensure_receipt_schema(conn)
        for provider in PROVIDER_TABLES:
            ensure_campaign_schema(conn, provider)
            proof = relocate_sources(conn, provider)
            for table, measured in proof.items():
                if measured != result["tables"][provider][table]:
                    deny(text('runtime.manage.session_intake.move.set_changed'), table=table)
                insert_row(conn, "reprose_storage_move", "rsmv", {
                    "migration_id": migration_id, "provider": provider, "source_table": table,
                    "target_table": TABLE_MAP[table], "moved_rows": measured["rows"],
                    "rows_sha256": measured["sha256"], "preview_digest": result["preview_digest"],
                    "created_at": stamp})
        return {**result, "applied": True, "migration_id": migration_id}

    return write_tx(operation, session_import_providers=tuple(PROVIDER_TABLES)) if apply else read_retry(preview)
