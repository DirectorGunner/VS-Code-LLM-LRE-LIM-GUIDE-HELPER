"""Advisory PII scan that AUGMENTS the deterministic regex redaction gate.

The regex ``assert_redacted`` (redaction.py) stays the SOLE thing that can deny a write. This adds an
OPTIONAL model NER (GLiNER2) for extra recall, advisory only, never a gate. Model hits are stored as
entity label + a hashed span (never raw PII), matching the private-by-default rule. Each scan writes a
durable ``pii_scan`` record.
"""

from __future__ import annotations

from kaizen_components.json_text import json_text
from kaizen_components.language_text import flag, word
from typing import Any

from kaizen_components.db import new_id, now, write_tx
from kaizen_components.denials import KaizenDenied
from kaizen_components.hashing import utc_text_hash
from kaizen_components.redaction import assert_redacted, scan_for_secrets
from kaizen_components.schemas import validate_record
from kaizen_components.task_records import _text_arg


def _stable_text(path: Any) -> str:
    """Read one UTF-8 file through the handle-anchored authority, rejecting swaps and oversize files."""
    from kaizen_components.orchestration.workspace_path_authority import MAX_AUTHORITY_BYTES, WorkspacePathAuthority, WorkspacePathError

    try:
        with WorkspacePathAuthority(path.parent) as authority:
            return authority.read(path.name, MAX_AUTHORITY_BYTES).data.decode("utf-8-sig")
    except UnicodeDecodeError as error:
        raise KaizenDenied("DENIED_FILE_NOT_UTF8", {"required_action": word('operation.verify.pii.utf8_required')}, exit_code=2) from error
    except WorkspacePathError as error:
        raise KaizenDenied("DENIED_FILE_NOT_FOUND", {"required_action": word('operation.verify.pii.stable_file')}, exit_code=1) from error


def advisory_pii_scan(
    text: str,
    *,
    backend: Any | None = None,
) -> list[dict[str, Any]]:
    """Optional model-NER hits as ``[{source:'model', label, span_hash}]``; [] when no PII backend.

    Every PII scan routes through here, after the enforced regex gate. Nothing about the
    scanned text is stored; hits carry label + span hash only.
    """
    from kaizen_components.backends import get_pii_backend

    backend = backend if backend is not None else get_pii_backend()
    if backend is None:
        return []
    raw_hits = list(backend.scan(text))
    hits: list[dict[str, Any]] = []
    for hit in raw_hits:
        start, end = hit.get("start"), hit.get("end")
        if not isinstance(start, int) or not isinstance(end, int) or not 0 <= start <= end <= len(text):
            continue
        span = text[start:end]
        hits.append({"source": "model", "label": hit.get("label", "pii"), "span_hash": utc_text_hash({"s": span})})
    return hits


def _regex_hits(text: str) -> list[dict[str, Any]]:
    """Regex baseline hits (label only; the enforced gate lives in redaction.assert_redacted)."""
    return [{"source": "regex", "label": name, "span_hash": None} for name in scan_for_secrets(text)]


def pii_scan(args: Any) -> dict[str, Any]:
    """Advisory PII scan over the prompt, body, or path text. Regex baseline + optional model NER.
    Writes a durable pii_scan record (hashed spans only). ADVISORY ONLY, never gates a write."""
    text = getattr(args, "prompt", None)
    source_ref = "prompt"
    if text is None and getattr(args, "body", None) is not None:
        text, source_ref = args.body, "body"
    if text is None and getattr(args, "path", None):
        from kaizen_components.paths import resolve_user_path

        path = resolve_user_path(args.path, require_file=True)
        text, source_ref = _stable_text(path), "path"
    if text is None:
        raise KaizenDenied(
            "DENIED_PII_TEXT_REQUIRED",
            {"required_action": word('operation.verify.pii.text_required', flag_input_json=flag('--input_json'))},
            exit_code=2,
        )

    regex_hits = _regex_hits(text)
    from kaizen_components.backends import get_pii_backend

    backend = get_pii_backend()
    model_hits = advisory_pii_scan(
        text, backend=backend,
    ) if backend is not None else []
    hits = regex_hits + model_hits
    summary = _text_arg(
        args, "summary", f"Advisory PII scan: {len(regex_hits)} regex, {len(model_hits)} model hit(s)."
    )
    payload = {
        "task_id": getattr(args, "task_id", None),
        "trace_id": getattr(args, "trace_id", None),
        "source_ref": source_ref,
        "regex_hit_count": len(regex_hits),
        "model_hit_count": len(model_hits),
        "hits": hits,
        "model": backend.model if backend else None,
        "provider": backend.name if backend else None,
        "summary": summary,
    }
    assert_redacted({"summary": summary})
    validate_record("pii_scan", {k: v for k, v in payload.items() if v is not None})

    record_id = new_id("pii")
    created = now()
    content_hash = utc_text_hash({"id": record_id, **{k: v for k, v in payload.items() if v is not None}})

    def op(conn: Any, _attempt: int) -> None:
        conn.execute(
            "INSERT INTO pii_scan "
            "(id, created_at, task_id, trace_id, source_ref, regex_hit_count, model_hit_count, hits_json, "
            "model, provider, summary, content_hash) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                record_id, created, payload.get("task_id"), payload.get("trace_id"), source_ref,
                len(regex_hits), len(model_hits), json_text(hits), payload.get("model"),
                payload.get("provider"), summary, content_hash,
            ),
        )

    write_tx(op)
    return {
        "status": "OK",
        "id": record_id,
        "advisory": True,
        "regex_hits": regex_hits,
        "model_hits": model_hits,
        # A regex hit is text the enforced redaction gate refuses to write, so each is a MUST. A
        # model hit is advisory recall the gate never checks, so each is a SHOULD.
        "counts": {"must": len(regex_hits), "should": len(model_hits)},
        "note": word('operation.verify.pii.advisory'),
    }
