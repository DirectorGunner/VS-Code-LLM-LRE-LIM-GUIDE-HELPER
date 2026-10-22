"""Atomic launcher lifecycle journals and proof-based admission recovery."""

from __future__ import annotations

from kaizen_components.json_text import json_text
from . import launcher_diagnostics as _diagnostics

from kaizen_components.message_display import Message, capture as owned_capture, exception as display_exception, text as owned_text, attach as display_attach

import os
import time
import uuid
from contextlib import contextmanager, ExitStack
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ..file_lock import ByteRangeFileLock
from .launcher_process import _identity_valid, capture_posix_identity, controller_evidence

RECOVERY_GLOB = "launcher-recovery-*.json"
RECOVERY_KIND = "reprose-launcher-recovery"
RECOVERY_SCHEMA = "reprose-launcher-recovery/v4"
REASON_EXITED = "exited"


class RecoveryAdmissionError(OSError):
    """A prior launch journal lacks terminal ownership proof."""

    def __init__(self, message: str, *, findings: list[dict[str, Any]] | None = None) -> None:
        super().__init__(message)
        self.findings = findings or []
        self._action_message = owned_text('launcher.recovery.action',
                                          flag_dry_run=owned_capture(owned_text('flag.dry_run')))
        self.required_action = self._action_message.canonical


    @property
    def action_message(self) -> Message | None:
        owned = self._action_message
        return owned if owned.canonical == self.required_action else None


def launch_id() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S") + "-" + uuid.uuid4().hex


def _atomic_write(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.parent / f".{path.name}.{uuid.uuid4().hex}.tmp"
    try:
        with temporary.open("x", encoding="utf-8", newline="\n") as handle:
            handle.write(json_text(payload, sort_keys=True))
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        deadline = time.monotonic() + 3.0
        while True:
            try:
                os.replace(temporary, path)
                break
            except PermissionError as exc:
                # Bound children poll the journal during commit. Windows readers
                # briefly exclude replacement; retain the flushed temporary file.
                if getattr(exc, "winerror", None) not in {5, 32, 33} or time.monotonic() >= deadline:
                    raise
                time.sleep(0.01)
    except BaseException:
        try:
            temporary.unlink(missing_ok=True)
        except OSError:
            pass
        raise


def _timestamp() -> str:
    return datetime.now(timezone.utc).isoformat()


def admission_lock(directory: Path) -> ByteRangeFileLock:
    return ByteRangeFileLock(directory / "launcher-admission.lock", timeout=10.0)


def _admission_paths(directory: Path) -> tuple[Path, ...]:
    """Find retained and current journal storage without creating locks or directories."""
    current = directory.resolve(strict=False)
    historical = current.parent / "sessions"
    directories = []
    try:
        found = historical.lstat()
    except FileNotFoundError:
        pass
    else:
        if historical.is_symlink() or getattr(found, "st_file_attributes", 0) & 0x400 or not historical.is_dir():
            raise display_exception(RecoveryAdmissionError, 'launcher.recovery.directory')
        if historical.resolve(strict=True).parent != current.parent:
            raise display_exception(RecoveryAdmissionError, 'launcher.recovery.outside')
        directories.append(historical)
    directories.append(current)
    return tuple(directories)


@contextmanager
def admission_directories(directory: Path):
    """Lock current launch storage and any retained launch evidence before admission."""
    directories = _admission_paths(directory)
    with ExitStack() as locks:
        for selected in directories:
            locks.enter_context(admission_lock(selected))
        yield directories


def _normalize_record(payload: Any) -> tuple[Any, bool]:
    """Decode version-three launch evidence without rewriting its stored bytes."""
    if not isinstance(payload, dict) or payload.get("schema") != "reprose-launcher-recovery/v3":
        return payload, False
    if "controllers" in payload or not isinstance(payload.get("sessions"), list):
        return payload, True
    normalized = dict(payload)
    normalized["schema"] = RECOVERY_SCHEMA
    normalized["controllers"] = normalized.pop("sessions")
    return normalized, True


class LaunchJournal:
    """One pre-acquisition record updated as launch ownership becomes known."""

    def __init__(self, path: Path, payload: dict[str, Any]) -> None:
        self.path = path
        self.payload = payload

    @classmethod
    def create(
        cls, directory: Path, identifier: str, *, windows: bool,
        creator_identity: dict[str, Any],
        contained: bool = False,
    ) -> "LaunchJournal":
        creator_pid = creator_identity.get("pid")
        if not isinstance(creator_pid, int) or not _identity_valid(
            creator_identity, creator_pid, windows=windows
        ):
            raise display_exception(RecoveryAdmissionError, 'launcher.recovery.creator')
        path = directory / f"launcher-recovery-{identifier}.json"
        payload = {
            "schema": RECOVERY_SCHEMA,
            "kind": RECOVERY_KIND,
            "launch_id": identifier,
            "platform": "windows" if windows else "posix",
            "creator": dict(creator_identity),
            "status": "unresolved",
            "created_at": _timestamp(),
            "controllers": [],
        }
        if contained:
            from .launcher_transaction import LAUNCH_CONTRACT

            payload["launch_contract"] = LAUNCH_CONTRACT
        _atomic_write(path, payload)
        return cls(path, payload)

    def _commit(self) -> None:
        _atomic_write(self.path, self.payload)

    def prepare_controller(self, index: int, log_path: Path, *, activated: bool) -> None:
        row = {
            "index": index,
            "pid": None,
            "birth_identity": {"state": "pending"},
            "process_group": None,
            "activated": activated,
            "log_path": str(log_path),
        }
        if self.payload.get("launch_contract"):
            from . import launcher_job, launcher_transaction

            token = uuid.uuid4().hex
            row.update(launch_token=token, job_contract=launcher_transaction.JOB_CONTRACT,
                       job_name=launcher_job.make_name(self.payload["launch_id"], index, token))
        self.payload["controllers"].append(row)
        self._commit()

    def record_process(self, index: int, evidence: dict[str, Any]) -> None:
        self._controller(index).update(evidence)
        self._commit()

    def record_activation(self, index: int) -> None:
        self._controller(index)["activated"] = True
        self._commit()

    def record_failure(self, failure: BaseException) -> None:
        self.payload["status"] = "unresolved"
        self.payload["failure"] = f"{type(failure).__name__}: {failure}"
        self.payload["failure_at"] = _timestamp()
        self._commit()

    def rollback_proven(self) -> None:
        from .launcher_reconciliation import _terminalize

        _terminalize(
            self.path,
            self.payload,
            "absence-proven",
            _absence_proof(self.payload, "rollback"),
        )

    def record_launch_complete(self) -> None:
        self.payload["launch_complete_at"] = _timestamp()
        self._commit()

    def _controller(self, index: int) -> dict[str, Any]:
        for row in self.payload["controllers"]:
            if row.get("index") == index:
                return row
        raise display_exception(RuntimeError, 'launcher.recovery.controller_index', index=owned_capture(index))


def _inventory(payload: Any, key: str) -> list[int]:
    if not isinstance(payload, dict) or not isinstance(payload.get("controllers"), list):
        return []
    return sorted({
        row[key] for row in payload["controllers"]
        if isinstance(row, dict)
        and type(row.get(key)) is int
        and row[key] > 0
    })


def _pids(payload: Any) -> list[int]:
    return _inventory(payload, "pid")


def _groups(payload: Any) -> list[int]:
    return _inventory(payload, "process_group")


def _valid_inventory(value: Any) -> bool:
    return isinstance(value, list) and all(type(item) is int and item > 0 for item in value)


def _valid_timestamp(value: Any) -> bool:
    if not isinstance(value, str) or not value:
        return False
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return False
    return parsed.tzinfo is not None and parsed.utcoffset() == timezone.utc.utcoffset(parsed)


def _record_problem(payload: Any, *, windows: bool, _display=None) -> str | None:
    if not isinstance(payload, dict):
        return _diagnostics.record(owned_text('recovery.record.object'), _display)
    creator = payload.get("creator")
    if (
        payload.get("schema") != RECOVERY_SCHEMA
        or payload.get("kind") != RECOVERY_KIND
        or not isinstance(payload.get("launch_id"), str)
        or not payload["launch_id"]
        or payload.get("platform") != ("windows" if windows else "posix")
        or not _valid_timestamp(payload.get("created_at"))
        or not isinstance(creator, dict)
        or not _identity_valid(creator, creator.get("pid"), windows=windows)
        or ("launch_complete_at" in payload and not _valid_timestamp(
            payload.get("launch_complete_at")
        ))
        or ("failure_at" in payload and not _valid_timestamp(payload.get("failure_at")))
    ):
        return _diagnostics.record(owned_text('recovery.record.invalid'), _display)
    return None


def _validate_controllers(
    controllers: list[Any], *, windows: bool,
    _display=None,
) -> tuple[list[dict[str, Any]] | None, str | None]:
    if len(controllers) > 64:
        return None, _diagnostics.record(owned_text('recovery.controller.bound'), _display)
    validated: list[dict[str, Any]] = []
    indexes: set[int] = set()
    pids: set[int] = set()
    for row in controllers:
        if not isinstance(row, dict):
            return None, _diagnostics.record(owned_text('recovery.controller.malformed'), _display)
        index = row.get("index")
        if (
            not isinstance(index, int)
            or isinstance(index, bool)
            or index < 1
            or index in indexes
        ):
            return None, _diagnostics.record(owned_text('recovery.controller.index'), _display)
        indexes.add(index)
        if not isinstance(row.get("activated"), bool):
            return None, _diagnostics.record(owned_text('recovery.controller.activation', index=owned_capture(index)), _display)
        if not isinstance(row.get("log_path"), str) or not row["log_path"]:
            return None, _diagnostics.record(owned_text('recovery.controller.log', index=owned_capture(index)), _display)
        pid = row.get("pid")
        identity = row.get("birth_identity")
        process_group = row.get("process_group")
        if pid is None:
            if identity != {"state": "pending"} or process_group is not None:
                return None, _diagnostics.record(owned_text('recovery.controller.pending', index=owned_capture(index)), _display)
        elif not isinstance(pid, int) or isinstance(pid, bool) or pid < 1:
            return None, _diagnostics.record(owned_text('recovery.controller.pid', index=owned_capture(index)), _display)
        elif _identity_valid(identity, pid, windows=windows):
            if windows and process_group is not None:
                return None, _diagnostics.record(owned_text('recovery.identity.windows_group', pid=owned_capture(pid)), _display)
            if not windows and process_group != identity["process_group"]:
                return None, _diagnostics.record(owned_text('recovery.identity.group', pid=owned_capture(pid)), _display)
        elif not (
            isinstance(identity, dict)
            and identity.get("state") == "unavailable"
            and isinstance(identity.get("reason"), str)
            and bool(identity["reason"])
            and process_group is None
        ):
            return None, _diagnostics.record(owned_text('recovery.identity.birth', pid=owned_capture(pid)), _display)
        if pid is not None:
            if pid in pids:
                return None, _diagnostics.record(owned_text('recovery.identity.duplicate', pid=owned_capture(pid)), _display)
            pids.add(pid)
        validated.append(row)
    if indexes != set(range(1, len(controllers) + 1)):
        return None, _diagnostics.record(owned_text('recovery.controller.contiguous'), _display)
    return validated, None


def _absence_proof(payload: dict[str, Any], kind: str) -> dict[str, Any]:
    return {
        "kind": kind,
        "at": _timestamp(),
        "pids": _pids(payload),
        "process_groups": _groups(payload),
    }

__all__ = [
    "LaunchJournal",
    "RECOVERY_GLOB",
    "RECOVERY_KIND",
    "RECOVERY_SCHEMA",
    "RecoveryAdmissionError",
    "admission_lock",
    "admission_directories",
    "capture_posix_identity",
    "launch_id",
    "controller_evidence",
]
