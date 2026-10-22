"""Sync docs/BOOTSTRAP.md as one immutable generation of template sections.

plan reads the template and reports its sections, targets and outputs with a confirm_plan hash of
that report. apply records the generation on that exact hash, the owner's direct confirmation, or on
an owner or joint Scope answer whose question or answer carries the plan's kaizen-selection block,
then refreshes the outputs. search and return read the generations; the renderer reads the newest.
"""

from __future__ import annotations

from kaizen_components.json_text import json_text
from kaizen_components import message_display as display
from kaizen_components.denial_display import attach_denial

import hashlib
import json
from typing import NoReturn

from ..db import new_id, now, read_retry, write_tx
from ..denials import KaizenDenied
from .application_authorization import approved_selection
from .authored_hashes import canonical_bytes, envelope_sha256
from .bootstrap_template import TEMPLATE_PATH, outputs, read_template
from .source_configuration import confined_path

ACTION = ("run `manage bootstrap sync` to plan, then apply with confirm_plan equal to the reported hash or with "
          "authorization naming one approved owner Scope answer that carries the reported selection block")
_ROW = ("sync_id", "namespace_id", "path", "file_sha256", "created_at", "authorization_kind", "authorization_ref",
        "request_sha256")


_OWNED_ACTION = ACTION


def _action():
    """Keep explicitly replaced module wording opaque."""
    if ACTION is not _OWNED_ACTION:
        return ACTION
    return display.text('core.manage.bootstrap_messages.sync.action', family=display.capture(display.text('family.manage')), area=display.capture(display.text('area.bootstrap')), verb=display.capture(display.text('verb.sync')), confirm=display.capture(display.text('field.confirm_plan')), authorization=display.capture(display.text('field.authorization')))


def _deny(reason, **details) -> NoReturn:
    action = _action()
    raise attach_denial(KaizenDenied("DENIED_BOOTSTRAP_SYNC", {
        'reason': reason.canonical if isinstance(reason, display.Message) else reason,
        **details, 'required_action': action.canonical if isinstance(action, display.Message) else action,
    }, exit_code=2), reason=reason, required_action=action)


def selection_block(*, namespace_id: str, path: str, sha256: str) -> str:
    """The block an owner Scope question or answer carries to authorize syncing this exact file."""
    content = {"namespace_id": namespace_id, "template": {"path": path, "sha256": sha256}}
    return "```kaizen-selection\n" + canonical_bytes(content).decode("utf-8") + "\n```"


def _read(root, namespace_id: str, path: str):
    location = confined_path(root, path)
    if not location.is_file():
        _deny(display.text('core.manage.bootstrap_messages.sync.missing'), path=path)
    raw = location.read_bytes()
    return prepare_generation(raw, namespace_id=namespace_id, path=path)


def prepare_generation(raw: bytes, *, namespace_id: str, path: str = TEMPLATE_PATH):
    """Parse exact candidate bytes without changing the served template generation."""
    try:
        raw.decode("utf-8")
    except UnicodeDecodeError:
        _deny(display.text('core.manage.bootstrap_messages.sync.encoding'), path=path)
    template = read_template(raw, path)
    envelope = {
        "namespace_id": namespace_id,
        "template": {"path": path, "sha256": template.sha256},
        "sections": [{"ordinal": section.ordinal, "heading": section.heading, "targets": list(section.targets),
                      "body_sha256": hashlib.sha256(section.body).hexdigest()} for section in template.sections],
        "outputs": list(outputs(section.targets for section in template.sections)),
    }
    return raw, template, envelope


def plan_sync(*, root, namespace_id: str, path: str = TEMPLATE_PATH) -> dict:
    """Read the template and report what an apply would record, with the hash that confirms it."""
    _, _, envelope = _read(root, namespace_id, path)
    return {"status": "OK", **envelope, "confirm_plan": envelope_sha256(envelope),
            "selection": selection_block(namespace_id=namespace_id, path=path, sha256=envelope["template"]["sha256"])}


def _scope_authorization(conn, authorization, *, namespace_id: str, path: str, sha256: str) -> str:
    if type(authorization) is not list or len(authorization) != 1:
        _deny(display.text('core.manage.bootstrap_messages.sync.answer_count'))
    source = authorization[0]
    if type(source) is not dict or set(source) != {"qa_id", "content_hash"} or \
            any(not isinstance(value, str) for value in source.values()):
        _deny(display.text('core.manage.bootstrap_messages.sync.answer_fields'))

    def deny(**details) -> NoReturn:
        _deny(details.pop("reason", display.text('core.manage.bootstrap_messages.sync.answer_default')), **details)

    record, selected = approved_selection(conn, source, deny=deny, owned_deny=deny)
    expected = {"namespace_id": namespace_id, "template": {"path": path, "sha256": sha256}}
    if selected != expected:
        _deny(display.text('core.manage.bootstrap_messages.sync.selection'), qa_id=source["qa_id"], selection=expected)
    return record["id"]


def apply_sync(*, root, namespace_id: str, path: str = TEMPLATE_PATH, confirm_plan=None, authorization=None,
                 refresh=None) -> dict:
    """Record one generation from the file as it is now, on a direct confirmation or a Scope answer."""
    raw, template, envelope = _read(root, namespace_id, path)
    request_sha256 = envelope_sha256(envelope)
    if (confirm_plan is None) == (authorization is None):
        _deny(display.text('core.manage.bootstrap_messages.sync.exclusive'))
    if confirm_plan is not None and (not isinstance(confirm_plan, str) or confirm_plan.strip().lower() != request_sha256):
        _deny(display.text('core.manage.bootstrap_messages.sync.confirmation'), confirm_plan=request_sha256)
    def operation(conn, _attempt):
        if authorization is None:
            kind, reference = "direct", request_sha256
        else:
            kind = "scope"
            reference = _scope_authorization(conn, authorization, namespace_id=namespace_id, path=path,
                                             sha256=template.sha256)
        return record_generation(conn, raw, template, envelope, kind=kind, reference=reference, created_at=now())

    result = write_tx(operation)
    if refresh is not None:
        result["disclosure"] = refresh()
    return result


def record_generation(conn, raw, template, envelope, *, kind, reference, created_at):
    """Insert a validated generation within the caller's transaction."""
    sync_id = new_id("bs")
    path, namespace_id = envelope["template"]["path"], envelope["namespace_id"]
    conn.execute(
        f"INSERT INTO bootstrap_sync ({', '.join(_ROW)}, content) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (sync_id, namespace_id, path, template.sha256, created_at, kind, reference, envelope_sha256(envelope),
         raw.decode("utf-8")),
    )
    for section in template.sections:
        conn.execute(
            "INSERT INTO bootstrap_section (sync_id, ordinal, heading, targets_json, body, body_sha256) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (sync_id, section.ordinal, section.heading, json_text(list(section.targets)),
             section.body.decode("utf-8"), hashlib.sha256(section.body).hexdigest()),
        )
    return {"status": "OK", "sync_id": sync_id, "path": path, "file_sha256": template.sha256,
            "created_at": created_at, "authorization_kind": kind, "authorization_ref": reference,
            "section_count": len(template.sections), "outputs": envelope["outputs"]}


def _rows(conn, namespace_id: str, identifier: str | None = None) -> list[dict]:
    where = "i.namespace_id = ?" + (" AND i.sync_id = ?" if identifier else "")
    params = (namespace_id,) + ((identifier,) if identifier else ())
    rows = conn.execute(
        f"SELECT {', '.join('i.' + column for column in _ROW)}, "
        "(SELECT COUNT(*) FROM bootstrap_section s WHERE s.sync_id = i.sync_id) "
        f"FROM bootstrap_sync i WHERE {where} ORDER BY i.created_at DESC, i.rowid DESC", params).fetchall()
    return [dict(zip((*_ROW, "section_count"), row, strict=True)) for row in rows]


def read_latest(conn, namespace_id: str, identifier: str | None = None) -> dict | None:
    """The newest generation, or the one named, with its content and sections; None when absent."""
    rows = _rows(conn, namespace_id, identifier)
    if not rows:
        return None
    record = rows[0]
    (content,) = conn.execute("SELECT content FROM bootstrap_sync WHERE sync_id = ?", (record["sync_id"],)).fetchone()
    sections = [
        {"ordinal": ordinal, "heading": heading, "targets": json.loads(targets), "body": body, "body_sha256": digest}
        for ordinal, heading, targets, body, digest in conn.execute(
            "SELECT ordinal, heading, targets_json, body, body_sha256 FROM bootstrap_section "
            "WHERE sync_id = ? ORDER BY ordinal", (record["sync_id"],))
    ]
    return record | {"content": content, "sections": sections}


def search_syncs(*, namespace_id: str, query: str | None = None, limit: int = 50) -> dict:
    def operation(conn):
        records = _rows(conn, namespace_id)
        if query:
            needle = query.lower()
            records = [record for record in records if any(
                needle in str(record[key]).lower() for key in ("sync_id", "path", "file_sha256", "authorization_ref"))]
        records = records[:limit]
        return {"status": "OK", "records": records, "count": len(records)}

    return read_retry(operation)


def return_sync(*, namespace_id: str, identifier: str | None = None) -> dict:
    def operation(conn):
        record = read_latest(conn, namespace_id, identifier)
        if record is None and identifier:
            raise KaizenDenied("DENIED_RECORD_NOT_FOUND", {"id": identifier, "table": "bootstrap_sync"}, exit_code=1)
        if record is None:
            _deny(display.text('core.manage.bootstrap_messages.sync.generation'), namespace_id=namespace_id)
        return {"status": "OK", "record": record}

    return read_retry(operation)
