"""Machine identity: SHA-256 of the OS install id, never hostname.

Windows reads MachineGuid, Linux /etc/machine-id, macOS the host plus installation-volume UUID. An unreadable source is a
truthful denial, no silent default, no hostname fallback (hostnames are reused across nodes).
Reinstalls preserving those sources retain identity; mismatches require explicit user disposition.
Import-time pure: every OS read happens inside a call.
"""

from __future__ import annotations

from kaizen_components.language_text import word
from kaizen_components import message_display as display
from kaizen_components.denial_display import attach_denial

import hashlib
import sys
from typing import Callable

from ..denials import KaizenDenied
from ..paths import shown_error


def _identity_denial(code, fields, action):
    return attach_denial(KaizenDenied(code, {**fields, "required_action": action.canonical}, exit_code=2),
                         required_action=action)


def _read_windows_machine_guid() -> str:
    import winreg

    key = winreg.OpenKey(
        winreg.HKEY_LOCAL_MACHINE,
        r"SOFTWARE\Microsoft\Cryptography",
        0,
        winreg.KEY_READ | winreg.KEY_WOW64_64KEY,
    )
    try:
        value, _ = winreg.QueryValueEx(key, "MachineGuid")
    finally:
        winreg.CloseKey(key)
    return str(value)


def _read_linux_machine_id() -> str:
    from pathlib import Path

    return Path("/etc/machine-id").read_text(encoding="ascii")


def _read_darwin_installation_id() -> str:
    from .darwin_identity import installation_identity

    return installation_identity()


_SOURCE_BY_PLATFORM: dict[str, tuple[str, Callable[[], str]]] = {
    "win32": ("windows", _read_windows_machine_guid),
    "linux": ("linux", _read_linux_machine_id),
    "darwin": ("darwin", _read_darwin_installation_id),
}


def _platform_entry(platform_key: str | None) -> tuple[str, Callable[[], str]]:
    key = platform_key or sys.platform
    if key.startswith("linux"):
        key = "linux"
    entry = _SOURCE_BY_PLATFORM.get(key)
    if entry is None:
        raise _identity_denial('DENIED_MACHINE_ID_UNSUPPORTED_PLATFORM', {'platform_key': key, 'supported': sorted(_SOURCE_BY_PLATFORM)}, display.text('core.manage.machine_messages.identity.platform'))
    return entry




def machine_id_hash(
    *, platform_key: str | None = None, reader: Callable[[], str] | None = None
) -> str:
    """Hash the platform's installation identity; deny when its source is unreadable."""
    platform_name, default_reader = _platform_entry(platform_key)
    try:
        raw = (reader or default_reader)()
    except KaizenDenied:
        raise
    except Exception as error:
        raise _identity_denial('DENIED_MACHINE_ID_UNAVAILABLE', {'platform': platform_name, 'error': shown_error(error)}, display.text('core.manage.machine_messages.identity.access')) from error
    value = raw.strip()
    if not value:
        raise _identity_denial('DENIED_MACHINE_ID_UNAVAILABLE', {'platform': platform_name, 'error': word('runtime.doctrine.answer.id_source_empty')}, display.text('core.manage.machine_messages.identity.empty'))
    return hashlib.sha256(value.encode("utf-8")).hexdigest()
