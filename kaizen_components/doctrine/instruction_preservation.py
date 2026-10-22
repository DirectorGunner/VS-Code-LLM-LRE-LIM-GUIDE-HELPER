"""Capture operating-instruction rows, revisions and mirrors without changing their behavior."""

from kaizen_components import message_display as display

import base64
import hashlib
from pathlib import Path

from ..db import now, write_tx
from .authored_hashes import envelope_sha256
from .source_archives import archive_denial, read_archive, save_archive
from .source_configuration import is_link

TABLES = ("private_policy", "private_policy_revision", "machines")


def _tables(conn):
    tables = {}
    for name in TABLES:
        if not conn.execute(f'PRAGMA table_info("{name}")').fetchall():
            tables[name] = {"columns": [], "rows": [], "sha256": envelope_sha256({"rows": []})}
            continue
        cursor = conn.execute(f'SELECT * FROM "{name}" ORDER BY rowid')
        columns = [column[0] for column in cursor.description]
        rows = [dict(zip(columns, row, strict=True)) for row in cursor]
        tables[name] = {"columns": columns, "rows": rows, "sha256": envelope_sha256({"rows": rows})}
    return tables


def _mirrors(roots):
    captured = {}
    for root in roots:
        directory = root / "policies"
        if not directory.exists():
            continue
        if is_link(directory) or not directory.is_dir():
            archive_denial(display.text('core.manage.machine_messages.preserve.directory'))
        for path in sorted(directory.rglob("*")):
            if is_link(path):
                archive_denial(display.text('core.manage.machine_messages.preserve.link'))
            if path.is_file():
                raw = path.read_bytes()
                captured[str(path.resolve())] = {"sha256": hashlib.sha256(raw).hexdigest(),
                                               "content": base64.b64encode(raw).decode()}
    return captured


def preserve_instructions(*, request_id, installation_root, user_root):
    from ..orchestration.policy_snapshots.paths_and_snapshots import canonicalize_path

    if not isinstance(request_id, str) or not request_id.strip():
        archive_denial(display.text('core.manage.machine_messages.request'))
    roots = tuple(dict.fromkeys((Path(installation_root) / "user", Path(user_root))))

    def operation(conn, _attempt):
        tables = _tables(conn)
        mirrors = _mirrors(roots)
        protected = []
        for row in tables["private_policy"]["rows"]:
            if row["status"] == "active" and row["trigger"] == "protected-path":
                prefixes = [canonicalize_path(line) for line in row["body"].splitlines()]
                protected.append({"policy_id": row["id"], "original_body": row["body"],
                                  "effective_prefixes": [prefix for prefix in prefixes if prefix]})
        payload = {"tables": tables, "mirrors": mirrors, "protected_paths": protected,
            "matching": "canonical prefix; active protected-path rows from every stored scope",
            "action_coverage": ["file_write", "recognized shell-write targets"],
            "snapshot": "copied into each policy engine session snapshot",
            "built_in_protections": "unchanged and outside optional configured values"}
        result = save_archive(conn, request_id=request_id, kind="operating_instructions", payload=payload, created_at=now())
        if _mirrors(roots) != mirrors or _tables(conn) != tables:
            archive_denial(display.text('core.manage.machine_messages.preserve.changed'))
        if read_archive(conn, result["id"])["payload"] != payload:
            archive_denial(display.text('core.manage.machine_messages.preserve.readback'))
        return {"status": "OK", "archive_id": result["id"], "payload_sha256": result["payload_sha256"],
                "verified": True, "active_sources_changed": False}

    return write_tx(operation)
