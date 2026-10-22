"""Prepare, guard and commit an exactly authorized template within a publication journal."""

import hashlib

from kaizen_components import message_display as display

from . import bootstrap_sync
from .bootstrap_template import TEMPLATE_PATH
from .source_configuration import confined_path


def prepare_template(conn, candidate, *, root, config):
    """Prepare file bytes and render input while keeping the served template unchanged."""
    from .publication_engine import _deny

    required = {"path", "content", "expected_sha256", "authorization"}
    if type(candidate) is not dict or set(candidate) != required or candidate["path"] != TEMPLATE_PATH \
            or not isinstance(candidate["content"], str) or config.scope != "project":
        _deny(display.text("core.manage.generation_messages.cutover.fields"))
    path = confined_path(root, TEMPLATE_PATH)
    before = path.read_bytes() if path.is_file() else None
    actual = hashlib.sha256(before).hexdigest() if before is not None else None
    if actual != candidate["expected_sha256"]:
        _deny(display.text("core.manage.generation_messages.cutover.fingerprint"), path=TEMPLATE_PATH)
    raw, template, envelope = bootstrap_sync.prepare_generation(
        candidate["content"].encode("utf-8"), namespace_id=config.namespace_id)
    bootstrap_sync._scope_authorization(conn, candidate["authorization"], namespace_id=config.namespace_id,
                                        path=TEMPLATE_PATH, sha256=template.sha256)
    current = bootstrap_sync.read_latest(conn, config.namespace_id)
    stored = dict(candidate, expected_sync_id=current["sync_id"] if current else None)
    synced = {"sections": [{"ordinal": section.ordinal, "heading": section.heading,
                           "targets": list(section.targets), "body": section.body.decode("utf-8")}
                          for section in template.sections]}
    output = {"path": TEMPLATE_PATH, "before_sha256": actual, "after_sha256": template.sha256}
    return stored, synced, raw, output


def revalidate_template(conn, selected, namespace_id):
    """Require the exact live sync baseline and a still-current owner Scope answer."""
    from .publication_engine import _deny

    current = bootstrap_sync.read_latest(conn, namespace_id)
    if (current["sync_id"] if current else None) != selected["expected_sync_id"]:
        _deny(display.text("core.manage.generation_messages.cutover.fingerprint"), path=TEMPLATE_PATH)
    digest = hashlib.sha256(selected["content"].encode("utf-8")).hexdigest()
    return bootstrap_sync._scope_authorization(conn, selected["authorization"], namespace_id=namespace_id,
                                               path=TEMPLATE_PATH, sha256=digest)


def commit_template(conn, selected, *, namespace_id, created_at):
    """Advance template identity in the same transaction as published doctrine heads."""
    reference = revalidate_template(conn, selected, namespace_id)
    raw, template, envelope = bootstrap_sync.prepare_generation(
        selected["content"].encode("utf-8"), namespace_id=namespace_id)
    return bootstrap_sync.record_generation(conn, raw, template, envelope,
                                             kind="scope", reference=reference, created_at=created_at)
