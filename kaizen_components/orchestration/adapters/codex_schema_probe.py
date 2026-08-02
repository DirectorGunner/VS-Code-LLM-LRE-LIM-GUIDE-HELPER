"""Bounded installed-schema probes for the Codex adapter."""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
from collections.abc import Callable
from pathlib import Path
from typing import Any

from .. import children
from ..supervisor import RUNTIME_DIR
from ..vendor_env_scrub import SENSITIVE_ENV as _SENSITIVE_ENV
from .codex_protocol_support import _is_system_drive, _load_schema, probe_schema_capabilities


def _retire_owned_empty_directory(path: Path) -> None:
    """Remove one owned empty runtime directory; nonempty means another owner still uses it."""

    try:
        path.rmdir()
    except FileNotFoundError:
        return
    except OSError:
        try:
            if any(path.iterdir()):
                return
        except FileNotFoundError:
            return
        raise


def _command_prefix(command: str | os.PathLike[str] | list[str] | tuple[str, ...]) -> list[str]:
    if isinstance(command, (list, tuple)):
        if not command:
            raise ValueError("empty codex command")
        prefix = [str(value) for value in command]
        if any(not value or "\x00" in value for value in prefix):
            raise ValueError("invalid codex command")
        return prefix
    prefix = [str(command)]
    prefix[0] = shutil.which(prefix[0]) or prefix[0]
    return prefix


def _with_generated_schema(
    codex_cmd: str | os.PathLike[str] | list[str] | tuple[str, ...],
    callback: Callable[[Path], Any],
    *,
    runtime_dir: str | os.PathLike[str] | None,
    timeout: float,
) -> Any:
    parent = Path(runtime_dir) if runtime_dir is not None else RUNTIME_DIR
    parent = parent.resolve()
    if _is_system_drive(parent):
        raise RuntimeError("Codex schema runtime must be off the system drive")
    parent_created = not parent.exists()
    parent.mkdir(parents=True, exist_ok=True)
    try:
        with tempfile.TemporaryDirectory(prefix="codex-schema-", dir=str(parent)) as temp:
            root = Path(temp)
            out = root / "schema"
            home = root / "codex-home"
            temp_root = root / "tmp"
            out.mkdir()
            home.mkdir()
            temp_root.mkdir()
            child_env = children.compose_child_env()
            for name in _SENSITIVE_ENV:
                child_env.pop(name, None)
            child_env["CODEX_HOME"] = str(home)
            for name in ("TEMP", "TMP", "TMPDIR", "SQLITE_TMPDIR"):
                child_env[name] = str(temp_root)
            command = [
                *_command_prefix(codex_cmd),
                "app-server",
                "generate-json-schema",
                "--experimental",
                "--out",
                str(out),
            ]
            proc = subprocess.run(  # noqa: S603 -- fixed local binary/schema generator; no authenticated turn
                command,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                env=child_env,
                timeout=timeout,
            )
            if proc.returncode != 0:
                raise RuntimeError(f"codex schema generation failed with exit code {proc.returncode}")
            return callback(out)
    finally:
        if parent_created:
            _retire_owned_empty_directory(parent)


def schema_from_live_dump(
    codex_cmd: str | os.PathLike[str] | list[str] | tuple[str, ...] = "codex",
    timeout: float = 30.0,
    *,
    runtime_dir: str | os.PathLike[str] | None = None,
) -> dict[str, Any]:
    """Generate and return the four schemas consumed by the safety probe."""

    def read_schemas(out: Path) -> dict[str, Any]:
        return {
            "client": _load_schema(out / "ClientRequest.json"),
            "server": _load_schema(out / "ServerRequest.json"),
            "turn_start": _load_schema(out / "v2" / "TurnStartParams.json"),
            "hooks_list": _load_schema(out / "v2" / "HooksListResponse.json"),
        }

    return _with_generated_schema(codex_cmd, read_schemas, runtime_dir=runtime_dir, timeout=timeout)


def schema_capabilities_from_installed(
    codex_cmd: str | os.PathLike[str] | list[str] | tuple[str, ...] = "codex",
    *,
    runtime_dir: str | os.PathLike[str] | None = None,
    timeout: float = 30.0,
) -> dict[str, Any]:
    return _with_generated_schema(
        codex_cmd,
        probe_schema_capabilities,
        runtime_dir=runtime_dir,
        timeout=timeout,
    )


__all__ = ["schema_capabilities_from_installed", "schema_from_live_dump"]
