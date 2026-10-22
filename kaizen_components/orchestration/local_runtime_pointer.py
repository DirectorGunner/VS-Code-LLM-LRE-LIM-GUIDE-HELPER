"""Engine-side authority for the DEVROOT-local installed-runtime active pointer.

The extension writes ``$DEVROOT/{Ollama,llama.cpp}/active.json`` atomically (localRuntimeProfiles.ts)
but until now only environment variables reached the engine, so a CLI-spawned engine and an
extension-spawned engine could bind different endpoints. This module gives the engine the same
validated read of that pointer, so ``_local_platform_binding`` resolves explicit env override ->
validated DEVROOT pointer -> platform default, and activation authority stays a DEVROOT-local file,
never Turso state (EXT-302).

Validation mirrors the extension writer's rules: a bounded physical non-symlink ``active.json``
inside its platform root, JSON-object schema_version 1, matching platform, and an unauthenticated
loopback HTTP ``/v1`` base URL with an explicit port. An invalid pointer is reported through the
optional ``on_issue`` callback and treated as absent (fail closed to the next resolution tier);
it never crashes capability discovery.
"""

from __future__ import annotations

import json
import os
import urllib.parse
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from ..paths import shown_error, shown_path

MAX_ACTIVE_BYTES = 64 * 1024
MAX_OLLAMA_MANIFEST_BYTES = 1024 * 1024
MAX_OLLAMA_MANIFESTS = 256

# Engine platform id -> (DEVROOT subdirectory, pointer "platform"/"runtime" value written by the
# extension). The engine's "openai_compatible" platform is the llama.cpp runtime lane.
PLATFORM_ROOTS: dict[str, tuple[str, str]] = {
    "ollama": ("Ollama", "ollama"),
    "openai_compatible": ("llama.cpp", "llama.cpp"),
}


@dataclass(frozen=True)
class RuntimePointer:
    """One validated active-pointer read: identity plus the endpoint the next process may bind."""

    platform_id: str
    selection_id: str
    base_url: str
    pointer_path: str


def resolve_devroot() -> Path | None:
    """Resolve the pointer root: the test-scoped override, else DEVROOT, else None.

    ``KAIZEN_LOCAL_RUNTIME_DEVROOT`` exists so test runs can hide the machine's real active
    pointers without hiding the whole DEVROOT toolchain (Node, TypeScript) from other suites.
    It must lie inside $DEVROOT or $KAIZEN, so the value alone opens no other folder. No folder
    stands in for an undeclared DEVROOT.
    """
    declared = str(os.environ.get("DEVROOT", "")).strip()
    devroot = Path(declared) if declared else None
    override = str(os.environ.get("KAIZEN_LOCAL_RUNTIME_DEVROOT", "")).strip()
    if override:
        from ..paths import TOOL_ROOT, path_in_root

        root = Path(override)
        roots = [path for path in (devroot, TOOL_ROOT) if path is not None and path.is_absolute()]
        inside = root.is_absolute() and any(path_in_root(path, root) for path in roots)
        return root if inside and root.is_dir() else None
    if devroot is None:
        return None
    return devroot if devroot.is_absolute() and devroot.is_dir() else None


def _validate_base_url(raw: Any) -> str:
    """Require an unauthenticated loopback HTTP ``/v1`` endpoint with an explicit valid port."""
    if not isinstance(raw, str) or not raw.strip() or raw != raw.strip():
        raise ValueError("base_url must be a trimmed non-empty string")
    parsed = urllib.parse.urlsplit(raw)
    if parsed.scheme.lower() != "http" or parsed.hostname != "127.0.0.1" or "@" in parsed.netloc \
            or parsed.query or parsed.fragment:
        raise ValueError("base_url must be unauthenticated loopback HTTP")
    try:
        port = parsed.port
    except ValueError as error:
        raise ValueError("base_url requires a valid port") from error
    if port is None or not 1 <= port <= 65_535:
        raise ValueError("base_url requires an explicit valid port")
    if parsed.path.rstrip("/") != "/v1":
        raise ValueError("base_url must end in /v1")
    return raw


def read_active_pointer(
    platform_id: str,
    *,
    devroot: Path | None = None,
    on_issue: Callable[[str], None] | None = None,
) -> RuntimePointer | None:
    """Read and validate one platform's active pointer; absent or invalid returns ``None``.

    ``devroot`` is injectable for tests; production resolution uses :func:`resolve_devroot`.
    Every validation failure is reported through ``on_issue`` with a path-safe reason (never
    pointer contents) so capability discovery can surface a truthful repair action.
    """
    roots = PLATFORM_ROOTS.get(platform_id)
    if roots is None:
        return None
    root = devroot if devroot is not None else resolve_devroot()
    if root is None:
        return None
    pointer_path = root / roots[0] / "active.json"
    report = on_issue or (lambda _reason: None)
    try:
        if pointer_path.is_symlink():
            raise ValueError("active.json must not be a symlink")
        try:
            stat = pointer_path.stat()
        except FileNotFoundError:
            return None
        if not pointer_path.is_file() or stat.st_size <= 1 or stat.st_size > MAX_ACTIVE_BYTES:
            raise ValueError("active.json must be a bounded physical file")
        resolved = pointer_path.resolve()
        if resolved.parent != (root / roots[0]).resolve():
            raise ValueError("active.json escaped its platform root")
        raw = json.loads(pointer_path.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            raise ValueError("active.json must be a JSON object")
        if raw.get("schema_version") != 1 or raw.get("platform") != roots[1]:
            raise ValueError("active.json schema/platform mismatch")
        selection_id = raw.get("selection_id")
        if not isinstance(selection_id, str) or not selection_id or len(selection_id) > 256:
            raise ValueError("active selection_id is invalid")
        base_url = _validate_base_url(raw.get("base_url"))
    except (OSError, ValueError, json.JSONDecodeError) as error:
        report(f"runtime pointer invalid ({platform_id}): {shown_error(error)}")
        return None
    return RuntimePointer(
        platform_id=platform_id,
        selection_id=selection_id,
        base_url=base_url,
        pointer_path=shown_path(pointer_path),
    )


def read_managed_ollama_models(
    *,
    devroot: Path | None = None,
    on_issue: Callable[[str], None] | None = None,
) -> list[str]:
    """Return exact model IDs encoded by bounded physical manifests under DEVROOT/Ollama only."""

    root = devroot if devroot is not None else resolve_devroot()
    if root is None:
        return []
    report = on_issue or (lambda _reason: None)
    manifest_root = root / "Ollama" / "models" / "manifests"
    try:
        if not manifest_root.is_dir() or manifest_root.is_symlink():
            return []
        physical_root = manifest_root.resolve(strict=True)
        files = sorted(path for path in manifest_root.rglob("*") if path.is_file())
        if len(files) > MAX_OLLAMA_MANIFESTS:
            raise ValueError("managed Ollama manifest count exceeds limit")
        models: list[str] = []
        seen: set[str] = set()
        for path in files:
            if path.is_symlink():
                raise ValueError("managed Ollama manifest must not be a symlink")
            physical = path.resolve(strict=True)
            relative = physical.relative_to(physical_root)
            if path.stat().st_size > MAX_OLLAMA_MANIFEST_BYTES:
                raise ValueError("managed Ollama manifest exceeds byte limit")
            # Parse once so a stray filename is never advertised as an installed model.
            value = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(value, dict):
                raise ValueError("managed Ollama manifest must be a JSON object")
            parts = relative.parts
            if len(parts) < 3 or any(
                not part or part in (".", "..") or "\x00" in part for part in parts
            ):
                raise ValueError("managed Ollama manifest path is invalid")
            model_id = f"{'/'.join(parts[:-1])}:{parts[-1]}"
            if len(model_id.encode("utf-8")) > 256 or model_id in seen:
                raise ValueError("managed Ollama model id is invalid or duplicated")
            seen.add(model_id)
            models.append(model_id)
        return models
    except (OSError, ValueError, json.JSONDecodeError) as error:
        report(f"managed Ollama manifests invalid: {shown_error(error)}")
        return []


__all__ = [
    "MAX_ACTIVE_BYTES", "MAX_OLLAMA_MANIFEST_BYTES", "MAX_OLLAMA_MANIFESTS",
    "PLATFORM_ROOTS", "RuntimePointer", "read_active_pointer",
    "read_managed_ollama_models", "resolve_devroot",
]
