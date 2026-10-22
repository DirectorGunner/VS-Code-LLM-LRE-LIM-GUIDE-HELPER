"""Exact authored UTF-8 hashes and versioned, deterministic revision envelopes."""

from __future__ import annotations

from kaizen_components import message_display as display

import hashlib
import json

TEXT = {
    "authored_type": "authored content must be a Unicode string",
    "json_type": "revision metadata requires JSON objects, lists, strings, integers, booleans or null",
    "key_type": "revision metadata keys must be strings",
    "object_type": "revision metadata and placement must be objects",
    "checksum": "revision metadata cannot contain its own revision checksum",
}


_OWNED_TEXT = TEXT
_DEFAULT_TEXT = TEXT.copy()


def _integrity_error(error_type, name):
    value = TEXT[name]
    if TEXT is not _OWNED_TEXT or value is not _DEFAULT_TEXT.get(name):
        return error_type(value)
    if name == 'authored_type':
        return display.exception(error_type, 'core.manage.integrity_messages.hash.authored_type')
    if name == 'json_type':
        return display.exception(error_type, 'core.manage.integrity_messages.hash.json_type')
    if name == 'object_type':
        return display.exception(error_type, 'core.manage.integrity_messages.hash.object_type')
    if name == 'checksum':
        return display.exception(error_type, 'core.manage.integrity_messages.hash.checksum')
    return error_type(value)


def authored_bytes(body: str) -> bytes:
    """Encode the supplied string without changing whitespace, Unicode or line endings."""
    if not isinstance(body, str):
        raise _integrity_error(TypeError, 'authored_type')
    return body.encode("utf-8", errors="strict")


def body_sha256(body: str) -> str:
    return hashlib.sha256(authored_bytes(body)).hexdigest()


def _json_value(value: object) -> None:
    """Limit numeric metadata to integers, avoiding platform-specific float formatting."""
    if value is None or type(value) in (bool, int, str):
        return
    if type(value) is list:
        for item in value:
            _json_value(item)
        return
    if type(value) is dict:
        for key, item in value.items():
            if type(key) is not str:
                raise TypeError(TEXT["key_type"])
            _json_value(item)
        return
    raise _integrity_error(TypeError, 'json_type')


def canonical_bytes(value: object) -> bytes:
    """Sort object keys only; preserve list order and every authored string code point."""
    _json_value(value)
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
                      allow_nan=False).encode("utf-8", errors="strict")


def envelope_sha256(envelope: dict) -> str:
    if type(envelope) is not dict:
        raise _integrity_error(TypeError, 'object_type')
    if "revision_sha256" in envelope:
        raise _integrity_error(ValueError, 'checksum')
    return hashlib.sha256(canonical_bytes(envelope)).hexdigest()


def revision_envelope(*, entity_id: str, kind: str, body: str, term: str,
                      metadata: dict, placement: dict, predecessor: dict | None) -> dict:
    """Bind content and meaning-bearing fields, independently of approval or search indexes.

    Placement identifies the document, display assignment and order. Predecessor identifies
    the prior immutable revision and its checksum. The body checksum does not include framing.
    Canonical round-trip detaches the result from caller-owned mutable metadata containers.
    """
    if type(metadata) is not dict or type(placement) is not dict:
        raise _integrity_error(TypeError, 'object_type')
    payload = {
        "schema_version": 1,
        "entity_id": entity_id,
        "kind": kind,
        "term": term,
        "body_sha256": body_sha256(body),
        "metadata": metadata,
        "placement": placement,
        "predecessor": predecessor,
    }
    return json.loads(canonical_bytes(payload))
