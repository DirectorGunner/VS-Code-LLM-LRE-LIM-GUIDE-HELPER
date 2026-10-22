"""Recover launch-owned evidence that a child refused before entering campaign work.

A child that refused printed one bound record to its console: the launch service's startup refusal, or the join
loop's end record flagged as written before the controller was created. A child that joined the campaign database
instead is adopted through its controller row.
"""

from __future__ import annotations

from kaizen_components.paths import shown_path
from kaizen_components.message_display import text as owned_text
from . import launcher_diagnostics as _diagnostics

import hashlib
from pathlib import Path
import re
from typing import Any, Callable

from ..monitor.controller_publication_guard import held_directory_guard
from .launcher_binding import matches
from .launcher_history import _decode, _read
from .launcher_process import _descendants, _identity_valid, _utc_time

MAX_CONSOLE_BYTES = 16 * 1024
_LAUNCH_ID = re.compile(r"[0-9]{8}T[0-9]{6}-[0-9a-f]{32}")
_TOKEN = re.compile(r"[0-9a-f]{32}")
_REQUIRED_ACTION = (
    "required_action: inspect recovery_findings for the exact journal, PIDs and missing ownership evidence; "
    "do not delete the journal or repeat launches blindly. Valid retained handoffs reconcile "
    "automatically on launch; --dry_run checks the same evidence without changing it"
)


def _eligible(directory: Path, payload: dict[str, Any]) -> bool:
    identifier = payload.get("launch_id")
    rows = payload.get("controllers")
    created, complete = _utc_time(payload.get("created_at")), _utc_time(payload.get("launch_complete_at"))
    if (payload.get("schema") != "reprose-launcher-recovery/v4"
            or payload.get("kind") != "reprose-launcher-recovery"
            or payload.get("platform") != "windows"
            or not isinstance(identifier, str) or not _LAUNCH_ID.fullmatch(identifier)
            or created is None or complete is None or complete < created
            or not isinstance(rows, list) or not 1 <= len(rows) <= 64
            or directory.name != "controllers" or directory.parent.name != "process"
            or not directory.is_absolute()):
        return False
    tokens, pids = set(), set()
    for index, row in enumerate(rows, 1):
        if not isinstance(row, dict):
            return False
        token, pid = row.get("launch_token"), row.get("pid")
        if (type(row.get("index")) is not int or row["index"] != index
                or row.get("activated") is not True or row.get("process_group") is not None
                or not isinstance(token, str) or not _TOKEN.fullmatch(token)
                or not _identity_valid(row.get("birth_identity"), pid, windows=True)
                or row.get("log_path") != str(directory / f"controller-{identifier}-{index}.log")
                or token in tokens or pid in pids):
            return False
        tokens.add(token)
        pids.add(pid)
    return True


def _refusal(directory: Path, payload: dict[str, Any], row: dict[str, Any], raw: bytes) -> dict | None:
    """Accept a whole launch-owned console, never an incidental error substring."""
    lines = raw.decode("utf-8").splitlines()
    if len(lines) == 2 and lines[1] == _REQUIRED_ACTION:
        path = directory / f"launcher-recovery-{payload['launch_id']}.json"
        pids = ",".join(str(pid) for pid in sorted(item["pid"] for item in payload["controllers"]))
        prefix = f"DENIED_ENGINE_LAUNCH: launcher admission refused by unresolved recovery: {shown_path(path)} (pids: {pids}; "
        reasons = {f"pid {item['pid']} {reason})" for item in payload["controllers"]
                   for reason in ("is active", "was activated; Windows containment absence is unproven")}
        if lines[0] in {prefix + reason for reason in reasons}:
            return {"kind": "self-admission-refused"}
    if not 1 <= len(lines) <= 3 or not lines[0].startswith("{"):
        return None
    event = _decode(lines[0].encode("utf-8"))
    if not isinstance(event, dict):
        return None
    service_refusal = (event.get("event") == "controller-startup-refused"
                       and event.get("before_cooperative_join") is True
                       and isinstance(event.get("error_type"), str) and bool(event["error_type"])
                       and isinstance(event.get("message"), str))
    # A join loop that stopped before it created its controller flags its end record, and claimed no file.
    claimed = event.get("files_claimed", 0)
    bootstrap_refusal = (event.get("event") == "controller-end"
                         and event.get("before_controller_creation") is True
                         and type(claimed) is int and claimed == 0)
    if not service_refusal and not bootstrap_refusal:
        return None
    binding = event.get("launcher_binding")
    identity = binding.get("controller_identity") if isinstance(binding, dict) else None
    if not matches(binding, payload["launch_id"], row, identity):
        return None
    assert isinstance(identity, dict)  # matches accepted only a dict identity
    if len(lines) != 1 and (len(lines) != 3 or not lines[1].startswith("DENIED_")
                            or not lines[2].startswith("required_action: ")):
        return None
    return {"kind": "bound-startup-refused", "controller_identity": identity}


def _exited(value: Any) -> bool:
    return isinstance(value, dict) and value.get("state") == "unavailable" and value.get("reason") == "exited"


def refusal_proof_problem(
    directory: Path, payload: dict[str, Any], evidence: Any, *, controllers: list[dict] | None = None,
    _display=None,
) -> str | None:
    """Validate saved refusal evidence without reinterpreting a later process snapshot."""
    selected = payload.get("controllers") if controllers is None else controllers
    if (not _eligible(directory, payload) or not isinstance(evidence, list)
            or not isinstance(selected, list) or len(evidence) != len(selected)
            or any(row not in payload["controllers"] for row in selected)):
        return _diagnostics.record(owned_text('recovery.refusal.inventory'), _display)
    try:
        for row, item in zip(selected, evidence):
            if not isinstance(item, dict):
                return _diagnostics.record(owned_text('recovery.refusal.evidence'), _display)
            raw = item.get("console", "").encode("utf-8")
            parsed = _refusal(directory, payload, row, raw)
            if (not raw or len(raw) > MAX_CONSOLE_BYTES or parsed is None
                    or type(item.get("index")) is not int or item["index"] != row["index"]
                    or item.get("pid") != row["pid"] or item.get("log_path") != row["log_path"]
                    or item.get("log_sha256") != hashlib.sha256(raw).hexdigest()
                    or item.get("refusal") != parsed or not _exited(item.get("root_observation"))
                    or item.get("process_table_absent") is not True):
                return _diagnostics.record(owned_text('recovery.refusal.binding'), _display)
            if parsed["kind"] == "bound-startup-refused" and not _exited(item.get("controller_observation")):
                return _diagnostics.record(owned_text('recovery.refusal.absence'), _display)
        return None
    except (ValueError, TypeError, AttributeError, UnicodeError):
        return _diagnostics.record(owned_text('recovery.refusal.console'), _display)


def startup_refusals(
    directory: Path, payload: dict[str, Any], *,
    capture_identity: Callable[[int], dict[str, Any]],
    read_table: Callable[[], dict[int, tuple[int, str]]],
    controllers: list[dict] | None = None,
) -> list[dict[str, Any]] | None:
    """Prove no campaign work began, together with native exit and current tree absence."""
    if not _eligible(directory, payload):
        return None
    try:
        evidence, seen = [], set()
        selected = payload["controllers"] if controllers is None else controllers
        if not selected or any(row not in payload["controllers"] for row in selected):
            return None
        with held_directory_guard(directory, ()) as guard:
            for row in selected:
                raw, file_id = _read(guard, Path(row["log_path"]).name, MAX_CONSOLE_BYTES)
                parsed = _refusal(directory, payload, row, raw)
                if file_id in seen or parsed is None:
                    return None
                seen.add(file_id)
                item = {"index": row["index"], "pid": row["pid"], "log_path": row["log_path"],
                        "log_sha256": hashlib.sha256(raw).hexdigest(), "console": raw.decode("utf-8"),
                        "refusal": parsed, "root_observation": capture_identity(row["pid"])}
                if not _exited(item["root_observation"]):
                    return None
                if parsed["kind"] == "bound-startup-refused":
                    item["controller_observation"] = capture_identity(parsed["controller_identity"]["pid"])
                    if not _exited(item["controller_observation"]):
                        return None
                evidence.append(item)
        table = read_table()
        if not isinstance(table, dict) or not table:
            return None
        for item in evidence:
            pids = [item["pid"]]
            if item["refusal"]["kind"] == "bound-startup-refused":
                pids.append(item["refusal"]["controller_identity"]["pid"])
            if any(pid in table or _descendants(table, pid) for pid in pids):
                return None
            item["process_table_absent"] = True
        return evidence if refusal_proof_problem(directory, payload, evidence, controllers=selected) is None else None
    except (OSError, ValueError, TypeError, UnicodeError):
        return None
