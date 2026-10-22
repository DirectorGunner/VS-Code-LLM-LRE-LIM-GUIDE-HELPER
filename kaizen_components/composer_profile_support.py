"""Encrypted workspace state and passphrase transfer bundles for composer Profiles.

The extension reaches this module only through ``kaizen.py profile-store`` and sends one bounded
request on stdin. Passphrases therefore never enter argv, environment variables, logs, or plaintext
temporary files. Workspace state remains authoritative in ``db_settings``; the portable file carries
only authenticated ciphertext and its non-secret Argon2id parameters.
"""

from __future__ import annotations

import argparse
import base64
import binascii
import hashlib
import json
import os
import re
import sys
import unicodedata
import uuid
from pathlib import Path
from typing import Any, Callable

from nacl import pwhash, utils
from nacl.exceptions import CryptoError
from nacl.secret import SecretBox

from kaizen_components.json_text import json_text
from kaizen_components.language_text import word
from . import db
from .denials import KaizenDenied
from .output import emit, emit_error
from .paths import shown_path

STATE_KEY_SETTING = "composer_profile_key_v1"
STATE_CIPHERTEXT_SETTING = "composer_profile_state_v1"
STATE_FORMAT = "agent-kaizen-composer-profile-state"
BUNDLE_FORMAT = "agent-kaizen-composer-profile-bundle"
FORMAT_VERSION = 1
MAX_REQUEST_BYTES = 1024 * 1024
MAX_BUNDLE_BYTES = 1024 * 1024
MAX_PROFILE_COUNT = 50
MAX_PROFILE_NAME_CODEPOINTS = 48
MAX_ID_CODEPOINTS = 512
MIN_PASSPHRASE_CODEPOINTS = 12
MAX_PASSPHRASE_BYTES = 4096
AUTH_MODES = frozenset({"subscription", "api-key"})
CONFLICT_POLICIES = frozenset({"abort", "keep-existing", "replace-existing", "resolve"})
CONFLICT_CHOICES = frozenset({"existing", "imported"})
_INVISIBLE = re.compile(r"[\x00-\x1f\x7f-\x9f\u200b-\u200f\u202a-\u202e\u2060-\u206f]")


def _absolute_path(value: object, code: str) -> Path:
    if not isinstance(value, str) or not value or "\x00" in value:
        raise KaizenDenied(code, {"required_action": word('runtime.core.required_action.select_absolute_filesystem_path')}, exit_code=2)
    path = Path(value)
    if not path.is_absolute():
        raise KaizenDenied(code, {"required_action": word('runtime.core.required_action.select_absolute_filesystem_path')}, exit_code=2)
    return path


def _passphrase(value: object) -> bytes:
    if not isinstance(value, str) or len(value) < MIN_PASSPHRASE_CODEPOINTS:
        raise KaizenDenied(
            "DENIED_PROFILE_BUNDLE_PASSPHRASE",
            {"minimumCharacters": MIN_PASSPHRASE_CODEPOINTS, "required_action": word('runtime.core.required_action.enter_time_transfer_passphrase')},
            exit_code=2,
        )
    encoded = value.encode("utf-8")
    if len(encoded) > MAX_PASSPHRASE_BYTES:
        raise KaizenDenied(
            "DENIED_PROFILE_BUNDLE_PASSPHRASE",
            {"maxBytes": MAX_PASSPHRASE_BYTES, "required_action": word('runtime.core.required_action.use_shorter_time_transfer')},
            exit_code=2,
        )
    return encoded


def _atomic_write(path: Path, data: bytes, *, allow_overwrite: bool) -> None:
    parent = path.parent
    if not parent.is_dir():
        raise KaizenDenied(
            "DENIED_PROFILE_BUNDLE_DESTINATION",
            {"path": shown_path(path), "required_action": word('runtime.core.required_action.select_destination_existing_directory')},
            exit_code=2,
        )
    if path.exists() and not allow_overwrite:
        raise KaizenDenied(
            "DENIED_PROFILE_BUNDLE_EXISTS",
            {"path": shown_path(path), "required_action": word('runtime.core.required_action.confirm_overwrite_host_choose')},
            exit_code=2,
        )
    temporary = parent / f".{path.name}.{uuid.uuid4().hex}.tmp"
    try:
        descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    except OSError as error:
        raise KaizenDenied(
            "DENIED_PROFILE_BUNDLE_WRITE",
            {"path": shown_path(path), "errorType": type(error).__name__, "required_action": word('runtime.core.required_action.select_writable_destination_retry')},
            exit_code=1,
        ) from error
    finally:
        try:
            temporary.unlink(missing_ok=True)
        except OSError:
            pass


def _canonical_bytes(value: object) -> bytes:
    return json_text(value, separators=(",", ":"), sort_keys=True).encode("utf-8")


def _b64encode(value: bytes) -> str:
    return base64.b64encode(value).decode("ascii")


def _b64decode(value: object, label: str, *, expected: int | None = None) -> bytes:
    if not isinstance(value, str):
        raise ValueError(label)
    try:
        decoded = base64.b64decode(value.encode("ascii"), validate=True)
    except (UnicodeEncodeError, binascii.Error) as error:
        raise ValueError(label) from error
    if expected is not None and len(decoded) != expected:
        raise ValueError(label)
    return decoded


def _clean_id(value: object) -> str | None:
    return value if isinstance(value, str) and 0 < len(value) <= MAX_ID_CODEPOINTS and value == value.strip() else None


def _timestamp(value: object) -> int | None:
    """Accept positive epoch milliseconds within the cross-runtime JavaScript Date range."""
    return value if isinstance(value, int) and not isinstance(value, bool) and 0 < value <= 8_640_000_000_000_000 else None


def _clean_ids(value: object) -> list[str]:
    if not isinstance(value, list):
        return []
    result: list[str] = []
    for candidate in value:
        clean = _clean_id(candidate)
        if clean and clean not in result:
            result.append(clean)
        if len(result) >= MAX_PROFILE_COUNT:
            break
    return result


def _decode_workspace_key(value: str | None) -> bytes:
    if value is None:
        raise KaizenDenied(
            "DENIED_PROFILE_STATE_KEY_MISSING",
            {"required_action": word('runtime.core.required_action.restore_workspace_database_trusted')},
            exit_code=1,
        )
    try:
        return _b64decode(value, "workspace key", expected=SecretBox.KEY_SIZE)
    except ValueError as error:
        raise KaizenDenied(
            "DENIED_PROFILE_STATE_KEY_INVALID",
            {"required_action": word('runtime.core.required_action.restore_workspace_database_trusted')},
            exit_code=1,
        ) from error


__all__ = [
    "AUTH_MODES",
    "Any",
    "BUNDLE_FORMAT",
    "CONFLICT_CHOICES",
    "CONFLICT_POLICIES",
    "Callable",
    "CryptoError",
    "FORMAT_VERSION",
    "KaizenDenied",
    "MAX_BUNDLE_BYTES",
    "MAX_ID_CODEPOINTS",
    "MAX_PASSPHRASE_BYTES",
    "MAX_PROFILE_COUNT",
    "MAX_PROFILE_NAME_CODEPOINTS",
    "MAX_REQUEST_BYTES",
    "MIN_PASSPHRASE_CODEPOINTS",
    "Path",
    "STATE_CIPHERTEXT_SETTING",
    "STATE_FORMAT",
    "STATE_KEY_SETTING",
    "SecretBox",
    "_INVISIBLE",
    "__all__",
    "_absolute_path",
    "_atomic_write",
    "_b64decode",
    "_b64encode",
    "_canonical_bytes",
    "_clean_id",
    "_clean_ids",
    "_decode_workspace_key",
    "_passphrase",
    "_timestamp",
    "annotations",
    "argparse",
    "base64",
    "binascii",
    "db",
    "emit",
    "emit_error",
    "hashlib",
    "json",
    "os",
    "pwhash",
    "re",
    "sys",
    "unicodedata",
    "utils",
    "uuid",
]
