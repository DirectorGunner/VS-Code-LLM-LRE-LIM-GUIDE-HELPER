"""Durable harness registry: the control surfaces able to own a conversation loop.

A harness row records identity, kind, vendor, display name, drive direction, adapter
identity, and the last reconciled install facts. `manage harness reconcile` is the
registry's only writer; it probes reality and never invents an install, adapter, or
capability fact no probe measured. Reads serve the registry with zero processes.
"""

from __future__ import annotations

from kaizen_components.language_text import command, flag, word
import hashlib
from pathlib import Path
import shutil
import subprocess
from typing import Any

from kaizen_components.denials import KaizenDenied

# .db is imported inside each operation: this module is spliced into db_schema.py for its
# DDL, and a module-level .db import would close an import cycle through the database lifecycle modules.

HARNESS_DDL = [
    """
    CREATE TABLE IF NOT EXISTS harness (
        id TEXT PRIMARY KEY,
        kind TEXT NOT NULL CHECK (kind IN ('kaizen','external')),
        vendor TEXT,
        display_name TEXT NOT NULL,
        drive_direction TEXT NOT NULL
            CHECK (drive_direction IN ('kaizen_drives','drives_kaizen','both')),
        adapter TEXT,
        install_state TEXT NOT NULL CHECK (install_state IN ('installed','absent','unknown')),
        install_version TEXT,
        install_path TEXT,
        probed_at TEXT,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        content_hash TEXT NOT NULL
    )
    """,
]
HARNESS_TABLES: tuple[str, ...] = ("harness",)

# The known control surfaces. An identity's executable is what reconcile probes on PATH;
# its adapter is the Kaizen module that can drive it. Kaizen itself is always installed.
_IDENTITIES: tuple[dict[str, Any], ...] = (
    {
        "id": "kaizen", "kind": "kaizen", "vendor": None, "display_name": "Kaizen",
        "adapter": None, "executable": None,
    },
    {
        "id": "claude-code", "kind": "external", "vendor": "Anthropic",
        "display_name": "Claude Code",
        "adapter": "orchestration.adapters.claude_cli", "executable": "claude",
    },
    {
        "id": "codex", "kind": "external", "vendor": "OpenAI", "display_name": "Codex CLI",
        "adapter": "orchestration.adapters.codex_runtime", "executable": "codex",
    },
)
_COLUMNS = ("id", "kind", "vendor", "display_name", "drive_direction", "adapter",
            "install_state", "install_version", "install_path", "probed_at",
            "created_at", "updated_at", "content_hash")


def _row_hash(row: dict[str, Any]) -> str:
    material = "\n".join(f"{key}={row.get(key) or ''}" for key in _COLUMNS[:-3])
    return hashlib.sha256(material.encode("utf-8")).hexdigest()


def _probe_version(path: str) -> str | None:
    try:
        proc = subprocess.run([path, "--version"], capture_output=True, text=True, timeout=8)
    except (OSError, subprocess.TimeoutExpired):
        return None
    text = (proc.stdout or proc.stderr or "").strip().splitlines()
    return text[0][:120] if text else None


def _probe(identity: dict[str, Any]) -> dict[str, Any]:
    from kaizen_components.db import now

    probed_at = now()
    if identity["kind"] == "kaizen":
        return {"install_state": "installed", "install_version": None,
                "install_path": "kaizen.py", "drive_direction": "both",
                "probed_at": probed_at}
    path = shutil.which(identity["executable"]) if identity["executable"] else None
    adapter_present = identity["adapter"] is not None
    return {
        "install_state": "installed" if path else "absent",
        "install_version": _probe_version(path) if path else None,
        "install_path": _stored_install_path(path),
        # An adapter lets Kaizen drive the harness; any harness can drive the Kaizen CLI.
        "drive_direction": "both" if adapter_present else "drives_kaizen",
        "probed_at": probed_at,
    }


def _stored_install_path(found: str | None) -> str | None:
    """The stored form of an executable the probe found when a named folder holds it; one under no named folder,
    such as in the user profile, stays as found, as the stored path migration leaves such a value."""
    from kaizen_components.paths import stored_path

    if found is None:
        return None
    try:
        return stored_path(Path(found))
    except KaizenDenied:
        return found


def _shown(row: dict[str, Any]) -> dict[str, Any]:
    """The row an answer shows: an install path still absolute reads in its shown form, the bare file name when no
    named folder holds it."""
    from kaizen_components.paths import shown_path

    value = row.get("install_path")
    if value and Path(value).is_absolute():
        return {**row, "install_path": shown_path(Path(value))}
    return row


def _serve(row: tuple) -> dict[str, Any]:
    return _shown(dict(zip(_COLUMNS, row)))


def seed_known_harnesses(conn: Any, now: str) -> None:
    """Idempotently insert the known harness identities on an open control-DB connection.

    Identity rows exist from installation so session attribution can validate against them;
    install facts stay unknown until `manage harness reconcile` measures them."""
    for identity in _IDENTITIES:
        installed = identity["kind"] == "kaizen"
        conn.execute(
            "INSERT OR IGNORE INTO harness (id, kind, vendor, display_name, drive_direction, "
            "adapter, install_state, install_version, install_path, probed_at, created_at, "
            "updated_at, content_hash) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (identity["id"], identity["kind"], identity["vendor"], identity["display_name"],
             "both" if identity["adapter"] or installed else "drives_kaizen",
             identity["adapter"], "installed" if installed else "unknown",
             None, "kaizen.py" if installed else None, None, now, now,
             _row_hash({"id": identity["id"], "kind": identity["kind"],
                        "vendor": identity["vendor"],
                        "display_name": identity["display_name"],
                        "drive_direction": "both" if identity["adapter"] or installed
                        else "drives_kaizen",
                        "adapter": identity["adapter"],
                        "install_state": "installed" if installed else "unknown",
                        "install_version": None,
                        "install_path": "kaizen.py" if installed else None,
                        "probed_at": None})),
        )


def reconcile_harnesses() -> dict[str, Any]:
    """Probe every known control surface and upsert its measured facts."""
    from kaizen_components.db import now, write_tx

    results: list[dict[str, Any]] = []

    def writer(conn: Any, _attempt: int) -> None:
        stamp = now()
        for identity in _IDENTITIES:
            probed = _probe(identity)
            row = {
                "id": identity["id"], "kind": identity["kind"],
                "vendor": identity["vendor"], "display_name": identity["display_name"],
                "adapter": identity["adapter"], **probed,
            }
            row["content_hash"] = _row_hash(row)
            existing = conn.execute(
                "SELECT created_at FROM harness WHERE id = ?", (row["id"],)).fetchone()
            created_at = existing[0] if existing else stamp
            conn.execute(
                "INSERT INTO harness (id, kind, vendor, display_name, drive_direction, "
                "adapter, install_state, install_version, install_path, probed_at, "
                "created_at, updated_at, content_hash) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) "
                "ON CONFLICT(id) DO UPDATE SET kind = excluded.kind, "
                "vendor = excluded.vendor, display_name = excluded.display_name, "
                "drive_direction = excluded.drive_direction, adapter = excluded.adapter, "
                "install_state = excluded.install_state, "
                "install_version = excluded.install_version, "
                "install_path = excluded.install_path, probed_at = excluded.probed_at, "
                "updated_at = excluded.updated_at, content_hash = excluded.content_hash",
                (row["id"], row["kind"], row["vendor"], row["display_name"],
                 row["drive_direction"], row["adapter"], row["install_state"],
                 row["install_version"], row["install_path"], row["probed_at"],
                 created_at, stamp, row["content_hash"]),
            )
            results.append(_shown(row))

    write_tx(writer)
    return {"status": "OK", "reconciled": len(results), "harnesses": results}


def list_harnesses(query: str | None, limit: int) -> dict[str, Any]:
    from kaizen_components.db import fetch_all

    where, params = "", []
    if query:
        where = ("WHERE id LIKE ? OR display_name LIKE ? OR vendor LIKE ? "
                 "OR install_state LIKE ?")
        like = f"%{query}%"
        params = [like, like, like, like]
    rows = fetch_all(
        f"SELECT {', '.join(_COLUMNS)} FROM harness {where} "
        "ORDER BY CASE kind WHEN 'kaizen' THEN 0 ELSE 1 END, id LIMIT ?",
        (*params, limit),
    )
    note = None if rows else (
        word('operation.manage.harness.empty', command_manage_harness_reconcile=command('manage', 'harness', 'reconcile')))
    result: dict[str, Any] = {"status": "OK", "harnesses": [_serve(r) for r in rows]}
    if note:
        result["note"] = note
    return result


def read_harness(anchor: str | None) -> dict[str, Any]:
    from kaizen_components.db import fetch_one

    if not anchor:
        raise KaizenDenied(
            "DENIED_ID_REQUIRED",
            {"required_action": word('operation.manage.harness.id_required', flag_id=flag('--id'))},
            exit_code=2,
        )
    row = fetch_one(f"SELECT {', '.join(_COLUMNS)} FROM harness WHERE id = ?", (anchor,))
    if row is None:
        raise KaizenDenied(
            "DENIED_HARNESS_UNKNOWN",
            {"harness": anchor,
             "known": [identity["id"] for identity in _IDENTITIES],
             "required_action": word('operation.manage.harness.unknown', command_manage_harness_reconcile=command('manage', 'harness', 'reconcile'))},
            exit_code=1,
        )
    return {"status": "OK", "harness": _serve(row)}
