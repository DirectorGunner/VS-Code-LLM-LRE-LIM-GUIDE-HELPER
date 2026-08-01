"""Q12 runtime and model selection from the repository configuration."""

from __future__ import annotations

import tomllib
import os
import sys
from dataclasses import asdict, dataclass
from pathlib import Path

from ..denials import KaizenDenied


_MAXIMUM_CONFIGURATION_BYTES = 65_536
_REQUIRED_KEYS = frozenset({
    "embedding_runtime",
    "embedding_model",
    "reranker_runtime",
    "reranker_model",
})
_MODEL_DIRECTORY_NAMES = {
    "embedding_model": "models--Qwen--Qwen3-Embedding-8B",
    "reranker_model": "models--Qwen--Qwen3-Reranker-8B",
}
_SUPPORTED_RUNTIMES = frozenset({"PyTorch"})
_PYTORCH_ENVIRONMENT = Path("Python/venvs/kaizen")


@dataclass(frozen=True)
class CodeVectorConfiguration:
    """Validated Q12 runtime and model selection."""

    embedding_runtime: str
    embedding_model: str
    reranker_runtime: str
    reranker_model: str

    def payload(self) -> dict[str, str]:
        return asdict(self)

    def snapshot_path(self, devroot: Path, lane: str, revision: str) -> Path:
        field = f"{lane}_model"
        root = _resolve_relative(devroot, getattr(self, field), field)
        return root / "snapshots" / revision


def _deny(message: str, **fields: object) -> KaizenDenied:
    return KaizenDenied(
        "DENIED_Q12_CONFIGURATION",
        {
            "message": message,
            **fields,
            "required_action": "repair the root configuration.toml [code_vectors] selection",
        },
        exit_code=2,
    )


def _resolve_relative(devroot: Path, value: str, field: str) -> Path:
    portable = value.replace("\\", "/")
    candidate = Path(portable)
    if candidate.is_absolute() or not portable or any(
        part in {"", ".", ".."} for part in portable.split("/")
    ):
        raise _deny(
            f"configuration.toml {field} must be a normalized DEVROOT-relative path",
            field=field,
            selected=value,
        )
    try:
        resolved_devroot = devroot.resolve(strict=True)
        resolved = (resolved_devroot / candidate).resolve(strict=False)
        resolved.relative_to(resolved_devroot)
    except (OSError, ValueError) as error:
        raise _deny(
            f"configuration.toml {field} escapes or cannot resolve beneath DEVROOT",
            field=field,
            selected=value,
        ) from error
    return resolved


def validate_current_runtime(selected_runtime: str, devroot: Path, lane: str) -> None:
    """Require the selected runtime and its managed Python environment."""

    if selected_runtime not in _SUPPORTED_RUNTIMES:
        raise _deny(
            f"the configured {lane} runtime is unsupported",
            lane=lane,
            selected=selected_runtime,
            available=sorted(_SUPPORTED_RUNTIMES),
        )
    runtime_root = devroot / _PYTORCH_ENVIRONMENT
    executable = runtime_root / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    try:
        expected = executable.resolve(strict=True)
        current = Path(sys.executable).resolve(strict=True)
    except OSError as error:
        raise _deny(
            f"the configured {lane} runtime is unavailable",
            lane=lane,
            runtime=str(runtime_root),
        ) from error
    if current != expected:
        raise _deny(
            f"Q12 is not running in the configured {lane} runtime",
            lane=lane,
            configured_runtime=str(runtime_root),
            active_python=str(current),
        )


def load_code_vector_configuration(workspace: Path, devroot: Path) -> CodeVectorConfiguration:
    """Read and validate the exact ARC-061 runtime/model selection."""

    path = workspace / "configuration.toml"
    if path.is_symlink() or not path.is_file():
        raise _deny("configuration.toml must be a regular non-symlink file")
    try:
        raw = path.read_bytes()
    except OSError as error:
        raise _deny("configuration.toml could not be read", reason=str(error)) from error
    if len(raw) > _MAXIMUM_CONFIGURATION_BYTES:
        raise _deny(
            "configuration.toml exceeds its deterministic parser bound",
            maximum_bytes=_MAXIMUM_CONFIGURATION_BYTES,
        )
    try:
        parsed = tomllib.loads(raw.decode("utf-8"))
    except (UnicodeError, tomllib.TOMLDecodeError) as error:
        raise _deny("configuration.toml is invalid UTF-8 TOML", reason=str(error)) from error
    if parsed.get("schema_version") != 1:
        raise _deny("configuration.toml schema_version must be exactly 1")
    lane = parsed.get("code_vectors")
    if not isinstance(lane, dict):
        raise _deny("configuration.toml must contain [code_vectors]")
    keys = frozenset(lane)
    if keys != _REQUIRED_KEYS:
        raise _deny(
            "configuration.toml [code_vectors] must contain exactly the supported keys",
            missing=sorted(_REQUIRED_KEYS - keys),
            unknown=sorted(keys - _REQUIRED_KEYS),
        )
    selected: dict[str, str] = {}
    for field in sorted(_REQUIRED_KEYS):
        value = lane.get(field)
        if not isinstance(value, str) or not value.strip():
            raise _deny(f"configuration.toml {field} must be a nonempty string", field=field)
        selected[field] = value.strip()
        if field.endswith("_runtime"):
            if selected[field] not in _SUPPORTED_RUNTIMES:
                raise _deny(
                    f"configuration.toml {field} must select an available runtime",
                    field=field,
                    selected=selected[field],
                    available=sorted(_SUPPORTED_RUNTIMES),
                )
            continue
        selected[field] = selected[field].replace("\\", "/").strip("/")
        resolved = _resolve_relative(devroot, selected[field], field)
        expected_name = _MODEL_DIRECTORY_NAMES.get(field)
        if expected_name is not None and resolved.name != expected_name:
            raise _deny(
                f"configuration.toml {field} does not select the ARC-061 Qwen model",
                field=field,
                selected=selected[field],
                required_directory=expected_name,
            )
    return CodeVectorConfiguration(**selected)


__all__ = [
    "CodeVectorConfiguration",
    "load_code_vector_configuration",
    "validate_current_runtime",
]
