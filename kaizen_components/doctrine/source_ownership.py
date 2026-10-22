"""Enforce current source ownership and expected bytes at the common promotion boundary."""

from kaizen_components import message_display as display
from kaizen_components.denial_display import attach_denial

import hashlib
import os
from pathlib import Path, PurePosixPath
from typing import NoReturn

from ..denials import KaizenDenied
from .bootstrap_template import TEMPLATE_PATH, read_template
from .document_metadata import document_metadata
from .source_configuration import SourceConfiguration, confined_path

TEXT = {
    "human": "this document is human-only; record the proposed owner edit without modifying the file",
    "stale": "reload the changed source and obtain approval for its exact new baseline",
    "stage": "use verified operation-owned staging beneath runtime/doctrine/publication",
    "output": "recover the publication from its recorded original bytes and output hashes",
    "metadata": "supply valid declared edit ownership for the destination",
}


_OWNED_TEXT = TEXT
_DEFAULT_TEXT = TEXT.copy()


def _message(name):
    value = TEXT[name]
    if TEXT is not _OWNED_TEXT or value is not _DEFAULT_TEXT.get(name):
        return value
    if name == 'human':
        return display.text('core.manage.integrity_messages.ownership.human')
    if name == 'stale':
        return display.text('core.manage.integrity_messages.ownership.stale')
    if name == 'stage':
        return display.text('core.manage.integrity_messages.ownership.stage')
    if name == 'output':
        return display.text('core.manage.integrity_messages.ownership.output')
    if name == 'metadata':
        return display.text('core.manage.integrity_messages.ownership.metadata')
    return value


def _deny(reason: str, path: str) -> NoReturn:
    action = _message(reason)
    raise attach_denial(KaizenDenied("DENIED_RULE_SOURCE_" + reason.upper(), {
        "path": path, "required_action": action.canonical if isinstance(action, display.Message) else action,
    }, exit_code=2), required_action=action)


def assert_model_editable(metadata: dict, path: str) -> None:
    if metadata.get("edit_ownership") == "human":
        _deny("human", path)
    if metadata.get("edit_ownership") != "model":
        _deny("metadata", path)


def _source_metadata(raw: bytes, relative: str):
    """Templates own section markers; doctrine documents own item and document markers."""
    if relative == TEMPLATE_PATH:
        read_template(raw, relative)
        return None
    if PurePosixPath(relative).suffix.lower() not in (".md", ".html"):
        return None
    return document_metadata(raw.decode("utf-8"), relative)


def guard_source_change(root: Path, config: SourceConfiguration, relative: str, *,
                        expected_sha256: str | None, proposed_metadata: dict) -> bytes | None:
    """Re-read current ownership; proposed metadata cannot demote a human-only source."""
    path = confined_path(root, relative)
    raw = path.read_bytes() if path.exists() else None
    actual = hashlib.sha256(raw).hexdigest() if raw is not None else None
    if actual != expected_sha256:
        _deny("stale", relative)
    if relative in config.adapters:
        assert_model_editable(config.adapters[relative]["metadata"], relative)
    if raw is not None:
        current = _source_metadata(raw, relative)
        if current and current.get("schema_version") == 2:
            assert_model_editable(current, relative)
    assert_model_editable(proposed_metadata, relative)
    return raw


def promote_source(root: Path, config: SourceConfiguration, relative: str, *, staged_relative: str,
                   expected_sha256: str | None, output_sha256: str, proposed_metadata: dict, staging_root: Path | None = None) -> None:
    """The managed publication/recovery service owns the receipt; its journal holds the original bytes."""
    staging = PurePosixPath(staged_relative)
    if staging.parts[:3] != ("runtime", "doctrine", "publication") or len(staging.parts) < 5:
        _deny("stage", staged_relative)
    staged = confined_path(root if staging_root is None else staging_root, staged_relative)
    candidate = staged.read_bytes()
    if hashlib.sha256(candidate).hexdigest() != output_sha256:
        _deny("stage", staged_relative)
    candidate_metadata = _source_metadata(candidate, relative)
    if candidate_metadata and candidate_metadata.get("schema_version") == 2:
        assert_model_editable(candidate_metadata, relative)
    guard_source_change(root, config, relative, expected_sha256=expected_sha256,
                        proposed_metadata=proposed_metadata)
    target = confined_path(root, relative)
    target.parent.mkdir(parents=True, exist_ok=True)
    # Recheck immediately before replacement, including owner edits during preparation.
    guard_source_change(root, config, relative, expected_sha256=expected_sha256,
                        proposed_metadata=proposed_metadata)
    os.replace(staged, target)
    if hashlib.sha256(target.read_bytes()).hexdigest() != output_sha256:
        _deny("output", relative)


def remove_source(root: Path, config: SourceConfiguration, relative: str, *,
                  expected_sha256: str, metadata: dict) -> None:
    """Remove only a verified model-editable source whose exact bytes the publication journal holds."""
    guard_source_change(root, config, relative, expected_sha256=expected_sha256, proposed_metadata=metadata)
    confined_path(root, relative).unlink()
