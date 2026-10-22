"""CLI-owned journaled publication: prepare, stage, promote, verify and recover."""

from kaizen_components.json_text import json_text
from kaizen_components import message_display as display
from kaizen_components.denial_display import attach_denial

import hashlib
import json
from dataclasses import asdict
import os
from typing import NoReturn

from ..db import now, write_tx
from ..denials import KaizenDenied
from ..paths import stored_path
from . import publication_archive
from .application_selection import prepare_application
from .authored_hashes import envelope_sha256
from .bootstrap_sync import read_latest
from .disclosure_render import render_outputs
from .item_store import read_revision
from .publication_archive import capture_outputs, cleanup_staging, staged_file, verify_outputs
from .publication_commit import commit_selection, revalidate_authorization
from .publication_journal import advance_publication, begin_publication, publication, recorded_publication
from .published_generation import snapshot_heads
from .source_attributes import published_attributes
from .source_configuration import confined_path
from .source_ownership import promote_source, remove_source

ACTION = "resume or restore the recorded publication; retain unexpected source edits for individual sync"


_OWNED_ACTION = ACTION


def _action():
    if ACTION is not _OWNED_ACTION:
        return ACTION
    return display.text('core.manage.publication_messages.execution.action')


def _deny(reason, **details) -> NoReturn:
    action = _action()
    raise attach_denial(KaizenDenied('DENIED_RULE_PUBLICATION_EXECUTION', {
        "reason": reason.canonical if isinstance(reason, display.Message) else reason,
        **details,
        "required_action": action.canonical if isinstance(action, display.Message) else action,
    }, exit_code=2), reason=reason, required_action=action)


def _summary(record):
    return {"status": "OK", "request_id": record["request_id"], "state": record["state"],
            "request_sha256": record["request_sha256"], "event_sha256": record["event_sha256"]}


def _configuration_hash(config):
    return envelope_sha256(json.loads(json_text(asdict(config))))


def _machine_identity(config, operations):
    if config.scope != "machine":
        return
    from .machine_identity import machine_id_hash

    current = machine_id_hash()
    if any(wrapper["operation"]["metadata"].get("machine_id") != current for wrapper in operations):
        action = display.text('core.manage.publication_messages.execution.machine')
        raise attach_denial(KaizenDenied("DENIED_MACHINE_RULE_SELECTION", {"machine_rules": "mismatch",
            "required_action": action.canonical}, exit_code=2), required_action=action)


def _advance(conn, record, state, **details):
    return advance_publication(conn, request_id=record["request_id"], expected_event_sha256=record["event_sha256"],
                                state=state, details=details, created_at=now())


def _disclosure(conn, prepared, root, config, *, synced=None):
    """Render instructions from an authorized candidate or the served sync, and add attributes."""
    from .publication_manifest import attach_manifest

    attach_manifest(conn, prepared, root, config)
    if config.scope == "machine":
        return
    documents = {row[0]: (row[1], json.loads(row[2])) for row in conn.execute(
        "SELECT d.id,r.path,r.metadata_json FROM doctrine_document d JOIN doctrine_document_revision r "
        "ON r.id=d.published_revision_id WHERE d.namespace_id=? AND d.audience='project'", (config.namespace_id,))}
    for document in prepared.documents:
        if document.raw is None:
            documents.pop(document.metadata["document_id"], None)
        else:
            documents[document.metadata["document_id"]] = (document.path, document.metadata)
    heads = dict(conn.execute("SELECT id,published_revision_id FROM doctrine_entity "
                              "WHERE namespace_id=? AND audience='project' AND published_revision_id IS NOT NULL", (config.namespace_id,)))
    heads.update({item["entity_id"]: item["revision_id"] for item in prepared.request["selected_revisions"]})
    for deletion in prepared.request.get("deletions", []):
        heads.pop(deletion["entity_id"], None)
    records = {identity: read_revision(conn, revision) for identity, revision in heads.items()}
    generated = {}
    synced = read_latest(conn, config.namespace_id) if synced is None else synced
    if synced is not None:
        generated = render_outputs(synced, list(documents.values()), records)
    generated.update(published_attributes(root, config, documents.values(), outputs=list(generated)))
    for path, data in generated.items():
        location = confined_path(root, path)
        before = hashlib.sha256(location.read_bytes()).hexdigest() if location.is_file() else None
        prepared.files[path] = data
        prepared.request["outputs"].append({"path": path, "before_sha256": before, "after_sha256": hashlib.sha256(data).hexdigest()})


def prepare_publication(payload: dict, *, request_id: str, root, config, noun: str) -> dict:
    if not isinstance(request_id, str) or not request_id.strip():
        _deny("request_id must be a nonblank string")
    fingerprint = envelope_sha256({"payload": payload, "noun": noun, "namespace_id": config.namespace_id,
                                   "scope": config.scope, "configuration_sha256": _configuration_hash(config)})

    def operation(conn, _attempt):
        existing = publication(conn, request_id)
        if existing:
            if existing["request"].get("input_sha256") != fingerprint:
                _deny(display.text('core.manage.publication_messages.execution.request'))
            return _summary(existing)
        for (other_id,) in conn.execute("SELECT request_id FROM doctrine_publication WHERE namespace_id=?", (config.namespace_id,)):
            other = recorded_publication(conn, other_id)
            if other["state"] not in ("completed", "aborted"):
                _deny(display.text('core.manage.publication_messages.execution.pending'), request_id=other_id)
        prepared = prepare_application(conn, payload, root=root, config=config, noun=noun)
        _machine_identity(config, prepared.request["operations"])
        _disclosure(conn, prepared, root, config)
        output_paths = [os.path.normcase(str(confined_path(root, output["path"]))) for output in prepared.request["outputs"]]
        if len(output_paths) != len(set(output_paths)):
            _deny(display.text('core.manage.publication_messages.execution.paths'))
        metadata = {document.path: document.metadata for document in prepared.documents}
        for path in prepared.files:
            metadata.setdefault(path, {"edit_ownership": "model"})
        outputs = capture_outputs(root, prepared.request["outputs"], prepared.files, metadata)
        request = prepared.request | {"outputs": outputs, "input_sha256": fingerprint,
                                       "configuration_sha256": _configuration_hash(config)}
        return _summary(begin_publication(conn, request_id=request_id, namespace_id=config.namespace_id,
                                          request=request, created_at=now()))

    return write_tx(operation)


def stage_publication(request_id: str, *, root, config) -> dict:
    def operation(conn, _attempt):
        record = _current(conn, request_id, config, root)
        if record["state"] != "prepared":
            return _summary(record)
        revalidate_authorization(conn, record["request"], config.namespace_id)
        verify_outputs(root, record["request"]["outputs"], restored=True)
        return _summary(_advance(conn, record, "staged"))

    return write_tx(operation)


def _current(conn, request_id, config, root):
    record = publication(conn, request_id)
    if record is None or record["namespace_id"] != config.namespace_id or record["request"]["scope"] != config.scope:
        _deny(display.text('core.manage.publication_messages.execution.missing'))
    source_root = stored_path(root)
    if record["request"].get("source_root", source_root) != source_root:
        _deny(display.text('core.manage.publication_messages.execution.root'))
    if _configuration_hash(config) != record["request"]["configuration_sha256"]:
        _deny(display.text('core.manage.publication_messages.execution.configuration'))
    _machine_identity(config, record["request"]["operations"] + record["request"].get("machine_declarations", []))
    return record


def promote_publication(request_id: str, *, root, config) -> dict:
    def start(conn, _attempt):
        record = _current(conn, request_id, config, root)
        if record["state"] in ("completed", "promoting"):
            return _summary(record)
        if record["state"] not in ("staged", "recoverable"):
            _deny(display.text('core.manage.publication_messages.execution.staging'))
        revalidate_authorization(conn, record["request"], config.namespace_id)
        return _summary(_advance(conn, record, "promoting"))

    write_tx(start)

    def operation(conn, _attempt):
        record = _current(conn, request_id, config, root)
        request = record["request"]
        if record["state"] == "completed":
            verify_outputs(root, request["outputs"])
            cleanup_staging(publication_archive.DATA_ROOT, request_id, request["outputs"])
            return _summary(record)
        revalidate_authorization(conn, request, config.namespace_id)
        for index, output in enumerate(request["outputs"]):
            path = confined_path(root, output["path"])
            actual = hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None
            if actual == output["after_sha256"]:
                continue
            if actual != output["before_sha256"]:
                _deny(display.text('core.manage.publication_messages.execution.changed'), path=output["path"])
            if output["after_sha256"] is None:
                assert actual is not None
                remove_source(root, config, output["path"], expected_sha256=actual, metadata=output["metadata"])
                continue
            stage = staged_file(publication_archive.DATA_ROOT, request_id, index, output)
            promote_source(root, config, output["path"], staged_relative=stage, staging_root=publication_archive.DATA_ROOT,
                           expected_sha256=actual, output_sha256=output["after_sha256"], proposed_metadata=output["metadata"])
        verify_outputs(root, request["outputs"])
        commit_selection(conn, request, root=root, config=config, created_at=now())
        cleanup_staging(publication_archive.DATA_ROOT, request_id, request["outputs"])
        snapshot = snapshot_heads(conn, config.namespace_id, config.scope)
        return _summary(_advance(conn, record, "completed", **snapshot))

    try:
        return write_tx(operation)
    except Exception:
        def interrupted(conn, _attempt):
            record = _current(conn, request_id, config, root)
            if record["state"] == "promoting":
                _advance(conn, record, "recoverable")
        write_tx(interrupted)
        raise


def restore_publication(request_id: str, *, root, config) -> dict:
    def operation(conn, _attempt):
        record = _current(conn, request_id, config, root)
        if record["state"] == "completed":
            _deny(display.text('core.manage.publication_messages.execution.completed'))
        request = record["request"]
        # Check every file before restoring any; unexpected owner edits are never overwritten.
        for output in request["outputs"]:
            path = confined_path(root, output["path"])
            actual = hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None
            if actual not in (output["before_sha256"], output["after_sha256"]):
                _deny(display.text('core.manage.publication_messages.execution.changed'), path=output["path"])
        for index, output in enumerate(request["outputs"]):
            path = confined_path(root, output["path"])
            actual = hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None
            if actual == output["before_sha256"]:
                continue
            if output["original"] is None:
                assert actual is not None
                remove_source(root, config, output["path"], expected_sha256=actual, metadata=output["metadata"])
            else:
                stage = staged_file(publication_archive.DATA_ROOT, request_id, index, output, restore=True)
                promote_source(root, config, output["path"], staged_relative=stage, staging_root=publication_archive.DATA_ROOT, expected_sha256=actual,
                               output_sha256=output["before_sha256"], proposed_metadata=output["metadata"])
        verify_outputs(root, request["outputs"], restored=True)
        cleanup_staging(publication_archive.DATA_ROOT, request_id, request["outputs"])
        if record["state"] == "promoting":
            record = _advance(conn, record, "recoverable")
        return _summary(record if record["state"] == "aborted" else _advance(conn, record, "aborted"))

    return write_tx(operation)


def apply_publication(payload: dict, *, request_id: str, root, config, noun: str) -> dict:
    prepared = prepare_publication(payload, request_id=request_id, root=root, config=config, noun=noun)
    if prepared["state"] == "aborted":
        _deny(display.text('core.manage.publication_messages.execution.aborted'))
    stage_publication(request_id, root=root, config=config)
    return promote_publication(request_id, root=root, config=config)
