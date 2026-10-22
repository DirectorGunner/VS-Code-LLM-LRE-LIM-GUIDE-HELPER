"""Restore exact published files or refresh disclosure through the publication journal."""

from kaizen_components import message_display as display
from kaizen_components.denial_display import attach_denial

import base64
import hashlib
from typing import NoReturn

from ..db import now, read_retry, write_tx
from ..denials import KaizenDenied
from .authored_hashes import envelope_sha256
from .bootstrap_sync import read_latest
from .bootstrap_template import LOCAL_INSTRUCTION_FILES
from .disclosure_render import render_outputs
from .publication_archive import capture_outputs
from .publication_journal import begin_publication, publication, recorded_publication
from .published_generation import read_generation, snapshot_heads
from .source_attributes import published_attributes
from .source_configuration import confined_path
from .source_ownership import assert_model_editable

ACTION = "select current published document revision IDs and observed file hashes; retained originals remain available for sync"


_OWNED_ACTION = ACTION


def _action():
    if ACTION is not _OWNED_ACTION:
        return ACTION
    return display.text('core.manage.generation_messages.maintenance.action')


def _deny(reason, **details) -> NoReturn:
    action = _action()
    raise attach_denial(KaizenDenied('DENIED_RULE_PUBLICATION_MAINTENANCE', {
        "reason": reason.canonical if isinstance(reason, display.Message) else reason,
        **details,
        "required_action": action.canonical if isinstance(action, display.Message) else action,
    }, exit_code=2), reason=reason, required_action=action)


def _stored_bytes(conn, namespace, document):
    for (identity,) in conn.execute("SELECT request_id FROM doctrine_publication WHERE namespace_id=? ORDER BY created_at DESC",
                                    (namespace,)):
        record = recorded_publication(conn, identity)
        if record["state"] != "completed":
            continue
        for output in record["request"]["outputs"]:
            if output["path"] == document["path"] and output["after_sha256"] == document["file_sha256"]:
                data = base64.b64decode(output["content"], validate=True)
                if hashlib.sha256(data).hexdigest() != document["file_sha256"]:
                    _deny(display.text('core.manage.generation_messages.maintenance.verification'))
                return data
    _deny(display.text('core.manage.generation_messages.maintenance.missing_bytes'), document_revision_id=document["id"])


def _repair_files(conn, root, config, generation, choices, noun):
    files, metadata, observed = {}, {}, {}
    if type(choices) is not list or not choices:
        _deny(display.text('core.manage.generation_messages.maintenance.selections'))
    for choice in choices:
        if type(choice) is not dict or set(choice) != {"document_id", "revision_id", "observed_sha256"}:
            _deny(display.text('core.manage.generation_messages.maintenance.fields'))
        document = generation["documents"].get(choice["document_id"])
        if document is None or document["id"] != choice["revision_id"] or document["path"] in files:
            _deny(display.text('core.manage.generation_messages.maintenance.selection_changed'))
        declared = document["metadata"]
        kinds = ("rules", "design-reference") if noun == "rules" else ("definitions",)
        if declared["kind"] not in kinds:
            _deny(display.text('core.manage.generation_messages.maintenance.kind'))
        assert_model_editable(declared, document["path"])
        files[document["path"]] = _stored_bytes(conn, config.namespace_id, document)
        metadata[document["path"]] = declared
        observed[document["path"]] = choice["observed_sha256"]
    return files, metadata, observed


def prepare_maintenance(*, request_id, root, config, noun, repair=None):
    from .publication_engine import _configuration_hash, _machine_identity, _summary

    if not isinstance(request_id, str) or not request_id.strip():
        _deny("request_id must be nonblank")
    fingerprint = envelope_sha256({"noun": noun, "repair": repair, "configuration_sha256": _configuration_hash(config)})

    def operation(conn, _attempt):
        previous = publication(conn, request_id)
        if previous:
            if previous["request"].get("input_sha256") != fingerprint:
                _deny(display.text('core.manage.generation_messages.maintenance.replay'))
            return _summary(previous)
        generation = read_generation(conn, namespace_id=config.namespace_id, scope=config.scope)
        if generation["generation_id"] is None:
            if repair is not None:
                _deny(display.text('core.manage.generation_messages.maintenance.generation'))
            return {"status": "OK", "disclosure": "not_published"}
        for (identity,) in conn.execute("SELECT request_id FROM doctrine_publication WHERE namespace_id=?", (config.namespace_id,)):
            if recorded_publication(conn, identity)["state"] not in ("completed", "aborted"):
                _deny(display.text('core.manage.generation_messages.maintenance.pending'), request_id=identity)
        files, metadata, observed = ({}, {}, {}) if repair is None else _repair_files(
            conn, root, config, generation, repair, noun)
        from .integrity_manifest import manifest_path, render_manifest
        from .publication_manifest import published_manifest

        integrity = published_manifest(conn, config)
        if integrity:
            files[manifest_path(config)] = render_manifest(integrity)
            metadata[manifest_path(config)] = {"edit_ownership": "model"}
        declarations = [{"operation": {"metadata": document["metadata"]}} for document in generation["documents"].values()]
        _machine_identity(config, declarations)
        # A refresh reports document drift and never rewrites a drifted source; a repair replaces only the files it selects.
        drift = []
        for document in generation["documents"].values():
            path = confined_path(root, document["path"])
            actual = hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None
            expected = observed.get(document["path"], document["file_sha256"])
            if actual != expected:
                if repair is not None:
                    _deny(display.text('core.manage.generation_messages.maintenance.fingerprint'), path=document["path"], observed_sha256=actual)
                drift.append(document["path"])
        note: dict[str, object] = {"drift": drift} if drift else {}
        if config.scope == "project":
            documents = [(value["path"], value["metadata"]) for value in generation["documents"].values()]
            generated = {}
            if (synced := read_latest(conn, config.namespace_id)) is None:
                note["disclosure"] = "no_template"
            else:
                generated = render_outputs(synced, documents, generation["items"])
            generated.update(published_attributes(root, config, documents, outputs=list(generated)))
            files.update(generated)
            metadata.update({path: {"edit_ownership": "model"} for path in generated})
        outputs = []
        for path, data in files.items():
            location = confined_path(root, path)
            actual = hashlib.sha256(location.read_bytes()).hexdigest() if location.is_file() else None
            outputs.append({"path": path, "before_sha256": actual, "after_sha256": hashlib.sha256(data).hexdigest()})
        if repair is None and all(output["before_sha256"] == output["after_sha256"] for output in outputs):
            return {"status": "OK", "disclosure": "current", "generation_id": generation["generation_id"]} | note
        request = {"selected_revisions": [], "authorization": [], "expected_heads": {}, "authorized_documents": [],
            "operations": [], "outputs": capture_outputs(root, outputs, files, metadata), "references": generation["references"],
            "scope": config.scope, "noun": noun, "published_snapshot": snapshot_heads(conn, config.namespace_id, config.scope),
            "machine_declarations": declarations if config.scope == "machine" else [],
            "source_generation_id": generation["generation_id"], "input_sha256": fingerprint,
            "configuration_sha256": _configuration_hash(config), "repair": repair}
        return _summary(begin_publication(conn, request_id=request_id, namespace_id=config.namespace_id,
                                          request=request, created_at=now())) | note

    return write_tx(operation)


def maintain_publication(*, request_id, root, config, noun, repair=None):
    from .publication_engine import promote_publication, stage_publication

    prepared = prepare_maintenance(request_id=request_id, root=root, config=config, noun=noun, repair=repair)
    note = {key: prepared[key] for key in ("drift", "disclosure") if key in prepared}
    if "state" not in prepared:
        return prepared
    if prepared["state"] == "aborted":
        _deny(display.text('core.manage.generation_messages.maintenance.aborted'))
    stage_publication(request_id, root=root, config=config)
    return promote_publication(request_id, root=root, config=config) | note


def disclosure_status(*, root, config):
    """Inspect source, template and managed-output drift, excluding local host instructions, without writing."""
    def operation(conn):
        generation = read_generation(conn, namespace_id=config.namespace_id, scope=config.scope)
        pending = []
        for (identity,) in conn.execute("SELECT request_id FROM doctrine_publication WHERE namespace_id=?", (config.namespace_id,)):
            record = recorded_publication(conn, identity)
            if record["state"] not in ("completed", "aborted"):
                pending.append({"request_id": identity, "state": record["state"]})
        result = {"status": "OK", "generation_id": generation["generation_id"], "pending_recovery": pending}
        if generation["generation_id"] is None or config.scope == "machine":
            return result
        documents = [(value["path"], value["metadata"]) for value in generation["documents"].values()]
        generated = {}
        if (synced := read_latest(conn, config.namespace_id)) is None:
            result["disclosure"] = "no_template"
        else:
            generated = render_outputs(synced, documents, generation["items"])
            template = confined_path(root, synced["path"])
            actual = hashlib.sha256(template.read_bytes()).hexdigest() if template.is_file() else None
            if actual != synced["file_sha256"]:
                result["template_drift"] = {"path": synced["path"], "synced_sha256": synced["file_sha256"],
                                            "file_sha256": actual}
        generated.update(published_attributes(root, config, documents, outputs=list(generated)))
        from .integrity_manifest import manifest_path, render_manifest
        from .publication_manifest import published_manifest

        integrity = published_manifest(conn, config)
        if integrity:
            generated[manifest_path(config)] = render_manifest(integrity)
        drift = [path for path, raw in generated.items()
                 if path not in LOCAL_INSTRUCTION_FILES
                 and (not confined_path(root, path).is_file() or confined_path(root, path).read_bytes() != raw)]
        for document in generation["documents"].values():
            path = confined_path(root, document["path"])
            if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != document["file_sha256"]:
                drift.append(document["path"])
        return result | {"drift": drift}

    return read_retry(operation)
