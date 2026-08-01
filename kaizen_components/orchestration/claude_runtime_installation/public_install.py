"""Bounded Claude runtime implementation functions."""

from __future__ import annotations

from ..claude_runtime_support import (
    ClaudeRuntimeError,
    _public_value,
    os,
    shutil,
    subprocess,
)
from .installer import (
    _install_runtime_locked,
)
from .manifest_lock import (
    _require_non_system_runtime,
    _runtime_root,
)
from .runtime_files import (
    _installer_lock,
    _is_reparse,
)
def install_runtime(
    repo_root_or_runtime_root: str | os.PathLike[str],
    *,
    node_executable: str | os.PathLike[str],
    npm_executable: str | os.PathLike[str],
    source_root: str | os.PathLike[str] | None = None,
    runner: Runner = subprocess.run,
    system: str | None = None,
    machine: str | None = None,
) -> dict[str, object]:
    """Install the audited lock exactly, or validate and reuse the warm runtime.

    No package update or lock generation occurs here. Missing locks, lifecycle
    scripts, native optionals, and integrity drift fail closed. One local and
    cross-process lock serializes cleanup through atomic pointer publication.
    """

    runtime_root = _runtime_root(repo_root_or_runtime_root)
    _require_non_system_runtime(runtime_root)
    runtime_root.mkdir(parents=True, exist_ok=True)
    with _public_value("_installer_lock", _installer_lock)(runtime_root):
        try:
            return _install_runtime_locked(
                runtime_root,
                node_executable=node_executable,
                npm_executable=npm_executable,
                source_root=source_root,
                runner=runner,
                system=system,
                machine=machine,
            )
        except Exception:
            # The installer lock excludes a second same-process stage. Remove only this process's
            # unpublished build directories; aged cleanup remains the backstop for hard termination.
            prefix = f".partial-{os.getpid()}-"
            for entry in runtime_root.iterdir():
                if entry.name.startswith(prefix):
                    try:
                        if not _is_reparse(entry, field="runtime_cleanup") and entry.is_dir():
                            shutil.rmtree(entry)
                    except (OSError, ClaudeRuntimeError):
                        pass
            raise


__all__ = [
    "ClaudeRuntimeError", "NODE_TYPES_VERSION", "RUNTIME_KIND", "SDK_PACKAGE", "SDK_VERSION",
    "TYPESCRIPT_VERSION", "WORKER_PROTOCOL", "ZOD_VERSION", "cleanup_abandoned_partials",
    "install_runtime", "resolve_worker_command",
    "runtime_capability", "source_package_root", "validate_runtime",
]

