"""Installer acceptance helpers for the release-validation matrix."""

from __future__ import annotations

import json
import os
import shutil
import sys
from pathlib import Path
from typing import Any, Mapping


def _matrix() -> Any:
    from tests import release_matrix_checks

    return release_matrix_checks


def code_inventory(root: Path) -> dict[str, str]:
    matrix = _matrix()
    return {
        path.relative_to(root).as_posix(): matrix.hash_bytes(path.read_bytes())
        for path in matrix.discover_code_files(root)
    }


def stable_install_state(devroot: Path, project_name: str) -> tuple[str, dict[str, str]]:
    matrix = _matrix()
    project = devroot / project_name
    if not (project / ".git").is_dir() or not (project / "kaizen.py").is_file():
        raise RuntimeError("installer did not materialize the expected project repository")
    inventory = matrix._code_inventory(project)
    stable_files: dict[str, str] = {}
    for pattern in (
        "AI/db/*.db",
        "AI/db/*.db-wal",
        "AI/db/*.db-shm",
        "_workspace/*.code-workspace",
        "open-*.cmd",
        "open-*.sh",
    ):
        for path in sorted(project.glob(pattern)):
            if path.is_file():
                stable_files[path.relative_to(project).as_posix()] = matrix.hash_bytes(
                    path.read_bytes()
                )
    payload = json.dumps(
        {"authored_code": inventory, "stable_files": stable_files},
        ensure_ascii=True,
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")
    return matrix.hash_bytes(payload), inventory


def combined_machine_check(
    check_id: str,
    command: tuple[str, ...],
    cold: Any,
    warm: Any | None,
    *,
    failure: str | None = None,
) -> Any:
    matrix = _matrix()
    evidence = [cold] + ([] if warm is None else [warm])
    status = "FAIL" if failure else matrix.combine(evidence)
    exit_code = (
        None
        if status == "ERROR"
        else 0
        if status == "PASS"
        else next((item.exit_code for item in evidence if item.exit_code not in {None, 0}), 1)
    )
    stdout_sha256 = matrix.hash_bytes(
        "\n".join(item.stdout_sha256 or "" for item in evidence).encode("ascii")
    )
    stderr_sha256 = matrix.hash_bytes(
        "\n".join(item.stderr_sha256 or "" for item in evidence).encode("ascii")
    )
    details = [
        "installer_command_repetitions=2" if warm is not None
        else "installer_command_repetitions=1"
    ]
    if failure:
        details.append(failure)
    details.extend(
        f"{label}_output={item.output_tail}"
        for label, item in zip(("cold", "warm"), evidence)
        if item.output_tail
    )
    return matrix.Check(
        check_id,
        status,
        command,
        exit_code,
        stdout_sha256,
        stderr_sha256,
        "\n".join(details)[-2000:],
    )


def installer_command(platform: str, devroot: Path, project_name: str) -> tuple[str, ...]:
    matrix = _matrix()
    if platform == "windows":
        powershell = shutil.which("powershell.exe") or "powershell.exe"
        command = [
            powershell,
            "-NoProfile",
            "-NonInteractive",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            os.fspath(matrix.REPOSITORY_ROOT / "setup" / "install-agent-kaizen.ps1"),
            "-DevRoot",
            os.fspath(devroot),
            "-RepoName",
            project_name,
            "-RepoSource",
            os.fspath(matrix.REPOSITORY_ROOT),
            "-NoPersistDevRoot",
            "-NoPrompt",
            "-NoPause",
            "-NoProgressHeader",
            "-NoUserEnvWrites",
            "-AssumeYes",
            "-NoDevTools",
            "-GitMode",
            "external",
            "-GhMode",
            "skip",
        ]
        git = shutil.which("git")
        if git:
            command.extend(("-GitPath", git))
        return tuple(command)
    bash = shutil.which("bash") or "bash"
    return (
        bash,
        os.fspath(matrix.REPOSITORY_ROOT / "setup" / "install-agent-kaizen.sh"),
        "--devroot",
        os.fspath(devroot),
        "--project-name",
        project_name,
        "--repo-source",
        os.fspath(matrix.REPOSITORY_ROOT),
        "--no-progress",
        "--no-user-env-writes",
        "--assume-yes",
        "--no-input",
        "--no-dev-tools",
    )


def path_authority_failure(before: Mapping[str, str | None]) -> str | None:
    matrix = _matrix()
    try:
        after = matrix._persistent_path_snapshot()
    except OSError as error:
        return f"PATH authority could not be verified after installer execution: {error}"
    if dict(before) != after:
        return "installer changed process, user, machine, or shell-profile PATH authority"
    return None


def installer_machine_checks(
    *,
    approve_machine_changes: bool,
    approve_network: bool,
    include_linux: bool = False,
    target_subject: str | None,
    context: Any,
    environment: Mapping[str, str],
) -> list[Any]:
    """Run clean and warm installer acceptance only behind both explicit approvals."""
    matrix = _matrix()
    host = "windows" if os.name == "nt" else "linux" if sys.platform.startswith("linux") else None
    results = {}
    for platform in matrix.PYTHON_PLATFORMS:
        check_id = f"installer_{platform}_machine_acceptance"
        if platform == "linux" and not include_linux:
            results[platform] = matrix.inapplicable(
                check_id,
                "genuine Linux installer support is in development; select --include-linux explicitly",
            )
        elif platform != host:
            results[platform] = matrix.not_run(
                check_id,
                f"genuine {platform.capitalize()} host execution is unavailable in this run",
            )
        elif not approve_machine_changes:
            results[platform] = matrix.inapplicable(
                check_id,
                "installer machine acceptance was not explicitly selected and approved",
            )
    if host is None:
        return [results[platform] for platform in matrix.PYTHON_PLATFORMS]
    check_id = f"installer_{host}_machine_acceptance"
    if host == "linux" and not include_linux:
        return [results[platform] for platform in matrix.PYTHON_PLATFORMS]
    if not approve_machine_changes:
        return [results[platform] for platform in matrix.PYTHON_PLATFORMS]
    if not approve_network:
        results[host] = matrix.not_run(
            check_id,
            "clean installer dependency/download approval is absent",
        )
        return [results[platform] for platform in matrix.PYTHON_PLATFORMS]
    if target_subject is None:
        results[host] = matrix.not_run(
            check_id,
            "provide an exact --installer-target-subject for the run-owned non-system-drive target",
        )
        return [results[platform] for platform in matrix.PYTHON_PLATFORMS]
    subject = matrix.validate_subject(target_subject)
    reservation = matrix.allocate_test_component(context, "installer_acceptance", f"{subject}-")
    devroot = reservation / "devroot"
    if os.name == "nt":
        system_drive = os.environ.get("SystemDrive", "C:").rstrip("\\/")
        if devroot.drive.rstrip("\\/").casefold() == system_drive.casefold():
            raise RuntimeError("installer acceptance target must not use the Windows system drive")
    project_name = "agent-kaizen-release"
    command = matrix._installer_command(host, devroot, project_name)
    try:
        path_before = matrix._persistent_path_snapshot()
    except OSError as error:
        results[host] = matrix.Check(
            check_id,
            "ERROR",
            command,
            None,
            None,
            None,
            f"PATH authority could not be captured before installer execution: {error}",
        )
        return [results[platform] for platform in matrix.PYTHON_PLATFORMS]
    cold = matrix.run_check(check_id + ".cold", command, environment=environment, timeout=7200)
    if cold.status != "PASS":
        results[host] = matrix._combined_machine_check(
            check_id,
            command,
            cold,
            None,
            failure=matrix._path_authority_failure(path_before),
        )
        return [results[platform] for platform in matrix.PYTHON_PLATFORMS]
    try:
        cold_state, installed_inventory = matrix._stable_install_state(devroot, project_name)
        source_inventory = matrix._code_inventory(matrix.REPOSITORY_ROOT)
    except (OSError, RuntimeError, ValueError) as error:
        results[host] = matrix._combined_machine_check(
            check_id,
            command,
            cold,
            None,
            failure=(
                matrix._path_authority_failure(path_before)
                or f"cold install verification failed: {error}"
            ),
        )
        return [results[platform] for platform in matrix.PYTHON_PLATFORMS]
    if installed_inventory != source_inventory:
        changed = sorted(set(installed_inventory) ^ set(source_inventory))
        changed.extend(
            path
            for path in sorted(set(installed_inventory) & set(source_inventory))
            if installed_inventory[path] != source_inventory[path]
        )
        results[host] = matrix._combined_machine_check(
            check_id,
            command,
            cold,
            None,
            failure=(
                matrix._path_authority_failure(path_before)
                or "installed authored-code inventory differs from the active source: "
                + ", ".join(changed[:20])
            ),
        )
        return [results[platform] for platform in matrix.PYTHON_PLATFORMS]
    warm = matrix.run_check(check_id + ".warm", command, environment=environment, timeout=7200)
    failure = None
    if warm.status == "PASS":
        try:
            warm_state, warm_inventory = matrix._stable_install_state(devroot, project_name)
            if warm_state != cold_state or warm_inventory != installed_inventory:
                failure = "warm installer rerun changed stable installed state"
        except (OSError, RuntimeError, ValueError) as error:
            failure = f"warm install verification failed: {error}"
    failure = matrix._path_authority_failure(path_before) or failure
    results[host] = matrix._combined_machine_check(
        check_id,
        command,
        cold,
        warm,
        failure=failure,
    )
    return [results[platform] for platform in matrix.PYTHON_PLATFORMS]


__all__ = [
    "code_inventory",
    "combined_machine_check",
    "installer_command",
    "installer_machine_checks",
    "path_authority_failure",
    "stable_install_state",
]
