"""Validate repository-independent source ownership and disclosure declarations."""

from kaizen_components import message_display as display
from kaizen_components.denial_display import attach_denial

import re
from pathlib import PurePosixPath
from typing import NoReturn

from ..denials import KaizenDenied
from .bootstrap_template import ALL, BASELINE_STEMS

FIELDS = frozenset({"schema_version", "document_id", "kind", "title", "coverage", "load_when",
                    "edit_ownership", "scope", "targets"})
IDENTITY = re.compile(r"[A-Za-z][A-Za-z0-9_.-]{0,127}\Z")
TEXT = {
    "action": "correct the named document metadata fields before discovery or publication",
    "fields": "document metadata contains missing or unknown fields",
    "version": "schema_version must be the integer 2",
    "identity": "document_id must be a portable stable identifier",
    "string": "title, coverage and load_when must be nonblank single-line strings",
    "kind": "Markdown declares rules or definitions; HTML declares design-reference",
    "ownership": "edit_ownership must be human or model",
    "scope": "scope must be project or machine",
    "targets": 'targets must be ["all"] alone or a list of claude and agents, each once',
    "machine": 'machine sources require rules, targets ["all"], and a SHA-256 machine_id',
    "duplicate": "document_id is declared by more than one source",
}


_OWNED_TEXT = TEXT
_DEFAULT_TEXT = TEXT.copy()


def _message(name):
    value = TEXT[name]
    if TEXT is not _OWNED_TEXT or value is not _DEFAULT_TEXT.get(name):
        return value
    if name == 'action':
        return display.text('core.manage.source_messages.metadata.action')
    if name == 'fields':
        return display.text('core.manage.source_messages.metadata.fields')
    if name == 'version':
        return display.text('core.manage.source_messages.metadata.version')
    if name == 'identity':
        return display.text('core.manage.source_messages.metadata.identity')
    if name == 'string':
        return display.text('core.manage.source_messages.metadata.string')
    if name == 'kind':
        return display.text('core.manage.source_messages.metadata.kind')
    if name == 'ownership':
        return display.text('core.manage.source_messages.metadata.ownership')
    if name == 'scope':
        return display.text('core.manage.source_messages.metadata.scope')
    if name == 'targets':
        return display.text('core.manage.source_messages.metadata.targets')
    if name == 'machine':
        return display.text('core.manage.source_messages.metadata.machine')
    if name == 'duplicate':
        return display.text('core.manage.source_messages.metadata.duplicate')
    return value


def invalid_metadata(source: str, reason: str, **details) -> NoReturn:
    owned_reason, action = _message(reason), _message("action")
    raise attach_denial(KaizenDenied('DENIED_RULE_DOCUMENT_METADATA', {
        "source_doc": source, "reason": owned_reason.canonical if isinstance(owned_reason, display.Message) else owned_reason,
        **details, "required_action": action.canonical if isinstance(action, display.Message) else action,
    }, exit_code=2), reason=owned_reason, required_action=action)


def _valid_targets(value) -> bool:
    """A nonempty list of distinct output stems, or ALL alone."""
    return (isinstance(value, list) and bool(value) and all(isinstance(item, str) for item in value)
            and len(set(value)) == len(value)
            and (value == [ALL] or (ALL not in value and set(value) <= set(BASELINE_STEMS))))


def document_targets(metadata: dict) -> tuple[str, ...]:
    """The output files a document's line is listed in."""
    return tuple(metadata["targets"])


def validate_document_metadata(metadata: dict, source: str) -> dict:
    allowed = FIELDS | ({"machine_id"} if metadata.get("scope") == "machine" else set())
    required = allowed - {"load_when"} if metadata.get("scope") == "project" else allowed
    if set(metadata) - allowed or not required <= metadata.keys():
        invalid_metadata(source, "fields", missing=sorted(required - metadata.keys()),
                         unknown=sorted(metadata.keys() - allowed))
    if type(metadata["schema_version"]) is not int or metadata["schema_version"] != 2:
        invalid_metadata(source, "version")
    if not isinstance(metadata["document_id"], str) or not IDENTITY.fullmatch(metadata["document_id"]):
        invalid_metadata(source, "identity")
    for key in ("title", "coverage", "load_when"):
        if key == "load_when" and key not in metadata:
            continue
        value = metadata[key]
        if not isinstance(value, str) or not value.strip() or any(c in value for c in "\r\n\x00"):
            invalid_metadata(source, "string", field=key)
    suffix = PurePosixPath(source).suffix.lower()
    allowed_kinds = {"design-reference"} if suffix == ".html" else {"rules", "definitions"} if suffix == ".md" else set()
    if not isinstance(metadata["kind"], str) or metadata["kind"] not in allowed_kinds:
        invalid_metadata(source, "kind")
    if metadata["edit_ownership"] not in ("human", "model"):
        invalid_metadata(source, "ownership")
    if metadata["scope"] not in ("project", "machine"):
        invalid_metadata(source, "scope")
    if not _valid_targets(metadata["targets"]):
        invalid_metadata(source, "targets")
    if metadata["scope"] == "machine":
        machine = metadata["machine_id"]
        if metadata["kind"] != "rules" or metadata["targets"] != [ALL] or \
                not isinstance(machine, str) or re.fullmatch(r"[0-9a-f]{64}", machine) is None:
            invalid_metadata(source, "machine")
    return dict(metadata)


def unique_documents(documents: list[tuple[str, dict]]) -> None:
    seen = {}
    for source, metadata in documents:
        identifier = metadata["document_id"]
        if identifier in seen:
            invalid_metadata(source, "duplicate", document_id=identifier, other_source=seen[identifier])
        seen[identifier] = source
