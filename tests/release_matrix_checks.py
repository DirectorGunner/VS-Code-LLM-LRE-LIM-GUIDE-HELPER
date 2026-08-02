"""Command execution and prerequisite checks for the release-validation driver."""

from __future__ import annotations

import hashlib
import os
import re
import shutil
import sqlite3
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable, Mapping

from kaizen_components.code_line_audit_scan import discover_code_files
from kaizen_components.database_lifecycle.backup_snapshot import open_readonly
from kaizen_components.workspace_allocation import (
    TestRunContext,
    allocate_test_component,
    cleanup_test_context,
    resolve_test_context,
    test_child_environment,
    validate_subject,
)
from tests.release_process_snapshot import (
    ProcessIdentity,
    capture_launched_process,
    persistent_path_snapshot as _persistent_path_snapshot,
    process_snapshot,
)


REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
STATUSES = frozenset({"PASS", "FAIL", "ERROR", "NOT_RUN", "INAPPLICABLE"})
LIVE_PROVIDERS = (
    "ollama",
    "codex",
    "claude",
    "comfyui",
    "gpu_embedding",
    "reranking",
)
PYTHON_PLATFORMS = ("windows", "linux")
PYTHON_LANES = ("core", "platform", "slow")
PYTHON_CHECK_IDS = tuple(
    f"python_{platform}_{lane}"
    for platform in PYTHON_PLATFORMS
    for lane in PYTHON_LANES
)
EXPECTED_CHECK_IDS = (
    *PYTHON_CHECK_IDS,
    "extension_vsix",
    "installer_static",
    "public_contract",
    "extension_dynamic",
    "claude_worker_compiled",
    "extension_locked_install",
    "extension_locked_test",
    "claude_worker_locked_install",
    "claude_worker_locked_test",
    "dependency_audit",
    *(f"live_{provider}" for provider in LIVE_PROVIDERS),
    "installer_windows_machine_acceptance",
    "installer_linux_machine_acceptance",
    "remote_ci",
    "aggregate_code_audit",
    "strict_cleanup",
)
_SKIP_PATTERN = re.compile(r"(?:skipped[= ]+|\bskip(?:ped)?\b)", re.IGNORECASE)
_LAUNCHED_PROCESSES: set[ProcessIdentity] = set()
_LAUNCH_TRACKING_UNCERTAINTIES: list[str] = []


@dataclass(frozen=True)
class Check:
    """One deterministic command result used as gate evidence."""

    check_id: str
    status: str
    command: tuple[str, ...]
    exit_code: int | None
    stdout_sha256: str | None
    stderr_sha256: str | None
    output_tail: str
    disposition: str | None = None

    def as_json(self) -> dict[str, Any]:
        return {
            "check_id": self.check_id,
            "command": list(self.command),
            "disposition": self.disposition,
            "exit_code": self.exit_code,
            "output_tail": self.output_tail,
            "stderr_sha256": self.stderr_sha256,
            "stdout_sha256": self.stdout_sha256,
            "status": self.status,
        }


def hash_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def run_check(
    check_id: str,
    command: Iterable[str],
    *,
    cwd: Path = REPOSITORY_ROOT,
    environment: Mapping[str, str] | None = None,
    timeout: int = 3600,
    require_no_skips: bool = False,
) -> Check:
    args = tuple(map(str, command))
    try:
        process = subprocess.Popen(
            args,
            cwd=os.fspath(cwd),
            env=None if environment is None else dict(environment),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            shell=False,
        )
        try:
            launched = capture_launched_process(
                pid=process.pid,
                parent_pid=os.getpid(),
                name=Path(args[0]).name,
                process_handle=(
                    int(process._handle)  # type: ignore[attr-defined]  # Windows Popen contract
                    if os.name == "nt"
                    else None
                ),
            )
        except Exception as error:  # noqa: BLE001 -- capture failure becomes release uncertainty
            _LAUNCH_TRACKING_UNCERTAINTIES.append(
                f"pid={process.pid} launch identity capture failed: {error}"
            )
        else:
            _LAUNCHED_PROCESSES.add(launched)
        try:
            stdout, stderr = process.communicate(timeout=timeout)
        except subprocess.TimeoutExpired as error:
            process.kill()
            stdout, stderr = process.communicate()
            detail = str(error)
            return Check(
                check_id,
                "ERROR",
                args,
                None,
                hash_bytes(stdout),
                hash_bytes(stderr),
                detail[-2000:],
            )
    except OSError as error:
        return Check(check_id, "ERROR", args, None, None, None, str(error)[-2000:])
    output = (stdout + b"\n" + stderr).decode("utf-8", errors="replace")
    status = "PASS" if process.returncode == 0 else "FAIL"
    disposition = None
    if status == "PASS" and require_no_skips and _SKIP_PATTERN.search(output):
        status = "NOT_RUN"
        disposition = "live selection skipped because its explicit prerequisites were unavailable"
    return Check(
        check_id,
        status,
        args,
        process.returncode,
        hash_bytes(stdout),
        hash_bytes(stderr),
        output[-2000:],
        disposition,
    )


def not_run(check_id: str, disposition: str) -> Check:
    return Check(check_id, "NOT_RUN", (), None, None, None, "", disposition)


def inapplicable(check_id: str, disposition: str) -> Check:
    """Return one explicitly out-of-scope check without weakening selected checks."""
    return Check(check_id, "INAPPLICABLE", (), None, None, None, "", disposition)


def combine(checks: Iterable[Check]) -> str:
    values = [check.status for check in checks]
    if not values:
        return "INAPPLICABLE"
    for status in ("ERROR", "FAIL", "NOT_RUN"):
        if status in values:
            return status
    if all(status == "INAPPLICABLE" for status in values):
        return "INAPPLICABLE"
    return "PASS"


def reset_process_tracking() -> None:
    _LAUNCHED_PROCESSES.clear()
    _LAUNCH_TRACKING_UNCERTAINTIES.clear()


def launched_process_identities() -> frozenset[ProcessIdentity]:
    return frozenset(_LAUNCHED_PROCESSES)


def launch_tracking_uncertainties() -> tuple[str, ...]:
    return tuple(_LAUNCH_TRACKING_UNCERTAINTIES)


def preflight(
    *,
    include_extension: bool = False,
    include_linux: bool = False,
) -> dict[str, Any]:
    """Check only prerequisites for the current scope and explicit development selections."""
    worker = (
        REPOSITORY_ROOT
        / "kaizen_components"
        / "orchestration"
        / "vendor_workers"
        / "claude_agent"
    )
    requirements = {
        "architecture": (REPOSITORY_ROOT / "docs" / "ARCHITECTURE_main.html").is_file(),
        "control_database": (REPOSITORY_ROOT / "AI" / "db" / "kaizen.db").is_file(),
        "python": Path(sys.executable).is_file(),
        "test_runner": (REPOSITORY_ROOT / "tests" / "run_tests.py").is_file(),
        "windows_host": os.name == "nt",
    }
    if include_extension:
        requirements.update({
            "claude_lock": (worker / "package-lock.json").is_file(),
            "extension_lock": (REPOSITORY_ROOT / "extension" / "package-lock.json").is_file(),
            "node": shutil.which("node") is not None,
            "npm": shutil.which("npm.cmd" if os.name == "nt" else "npm") is not None,
        })
    if include_linux:
        requirements["genuine_linux_host"] = sys.platform.startswith("linux")
    database_tables: list[str] = []
    if requirements["control_database"]:
        database = REPOSITORY_ROOT / "AI" / "db" / "kaizen.db"
        try:
            connection = open_readonly(database.resolve(strict=True))
            try:
                connection.execute("PRAGMA query_only=ON")
                database_tables = [
                    row[0]
                    for row in connection.execute(
                        "SELECT name FROM sqlite_master WHERE type='table' "
                        "AND name IN ('tests','temp')"
                    )
                ]
            finally:
                connection.close()
        except (OSError, sqlite3.Error):
            database_tables = []
    requirements["retained_tables"] = set(database_tables) == {"temp", "tests"}
    return {
        "requirements": requirements,
        "status": "PASS" if all(requirements.values()) else "FAIL",
    }


from tests.release_installer_checks import (  # noqa: E402 - compatibility facade
    code_inventory as _code_inventory,
    combined_machine_check as _combined_machine_check,
    installer_command as _installer_command,
    installer_machine_checks,
    path_authority_failure as _path_authority_failure,
    stable_install_state as _stable_install_state,
)
from tests.release_local_checks import (  # noqa: E402 - compatibility facade
    install_and_test as _install_and_test,
    live_checks,
    local_checks,
    locked_node_checks,
    prepare_test_context as _prepare_test_context,
)


__all__ = [
    "Check",
    "EXPECTED_CHECK_IDS",
    "LIVE_PROVIDERS",
    "PYTHON_CHECK_IDS",
    "STATUSES",
    "combine",
    "hash_bytes",
    "inapplicable",
    "installer_machine_checks",
    "live_checks",
    "local_checks",
    "not_run",
    "preflight",
    "process_snapshot",
    "launched_process_identities",
    "launch_tracking_uncertainties",
    "reset_process_tracking",
]
