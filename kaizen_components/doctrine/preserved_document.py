"""Admit an unchanged human-owned structural source without a model write path."""

from kaizen_components import message_display as display

from .authored_hashes import envelope_sha256
from .source_archives import archive_denial
from .source_configuration import confined_path
from .structural_sources import read_structural_source


def prepare_preserved(root, config, operation, revisions, *, noun):
    from .document_operations import PreparedDocument

    path, declared = operation["path"], operation["metadata"]
    if set(operation) != {"path", "metadata", "members", "preserve"} or operation["preserve"] is not True or \
            declared.get("edit_ownership") != "human" or noun != "rules" or path not in config.adapters:
        archive_denial(display.text('core.manage.source_workflow.preserved.source'))
    raw = confined_path(root, path).read_bytes()
    document = read_structural_source(path, raw, config.adapters[path])
    if document.metadata != declared:
        archive_denial(display.text('core.manage.source_workflow.preserved.metadata'))
    selected = operation["members"]
    if type(selected) is not list or any(type(member) is not dict or set(member) != {"entity_id", "revision_id", "revision_sha256"}
                                         for member in selected) or \
            [member["entity_id"] for member in selected] != [packet.entity_id for packet in document.packets]:
        archive_denial(display.text('core.manage.source_workflow.preserved.selection'))
    for member, packet in zip(selected, document.packets, strict=True):
        record = revisions.get(member["revision_id"])
        if record is None or record["body"].encode() != packet.body.encode() or \
                record["namespace_id"] != config.namespace_id or record["audience"] != config.scope:
            archive_denial(display.text('core.manage.source_workflow.preserved.revision'))
    return PreparedDocument(path, declared, raw, tuple(selected), envelope_sha256(operation))
