"""Read source projections and historical drift evidence for exact item migration."""

from __future__ import annotations

from kaizen_components import message_display as display
from kaizen_components.denial_display import attach_denial

import hashlib
import json
from pathlib import Path
from typing import Any

from ..denials import KaizenDenied
from .definition_itemizer import _parse_definition_doc, _validate_and_hash_definitions
from .bootstrap_template import LOCAL_INSTRUCTION_FILES
from .discovery import discover_documents, read_documents
from .rule_itemizer import _parse_ks, _parse_rule_doc


# Discovery is metadata-driven. Resolve engine-root names lazily so importing the module
# reads no files; each call observes current document declarations.
from ..paths import TOOL_ROOT as _ENGINE_ROOT


def _projection_denial(code, fields, *, exit_code):
    action = fields["required_action"]
    canonical = action.canonical if isinstance(action, display.Message) else action
    return attach_denial(KaizenDenied(code, {**fields, "required_action": canonical}, exit_code=exit_code),
                         required_action=action)


def _engine_documents() -> tuple:
    return discover_documents(_ENGINE_ROOT)


def __getattr__(name: str) -> Any:
    if name == "DOCTRINE_DOCS":
        return _engine_documents()[0]
    if name == "DEFINITION_DOCS":
        return _engine_documents()[1]
    if name == "DEFINITION_DOC":
        return _engine_documents()[1][0]
    if name == "DOCTRINE_SOURCE_DOCS":
        return _engine_documents()[2]
    raise AttributeError(name)


def parse_doctrine_projection(
    repo_root: Path,
) -> tuple[
    list[dict[str, Any]],
    list[dict[str, Any]],
    list[dict[str, Any]],
    dict[str, str],
]:
    """Parse and validate rules plus definitions from one byte snapshot per authority."""
    rows: list[dict[str, Any]] = []
    findings: list[dict[str, Any]] = []
    documents = read_documents(Path(repo_root))
    doc_hashes = {doc.path: hashlib.sha256(doc.raw).hexdigest() for doc in documents}
    definitions: list[dict[str, Any]] = []
    for doc in documents:
        if doc.kind == "rules":
            parsed, found = (_parse_ks(doc.text, doc.path) if doc.family == "KS"
                             else _parse_rule_doc(doc.family, doc.text, doc.path))
            if not parsed:
                raise _projection_denial("DENIED_DOCTRINE_FAMILY_EMPTY", {
                    "source_doc": doc.path, "family": doc.family,
                    "required_action": display.text('core.manage.projection_messages.items.empty'),
                }, exit_code=2)
            rows.extend(parsed)
            findings.extend(found)
        elif doc.kind == "definitions":
            definitions.extend(_parse_definition_doc(doc.text, doc.path, findings))
    for values, keys, code in (
        (rows, ("id",), "DENIED_DOCTRINE_RULE_DUPLICATE"),
        (definitions, ("id", "semantic_key", "term"), "DENIED_DOCTRINE_DEFINITION_DUPLICATE"),
    ):
        for key in keys:
            seen = {}
            for row in values:
                value = row[key].casefold() if key == "term" else row[key]
                if value in seen:
                    raise _projection_denial(code, {
                        "source_doc": row["source_doc"], "also_declared_in": seen[value],
                        "field": key, "value": value,
                        "required_action": display.text('core.manage.projection_messages.items.identity'),
                    }, exit_code=2)
                seen[value] = row["source_doc"]
    _validate_and_hash_definitions(definitions, rows)
    # A disabled definition still referenced by a live rule or definition would leave a
    # dangling projection link; disabling something in active use is refused, not silent.
    disabled_definitions = {row["id"] for row in definitions if row["status"] == "disabled"}
    if disabled_definitions:
        live_references = sorted(
            f"{owner['id']} -> {definition_id}"
            for owner in (*rows, *definitions)
            if owner.get("status") != "disabled"
            for definition_id in owner.get("definition_ids", ())
            if definition_id in disabled_definitions
        )
        if live_references:
            raise _projection_denial(
                "DENIED_DOCTRINE_STATUS_INVALID",
                {
                    "reason": "disabled-definition-in-active-use",
                    "references": live_references,
                    "required_action": (
                        display.text('core.manage.projection_messages.items.disabled')
                    ),
                },
                exit_code=2,
            )
    return rows, definitions, findings, doc_hashes


def parse_doctrine(
    repo_root: Path,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, str]]:
    """Parse every doctrine document; returns (rows, findings, doc sha256 map)."""
    rows, _definitions, findings, doc_hashes = parse_doctrine_projection(repo_root)
    return rows, findings, doc_hashes






def drift_against(sync_id: str, stored: dict[str, str], repo_root: Path) -> dict[str, Any]:
    """Pure drift compare: required and stored doc hashes vs the current files."""
    docs: dict[str, dict[str, Any]] = {}
    drift = False
    required = set(discover_documents(Path(repo_root))[2])
    for relative in sorted((required | set(stored)) - LOCAL_INSTRUCTION_FILES):
        stored_hash = stored.get(relative)
        path = Path(repo_root) / relative
        current = hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None
        changed = stored_hash is None or current != stored_hash
        drift = drift or changed
        docs[relative] = {"stored": stored_hash, "current": current, "changed": changed}
    return {"synced": True, "sync_id": sync_id, "drift": drift, "docs": docs}


def check_drift(conn: Any, *, repo_root: Path) -> dict[str, Any]:
    """Read-only drift report over the latest sync recorded in ``conn``."""
    latest = conn.execute(
        "SELECT id, doc_hashes FROM doctrine_sync ORDER BY created_at DESC, id DESC LIMIT 1"
    ).fetchone()
    if latest is None:
        return {"synced": False, "drift": None, "docs": {}}
    return drift_against(latest[0], json.loads(latest[1]), repo_root)
