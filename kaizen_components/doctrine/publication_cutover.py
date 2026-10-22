"""Journal a mixed source publication with an exact template transition."""

from kaizen_components import message_display as display

import os

from ..db import now, write_tx
from ..paths import stored_path
from .application_authorization import consume_authorization
from .application_selection import prepare_application
from .authored_hashes import envelope_sha256
from .publication_archive import capture_outputs
from .publication_journal import begin_publication, publication, recorded_publication
from .publication_template import prepare_template
from .source_configuration import confined_path


def prepare_cutover(payload, *, request_id, root, config):
    from .publication_engine import _configuration_hash, _deny, _disclosure, _summary

    if type(payload) is not dict or set(payload) != {"application", "template"} or config.scope != "project":
        _deny(display.text('core.manage.generation_messages.cutover.application'))
    if not isinstance(request_id, str) or not request_id.strip():
        _deny(display.text('core.manage.generation_messages.cutover.request'))
    fingerprint = envelope_sha256(payload)

    def operation(conn, _attempt):
        existing = publication(conn, request_id)
        if existing:
            if existing["request"].get("cutover_sha256") != fingerprint:
                _deny(display.text('core.manage.generation_messages.cutover.replay'))
            return _summary(existing)
        for (identity,) in conn.execute("SELECT request_id FROM doctrine_publication WHERE namespace_id=?", (config.namespace_id,)):
            if recorded_publication(conn, identity)["state"] not in ("completed", "aborted"):
                _deny(display.text('core.manage.generation_messages.cutover.pending'), request_id=identity)
        selected_template, synced, raw, output = prepare_template(conn, payload["template"], root=root, config=config)
        prepared = prepare_application(conn, payload["application"], root=root, config=config, noun="migration")
        authorization = consume_authorization(conn, payload["application"]["authorization"], namespace_id=config.namespace_id,
            items=prepared.request["selected_revisions"], documents=prepared.request["authorized_documents"])
        _disclosure(conn, prepared, root, config, synced=synced)
        if output["path"] in prepared.files:
            _deny(display.text('core.manage.generation_messages.cutover.output_overlap'))
        prepared.files[output["path"]] = raw
        prepared.request["outputs"].append(output)
        targets = [os.path.normcase(str(confined_path(root, output["path"]))) for output in prepared.request["outputs"]]
        if len(targets) != len(set(targets)):
            _deny(display.text('core.manage.generation_messages.cutover.output_overlap'))
        metadata = {document.path: document.metadata for document in prepared.documents}
        for path in prepared.files:
            metadata.setdefault(path, {"edit_ownership": "model"})
        request = prepared.request | {"outputs": capture_outputs(root, prepared.request["outputs"], prepared.files, metadata),
            "authorization": authorization, "configuration_sha256": _configuration_hash(config), "cutover_sha256": fingerprint,
            "source_root": stored_path(root)}
        if selected_template is not None:
            request["template_sync"] = selected_template
        return _summary(begin_publication(conn, request_id=request_id, namespace_id=config.namespace_id, request=request, created_at=now()))
    return write_tx(operation)


def apply_cutover(payload, *, request_id, root, config):
    from .publication_engine import _deny, promote_publication, stage_publication

    prepared = prepare_cutover(payload, request_id=request_id, root=root, config=config)
    if prepared["state"] == "aborted":
        _deny(display.text('core.manage.generation_messages.cutover.aborted'))
    stage_publication(request_id, root=root, config=config)
    return promote_publication(request_id, root=root, config=config)
