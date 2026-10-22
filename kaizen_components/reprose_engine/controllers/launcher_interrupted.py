"""Settle an incomplete launch that never crossed its flushed startup boundary.

This is a bounded startup proof, not generic Windows descendant containment. The
launcher command prints controller-start synchronously before controller creation;
intact empty launch-owned consoles therefore exclude campaign/provider work. As a
contradiction check, no controller row of the campaign database and no provider
call archive of the campaign may belong to the launch.
"""

from __future__ import annotations

from kaizen_components.paths import shown_error
from kaizen_components.message_display import text as owned_text
from . import launcher_diagnostics as _diagnostics

import hashlib
from contextlib import ExitStack, contextmanager
from pathlib import Path, PureWindowsPath
import re
from typing import Any, Callable

from .. import campaign_layout
from ..database import controllers as controller_rows
from ..monitor.controller_publication_guard import held_directory_guard
from .launcher_history import _decode, _filetime, _read
from .launcher_process import _descendants, _identity_valid, _utc_time

PROOF_KIND = "interrupted-startup-settled"
STARTUP_BOUNDARY = "controller-start-console-flushed-before-controller-creation/v1"
MAX_FILES = 4096
MAX_FILE_BYTES = 8 * 1024 * 1024
MAX_TOTAL_BYTES = 64 * 1024 * 1024
_IDENTIFIER = re.compile(r"[0-9]{8}T[0-9]{6}-[0-9a-f]{32}")
_TOKEN = re.compile(r"[0-9a-f]{32}")
_EMPTY_SHA256 = hashlib.sha256(b"").hexdigest()
_FILETIME_UNIX_NS = 11644473600000000000
_ROW_KEYS = {"index", "pid", "activated", "birth_identity", "process_group", "launch_token", "log_path"}
# The provider call archives under the campaign's work folder; the campaign database holds everything else.
_SURFACES = (("sessions", "claude_code"), ("sessions", "codex"))
_ARCHIVE_SUFFIX = ".json"
# Keys whose text names a controller process, such as "codex-201" or the worker holder "codex-201/0".
_CONTROLLER_KEYS = ("owner", "owner_id", "controller_id", "holder", "task_id")


def _eligible(root: Path, record: Any, *, _display=None) -> str | None:
    if not root.is_absolute() or ".." in root.parts:
        return _diagnostics.record(owned_text('recovery.interrupted.path'), _display)
    if (not isinstance(record, dict) or record.get("schema") != "reprose-launcher-recovery/v4"
            or record.get("kind") != "reprose-launcher-recovery" or record.get("platform") != "windows"
            or "launch_complete_at" in record or "launch_contract" in record
            or record.get("status") not in {"unresolved", "absence-proven"}):
        return _diagnostics.record(owned_text('recovery.interrupted.launch'), _display)
    identifier, rows = record.get("launch_id"), record.get("controllers")
    created = _utc_time(record.get("created_at"))
    creator = record.get("creator")
    if (not isinstance(identifier, str) or not _IDENTIFIER.fullmatch(identifier) or created is None
            or not isinstance(creator, dict) or not _identity_valid(creator, creator.get("pid"), windows=True)
            or not isinstance(rows, list) or not 1 <= len(rows) <= 64):
        return _diagnostics.record(owned_text('recovery.interrupted.identity'), _display)
    pids, tokens = {creator["pid"]}, set()
    for index, row in enumerate(rows, 1):
        if not isinstance(row, dict) or set(row) != _ROW_KEYS:
            return _diagnostics.record(owned_text('recovery.interrupted.controller'), _display)
        pid, token, identity = row.get("pid"), row.get("launch_token"), row.get("birth_identity")
        expected = root / "process" / "controllers" / f"controller-{identifier}-{index}.log"
        if (type(row.get("index")) is not int or row["index"] != index or type(row.get("activated")) is not bool
                or row.get("process_group") is not None
                or not isinstance(token, str) or not _TOKEN.fullmatch(token) or token in tokens
                or not _identity_valid(identity, pid, windows=True) or pid in pids
                or row.get("log_path") != str(expected)
                or PureWindowsPath(identity["image_path"]).name.lower() not in {"python.exe", "pythonw.exe"}
                or identity["creation_time_100ns"] < max(creator["creation_time_100ns"], _filetime(created))):
            return _diagnostics.record(owned_text('recovery.interrupted.ownership'), _display)
        pids.add(pid)
        tokens.add(token)
    return None


def _exited(value: Any) -> bool:
    return isinstance(value, dict) and value.get("state") == "unavailable" and value.get("reason") == "exited"


def _table_problem(table: Any, pids: list[int]) -> str | None:
    if not isinstance(table, dict) or not table:
        return "interrupted startup process table is empty or unavailable"
    for pid, entry in table.items():
        if (type(pid) is not int or pid < 0 or not isinstance(entry, (tuple, list)) or len(entry) != 2
                or type(entry[0]) is not int or entry[0] < 0 or not isinstance(entry[1], str)):
            return "interrupted startup process table is malformed"
    for pid in pids:
        if pid in table or _descendants(table, pid):
            return f"interrupted startup pid {pid} or descendants remain"
    return None


def _matches_runtime(value: Any, record: dict) -> bool:
    tokens = {row["launch_token"] for row in record["controllers"]}
    pids = {row["pid"] for row in record["controllers"]}
    pending, visited = [value], 0
    while pending:
        node = pending.pop()
        visited += 1
        if visited > 100000:
            raise ValueError("runtime evidence nesting exceeds its bound")
        if isinstance(node, list):
            pending.extend(node)
        elif isinstance(node, dict):
            if node.get("launch_id") == record["launch_id"]:
                return True
            if any(isinstance(node.get(key), str) and node[key] in tokens for key in ("launch_token", "token")):
                return True
            for key in _CONTROLLER_KEYS:
                owner = node.get(key)
                if isinstance(owner, str) and any(re.search(rf"(?:^|[-:]){pid}(?:$|[:/])", owner) for pid in pids):
                    return True
            pending.extend(item for item in node.values() if isinstance(item, (dict, list)))
    return False


@contextmanager
def _optional_directory(root: Path, parts: tuple[str, ...]):
    """Recognize an absent directory only while its existing parent remains guarded."""
    with ExitStack() as stack:
        guard = stack.enter_context(held_directory_guard(root, ()))
        for part in parts:
            try:
                info = guard.entry_stat(part)
            except FileNotFoundError:
                yield None
                return
            guard = stack.enter_context(guard.subdirectory(part, info))
        yield guard


def _controller_rows(root: Path, record: dict) -> int:
    """Refuse a controller row of the campaign that belongs to this launch, and return how many rows were checked.

    A row belongs to the launch when its process is a launched process, or when its launch binding names the launch
    or one of its tokens, which covers a controller a redirector started. Rows of every state count, since an ended
    controller still did work.
    """

    pids = {row["pid"] for row in record["controllers"]}
    rows = controller_rows.listing(campaign_layout.campaign_id(root))
    for row in rows:
        if row["pid"] in pids or _matches_runtime(row["launcher_binding"], record):
            raise ValueError(f"contradictory launch-owned controller row: {row['controller_id']}")
    return len(rows)


def _scan_runtime(root: Path, record: dict) -> dict:
    """Check explicit launch/controller correlations without treating peer work as this launch."""
    files, total, digest = 0, 0, hashlib.sha256()
    surfaces = []
    for parts in _SURFACES:
        surface = "/".join(parts)
        with _optional_directory(root, parts) as guard:
            if guard is None:
                surfaces.append({"path": surface, "state": "absent"})
            else:
                names, truncated = guard.scan_names(MAX_FILES)
                if truncated:
                    raise ValueError(f"runtime evidence inventory exceeds bound: {surface}")
                for name in sorted(names):
                    if not name.endswith(_ARCHIVE_SUFFIX):
                        continue
                    raw, _ = _read(guard, name, MAX_FILE_BYTES)
                    files, total = files + 1, total + len(raw)
                    if files > MAX_FILES or total > MAX_TOTAL_BYTES:
                        raise ValueError("runtime evidence exceeds its aggregate bound")
                    if _matches_runtime(_decode(raw), record):
                        raise ValueError(f"contradictory launch-owned runtime evidence: {surface}/{name}")
                    digest.update((surface + "/" + name + "\0").encode("utf-8"))
                    digest.update(hashlib.sha256(raw).digest())
                surfaces.append({"path": surface, "state": "checked"})
    return {"surfaces": surfaces, "files_checked": files, "bytes_checked": total,
            "inventory_sha256": digest.hexdigest(), "controllers_checked": _controller_rows(root, record),
            "matching_evidence": False}


def interrupted_proof_problem(campaign_root: Path, record: dict, proof: Any, *, _display=None) -> str | None:
    """Validate a saved startup observation without substituting later live state."""
    root = Path(campaign_root)
    problem = _diagnostics.relay(_display, _eligible, root, record)
    if problem:
        return problem
    if (not isinstance(proof, dict) or proof.get("kind") != PROOF_KIND
            or proof.get("startup_boundary") != STARTUP_BOUNDARY or proof.get("campaign_root") != str(root)
            or proof.get("launch_id") != record["launch_id"] or not _exited(proof.get("creator_observation"))
            or proof.get("creator_identity") != record["creator"] or proof.get("process_table_absent") is not True
            or type(proof.get("process_count")) is not int or proof["process_count"] < 1):
        return _diagnostics.record(owned_text('recovery.interrupted.proof_identity'), _display)
    evidence = proof.get("controllers")
    if not isinstance(evidence, list) or len(evidence) != len(record["controllers"]):
        return _diagnostics.record(owned_text('recovery.interrupted.inventory'), _display)
    seen = set()
    created = _utc_time(record["created_at"])
    assert created is not None  # _eligible accepted the record's creation time
    created_ns = _filetime(created) * 100 - _FILETIME_UNIX_NS
    for row, item in zip(record["controllers"], evidence):
        if not isinstance(item, dict):
            return _diagnostics.record(owned_text('recovery.interrupted.proof_controller'), _display)
        file_id = item.get("file_identity")
        if (not isinstance(file_id, list) or len(file_id) != 2 or any(type(value) is not int or value < 0 for value in file_id)
                or file_id[1] == 0 or tuple(file_id) in seen or type(item.get("index")) is not int
                or item["index"] != row["index"] or type(item.get("pid")) is not int
                or item["pid"] != row["pid"] or item.get("birth_identity") != row["birth_identity"]
                or item.get("log_path") != row["log_path"] or item.get("log_sha256") != _EMPTY_SHA256
                or type(item.get("log_bytes")) is not int or item["log_bytes"] != 0
                or not _exited(item.get("root_observation"))):
            return _diagnostics.record(owned_text('recovery.interrupted.empty_evidence'), _display)
        seen.add(tuple(file_id))
        birth_ns = row["birth_identity"]["creation_time_100ns"] * 100 - _FILETIME_UNIX_NS
        for key in ("log_created_ns", "log_modified_ns"):
            if type(item.get(key)) is not int or not created_ns - 1000000000 <= item[key] <= birth_ns + 1000000000:
                return _diagnostics.record(owned_text('recovery.interrupted.chronology'), _display)
    runtime = proof.get("runtime_check")
    if (not isinstance(runtime, dict) or runtime.get("matching_evidence") is not False
            or type(runtime.get("files_checked")) is not int or not 0 <= runtime["files_checked"] <= MAX_FILES
            or type(runtime.get("bytes_checked")) is not int or not 0 <= runtime["bytes_checked"] <= MAX_TOTAL_BYTES
            or type(runtime.get("controllers_checked")) is not int or runtime["controllers_checked"] < 0
            or not isinstance(runtime.get("inventory_sha256"), str)
            or re.fullmatch(r"[0-9a-f]{64}", runtime["inventory_sha256"]) is None
            or not isinstance(runtime.get("surfaces"), list)
            or [item.get("path") for item in runtime["surfaces"] if isinstance(item, dict)]
            != ["/".join(parts) for parts in _SURFACES]
            or any(item.get("state") not in {"checked", "absent"} for item in runtime["surfaces"])):
        return _diagnostics.record(owned_text('recovery.interrupted.contradiction'), _display)
    return None


def interrupted_startup_proof(
    campaign_root: Path, record: dict, *, capture_identity: Callable[[int], dict],
    process_table: Callable[[], dict],
) -> tuple[dict | None, str | None]:
    """Return strict no-startup-work evidence, or a diagnostic; never mutate campaign state."""
    root = Path(campaign_root)
    problem = _eligible(root, record)
    if problem:
        return None, problem
    try:
        creator = capture_identity(record["creator"]["pid"])
        if not _exited(creator):
            return None, "interrupted startup creator exit is unproven"
        items, seen = [], set()
        with held_directory_guard(root, ("process", "controllers")) as guard:
            for row in record["controllers"]:
                observation = capture_identity(row["pid"])
                if not _exited(observation):
                    return None, f"interrupted startup pid {row['pid']} exit is unproven"
                name = Path(row["log_path"]).name
                info = guard.entry_stat(name)
                raw, file_id = _read(guard, name, 0)
                if raw or file_id in seen:
                    return None, "interrupted startup logs are nonempty or share an identity"
                seen.add(file_id)
                items.append({"index": row["index"], "pid": row["pid"], "birth_identity": row["birth_identity"],
                              "root_observation": observation, "log_path": row["log_path"], "log_bytes": 0,
                              "log_sha256": _EMPTY_SHA256, "file_identity": list(file_id),
                              "log_created_ns": getattr(info, "st_birthtime_ns", info.st_ctime_ns),
                              "log_modified_ns": info.st_mtime_ns})
        table = process_table()
        pids = [record["creator"]["pid"], *(row["pid"] for row in record["controllers"])]
        problem = _table_problem(table, pids)
        if problem:
            return None, problem
        proof = {"kind": PROOF_KIND, "startup_boundary": STARTUP_BOUNDARY, "campaign_root": str(root),
                 "launch_id": record["launch_id"], "creator_identity": record["creator"],
                 "creator_observation": creator, "controllers": items, "process_table_absent": True,
                 "process_count": len(table), "runtime_check": _scan_runtime(root, record)}
        problem = interrupted_proof_problem(root, record, proof)
        return (None, problem) if problem else (proof, None)
    except Exception as exc:  # Evidence-reader failures cannot establish startup absence.
        return None, f"interrupted startup evidence unavailable: {type(exc).__name__}: {shown_error(exc)}"
