"""Retire captured instruction storage only after exact rule-backed replacements exist."""

from kaizen_components import message_display as display

import hashlib
from pathlib import Path

from ..db import now, write_tx
from .authored_hashes import envelope_sha256
from .instruction_preservation import TABLES, _mirrors, _tables
from .item_store import read_revision
from .machine_rule_selection import matching_machine_items, protected_machine_prefixes
from .machine_rule_sources import MACHINE_RULE_NAMESPACE, read_machine_sources
from .published_generation import read_generation
from .source_archives import archive_denial, read_archive, save_archive
from .source_configuration import is_link


def _validate_dispositions(conn, source, conversion, dispositions, installation_root):
    if conversion["kind"] != "instruction_candidates" or conversion["payload"]["source_archive_id"] != source["id"] or \
            conversion["payload"]["source_sha256"] != source["payload_sha256"]:
        archive_denial(display.text('core.manage.machine_messages.retire.conversion'))
    rows = {row["id"]: row for row in source["payload"]["tables"]["private_policy"]["rows"]}
    candidates = {row["source_id"]: row for row in conversion["payload"]["dispositions"]}
    if type(dispositions) is not list or any(type(row) is not dict or set(row) != {"source_id", "action", "revision_ids"}
                                           for row in dispositions):
        archive_denial(display.text('core.manage.machine_messages.retire.dispositions'))
    if len(dispositions) != len(rows) or {row["source_id"] for row in dispositions} != set(rows):
        archive_denial(display.text('core.manage.machine_messages.retire.duplicates'))
    generation = read_generation(conn, namespace_id=MACHINE_RULE_NAMESPACE, scope="machine")
    sources = read_machine_sources(installation_root=installation_root)
    matching_machine_items(sources, generation["items"])
    for selected in dispositions:
        row = rows[selected["source_id"]]
        revisions = selected["revision_ids"]
        if selected["action"] == "archive" and row["status"] != "active" and revisions == []:
            continue
        if selected["action"] != "published" or type(revisions) is not list or not revisions or \
                any(not isinstance(identity, str) for identity in revisions) or len(set(revisions)) != len(revisions):
            archive_denial(display.text('core.manage.machine_messages.retire.approval'))
        candidate = candidates[row["id"]]
        expected = {item["entity_id"] for item in candidate.get("revisions", [])}
        selected_entities = set()
        for revision in revisions:
            saved = read_revision(conn, revision)
            published = generation["items"].get(saved["entity_id"])
            if published is None or published["id"] != revision:
                archive_denial(display.text('core.manage.machine_messages.retire.publication'))
            selected_entities.add(saved["entity_id"])
        if not expected or selected_entities != expected:
            archive_denial(display.text('core.manage.machine_messages.retire.identities'))
    from ..orchestration.policy_snapshots.paths_and_snapshots import canonicalize_path

    before = sorted({prefix for item in source["payload"]["protected_paths"] for prefix in item["effective_prefixes"]})
    after = sorted(set(protected_machine_prefixes(sources, generation["items"], canonicalize=canonicalize_path)))
    if before != after:
        archive_denial(display.text('core.manage.machine_messages.retire.restrictions'))
    return generation["generation_id"]


def _remove_mirrors(mirrors, roots):
    """Remove only byte-verified captured files; an unexpected edit remains recoverable."""
    for name, captured in mirrors.items():
        path = Path(name)
        if not any(path.is_relative_to(root / "policies") for root in roots):
            archive_denial(display.text('core.manage.machine_messages.retire.root'))
        if not path.exists():
            continue
        if any(is_link(parent) for parent in (path, *path.parents)) or \
                not any(path.resolve().is_relative_to(root / "policies") for root in roots) or \
                hashlib.sha256(path.read_bytes()).hexdigest() != captured["sha256"]:
            archive_denial(display.text('core.manage.machine_messages.retire.changed'))
        path.unlink()
    for root in roots:
        directory = root / "policies"
        if directory.is_dir():
            for nested in sorted(directory.rglob("*"), key=lambda value: len(value.parts), reverse=True):
                if nested.is_dir() and not nested.is_symlink() and not any(nested.iterdir()):
                    nested.rmdir()
            if not any(directory.iterdir()):
                directory.rmdir()
    if _mirrors(roots):
        archive_denial(display.text('core.manage.machine_messages.retire.uncaptured'))


def retire_instructions(*, request_id, archive_id, conversion_archive_id, dispositions, installation_root, user_root):
    if not isinstance(request_id, str) or not request_id.strip():
        archive_denial(display.text('core.manage.machine_messages.request'))
    root = Path(installation_root).resolve()
    roots = tuple(dict.fromkeys((root / "user", Path(user_root).resolve())))
    selection = {"source_archive_id": archive_id, "conversion_archive_id": conversion_archive_id, "dispositions": dispositions}

    def retire(conn, _attempt):
        prior = conn.execute("SELECT id FROM doctrine_source_archive WHERE request_id=?", (request_id,)).fetchone()
        if prior:
            record = read_archive(conn, prior[0])
            if record["kind"] != "instruction_retirement" or record["payload"]["selection"] != selection:
                archive_denial(display.text('core.manage.machine_messages.retire.replay'))
            if any(conn.execute(f'PRAGMA table_info("{table}")').fetchall() for table in TABLES):
                archive_denial(display.text('core.manage.machine_messages.retire.reappeared'))
            return record
        source = read_archive(conn, archive_id)
        if source["kind"] != "operating_instructions":
            archive_denial(display.text('core.manage.machine_messages.retire.source'))
        if _tables(conn) != source["payload"]["tables"] or _mirrors(roots) != source["payload"]["mirrors"]:
            archive_denial(display.text('core.manage.machine_messages.retire.sources_changed'))
        generation = _validate_dispositions(conn, source, read_archive(conn, conversion_archive_id), dispositions, root)
        payload = {"selection": selection, "source_sha256": source["payload_sha256"],
                   "machine_generation": generation, "mirrors": source["payload"]["mirrors"],
                   "retained_tables_sha256": envelope_sha256(source["payload"]["tables"])}
        record = save_archive(conn, request_id=request_id, kind="instruction_retirement", payload=payload, created_at=now())
        for table in reversed(TABLES):
            conn.execute(f'DROP TABLE IF EXISTS "{table}"')
        return record

    record = write_tx(retire)
    _remove_mirrors(record["payload"]["mirrors"], roots)

    def finish(conn, _attempt):
        if any(conn.execute(f'PRAGMA table_info("{table}")').fetchall() for table in TABLES) or _mirrors(roots):
            archive_denial(display.text('core.manage.machine_messages.retire.cleanup'))
        return save_archive(conn, request_id=request_id + "/complete", kind="instruction_retirement_complete",
            payload={"retirement_archive_id": record["id"], "retirement_sha256": record["payload_sha256"]}, created_at=now())

    receipt = write_tx(finish)
    return {"status": "OK", "state": "completed", "archive_id": record["id"], "completion_archive_id": receipt["id"]}
