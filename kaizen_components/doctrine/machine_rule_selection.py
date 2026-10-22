"""Select published machine guidance and typed protection without interpreting prose."""

from kaizen_components import message_display as display
from kaizen_components.denial_display import attach_denial

from ..denials import KaizenDenied
from .item_metadata import in_force, validate_item_metadata

ACTION = "resolve the reported machine-source mismatch or drift with the user before using these machine instructions"


_OWNED_ACTION = ACTION


def _selection_denial(code, fields, *, exit_code):
    action = ACTION if ACTION is not _OWNED_ACTION else display.text('core.manage.machine_messages.selection.action')
    return attach_denial(KaizenDenied(code, fields, exit_code=exit_code), required_action=action)


def matching_machine_items(sources, published: dict) -> list[dict]:
    if sources.state in ("missing", "empty"):
        if published:
            raise _selection_denial("DENIED_MACHINE_RULE_SOURCE_MISSING", {"required_action": ACTION}, exit_code=2)
        return []
    if sources.state != "matched":
        raise _selection_denial("DENIED_MACHINE_RULE_SELECTION", {**sources.status(), "required_action": ACTION}, exit_code=2)
    selected, seen = [], set()
    for document in sources.documents:
        for packet in document.packets:
            record = published.get(packet.entity_id)
            if record is None or record["id"] != packet.revision_id or record["audience"] != "machine" or \
                    record["kind"] != "rule" or record["body"] != packet.body or \
                    record["revision_sha256"] != packet.fields["revision_sha256"]:
                raise _selection_denial("DENIED_MACHINE_RULE_PUBLICATION_DRIFT", {"source_doc": document.path,
                                   "required_action": ACTION}, exit_code=2)
            validate_item_metadata("rule", record["metadata"], scope="machine")
            selected.append(record)
            seen.add(packet.entity_id)
    if set(published) != seen:
        raise _selection_denial("DENIED_MACHINE_RULE_PUBLICATION_DRIFT", {"required_action": ACTION}, exit_code=2)
    return selected


def local_machine_context(sources, published: dict, *, local_model: bool) -> dict:
    if not local_model:
        return {"context": ""}
    selected = matching_machine_items(sources, published)
    bodies = [record["body"] for record in selected
              if "all" in record["metadata"]["categories"] and in_force(record["metadata"])]
    navigation = []
    for document in sources.documents:
        metadata = document.metadata
        navigation.append({"path": document.path, "title": metadata["title"],
                           "coverage": metadata["coverage"], "load_when": metadata["load_when"]})
    return {**sources.status(), "context": "\n\n".join(bodies), "navigation": navigation}


def protected_machine_prefixes(sources, published: dict, *, canonicalize) -> list[str]:
    """Prompt audience has no effect on the caller's existing write-protection coverage; a rule in draft protects
    nothing."""
    prefixes = []
    for record in matching_machine_items(sources, published):
        protection = record["metadata"].get("protection")
        if protection and in_force(record["metadata"]):
            for prefix in protection["prefixes"]:
                value = canonicalize(prefix)
                if value:
                    prefixes.append(value)
    return prefixes
