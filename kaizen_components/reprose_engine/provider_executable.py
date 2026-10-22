"""Select an installed Claude CLI without depending on a long-lived shell's PATH."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from functools import lru_cache
import os
from pathlib import Path
import re
import shutil
import subprocess

from kaizen_components.message_display import capture, exception as display_exception, text

CLAUDE_EXECUTABLE_ENV = "REPROSE_CLAUDE_EXECUTABLE"
_IS_WINDOWS = os.name == "nt"
_VERSION = re.compile(r"(\d+)\.(\d+)\.(\d+)\s+\(Claude Code\)")
_PROBE_SECONDS = 5.0
_MAX_VERSION_BYTES = 4096


class ProviderExecutableError(ValueError):
    """No selected executable passed a local version check."""


@dataclass(frozen=True)
class ProviderExecutable:
    path: str
    version: str
    source: str
    warnings: tuple[str, ...] = ()

    def as_dict(self) -> dict:
        return asdict(self)


def _registry_paths() -> list[tuple[str, str]]:
    """Read current registry values; never merge them into the process environment."""
    import winreg

    found = []
    for hive, key, source in (
        (winreg.HKEY_CURRENT_USER, "Environment", "user-path"),
        (winreg.HKEY_LOCAL_MACHINE,
         r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment", "machine-path"),
    ):
        try:
            with winreg.OpenKey(hive, key) as handle:
                raw, kind = winreg.QueryValueEx(handle, "Path")
                if kind in (winreg.REG_SZ, winreg.REG_EXPAND_SZ) and isinstance(raw, str):
                    found.append((raw, source))
        except OSError:
            continue
    return found


def _path_candidate(raw: str) -> str | None:
    # Never add the current directory implicitly or accept relative PATH entries.
    separator = ";" if _IS_WINDOWS else os.pathsep
    directories = [os.path.expandvars(part.strip().strip('"')) for part in raw.split(separator)]
    directories = [part for part in directories if part and Path(part).is_absolute()]
    if _IS_WINDOWS:
        for directory in directories:
            for name in ("claude.exe", "claude.cmd", "claude.bat"):
                candidate = Path(directory) / name
                if candidate.is_file():
                    return str(candidate)
        return None
    return shutil.which("claude", path=os.pathsep.join(directories)) if directories else None


def _candidates() -> list[tuple[str, str]]:
    selected = []
    if _IS_WINDOWS:
        home = os.environ.get("USERPROFILE") or os.environ.get("HOME")
        if home and Path(home).is_absolute():
            selected.append((str(Path(home) / ".local" / "bin" / "claude.exe"), "native-install"))
        for raw, source in _registry_paths():
            candidate = _path_candidate(raw)
            if candidate:
                selected.append((candidate, source))
    inherited = _path_candidate(os.environ.get("PATH", ""))
    if inherited:
        selected.append((inherited, "inherited-path"))
    return selected


def _version_output(path: str) -> tuple[int, bytes, bytes]:
    """Probe only --version, with no prompt, network request, or persistent PATH edit."""
    if _IS_WINDOWS:
        from .runners.provider_process import run_provider

        with open(os.devnull, "rb") as empty:
            return run_provider([path, "--version"], cwd=str(Path(path).parent),
                                env=dict(os.environ), stdin=empty, timeout=_PROBE_SECONDS)
    completed = subprocess.run([path, "--version"], stdin=subprocess.DEVNULL,
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                               cwd=str(Path(path).parent), timeout=_PROBE_SECONDS, check=False)
    return completed.returncode, completed.stdout, completed.stderr


@lru_cache(maxsize=32)
def _version_for_identity(path: str, identity: tuple[int, ...]) -> tuple[int, int, int]:
    del identity  # Part of the cache key: replacing or updating a binary forces a new check.
    code, stdout, stderr = _version_output(path)
    if code != 0 or len(stdout) + len(stderr) > _MAX_VERSION_BYTES:
        raise display_exception(ProviderExecutableError, 'provider.executable.version_bound')
    match = _VERSION.fullmatch(stdout.decode("utf-8", errors="replace").strip())
    if match is None:
        raise display_exception(ProviderExecutableError, 'provider.executable.version_brand')
    major, minor, patch = match.groups()
    return int(major), int(minor), int(patch)


def resolve_claude() -> ProviderExecutable:
    """Prefer an explicit pin; otherwise use the newest verified standard installation."""
    pin = os.environ.get(CLAUDE_EXECUTABLE_ENV)
    if pin is not None and (not pin or not Path(pin).is_absolute()):
        raise display_exception(ProviderExecutableError, 'provider.executable.absolute_pin',
                                variable=capture(CLAUDE_EXECUTABLE_ENV))
    candidates = [(pin, "launch-pin")] if pin else _candidates()
    found, warnings, seen = [], [], set()
    warning_messages = []
    for raw, source in candidates:
        path = Path(raw)
        # A missing native installation is ordinary; an explicit missing pin is a refusal.
        if not path.is_file():
            if pin:
                message = text('provider.executable.missing_executable', path=capture(path))
                warnings.append(message.canonical)
                warning_messages.append(message)
            continue
        path = path.resolve()
        key = os.path.normcase(str(path))
        if key in seen:
            continue
        seen.add(key)
        try:
            info = path.stat()
            identity = (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns)
            version = _version_for_identity(str(path), identity)
        except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as error:
            message = text('provider.executable.probe_warning', path=capture(path),
                           error_class=capture(type(error).__name__), error=capture(error))
            warnings.append(message.canonical)
            warning_messages.append(message)
            continue
        found.append((version, str(path), source))
    if not found:
        if warning_messages:
            detail = warning_messages[0]
            for message in warning_messages[1:]:
                detail = text('provider.executable.warning_join', left=capture(detail), right=capture(message))
        else:
            detail = text('provider.executable.no_installation')
        raise display_exception(
            ProviderExecutableError, 'provider.executable.unavailable',
            detail=capture(detail), variable=capture(CLAUDE_EXECUTABLE_ENV),
        )
    # Stable sorting preserves native-install preference when versions are equal.
    version, path, source = max(found, key=lambda item: item[0])
    return ProviderExecutable(path, ".".join(map(str, version)), source, tuple(warnings))
