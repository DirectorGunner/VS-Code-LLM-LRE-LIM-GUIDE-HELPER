"""Hub-style fleet exchange (W6/CP-4): star on the current main over control_http.

The private tailnet is the trust boundary — every transfer carries SHA-256 integrity checks against
ERRORS and nothing else (no envelopes, no keys, no signing on this surface). Three flows:

- EVENTS: a sibling pushes its coord_events to main (``POST /v1/events/append``) and pulls the
  canonical ledger back (``GET /v1/events``); both directions dedupe by ``source_event_id`` so
  replay is idempotent. The pull cursor persists in kaizen.db settings (never exchanged).
- SUBMISSIONS: a user-named manifest (SHA-256 for every file AND the manifest itself) followed by
  the files, staged on main under ``AI/work/<run-id>/fleet_submission/`` for the main user's
  approval; nothing touches the working tree here.
- APPLY lives in the D10 handler (main's user decision: copy-over or model evaluation).

Receiver functions run inside main's daemon (the ControlService calls them); client functions run
on the sibling. Both live here so the exchange is unit-testable without HTTP.
"""

from __future__ import annotations

import base64
import hashlib
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

from ..denials import KaizenDenied
from ..test_data_store import TestDataError, allocate_tracked_work_directory, validate_run_id

_CHUNK_RAW_BYTES = 512 * 1024  # base64 + JSON framing stays under the 1 MiB control_http body cap
_EVENT_BATCH = 200
_NAME_PART = re.compile(r"[^A-Za-z0-9._-]+")
_HTTP_TIMEOUT = 30.0
_SUBMISSION_SUBJECT = "fleet_submission"


def _clean_part(text: str, fallback: str) -> str:
    cleaned = _NAME_PART.sub("-", (text or "").strip()).strip("-.")
    return cleaned[:60] or fallback


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def manifest_sha256(manifest: dict[str, Any]) -> str:
    """The manifest's own integrity hash over its canonical JSON, excluding the hash field."""
    core = {k: v for k, v in manifest.items() if k != "manifest_sha256"}
    return _sha256(json.dumps(core, ensure_ascii=True, sort_keys=True).encode("utf-8"))


def http_json(base_url: str, method: str, path: str, payload: dict[str, Any] | None = None,
              *, timeout: float = _HTTP_TIMEOUT) -> dict[str, Any]:
    """One JSON request to the hub's control_http; non-2xx with a JSON body returns that body."""
    request = urllib.request.Request(
        base_url.rstrip("/") + path,
        data=None if payload is None else json.dumps(payload, ensure_ascii=True).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method=method,
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as error:
        body = error.read().decode("utf-8", "replace")
        try:
            return json.loads(body)
        except ValueError:
            raise KaizenDenied(
                "DENIED_HUB_HTTP",
                {"status": error.code, "path": path, "body": body[:300],
                 "required_action": "check the hub daemon and KAIZEN_CONTROL_BIND on main"},
                exit_code=1,
            ) from error


# --- events exchange (sibling side) ---------------------------------------------------------------

def push_events(store: Any, base_url: str) -> dict[str, Any]:
    """Push this node's local coord_events to main; source_event_id makes replay idempotent."""
    events = store.coord_events()
    appended = deduped = 0
    for start in range(0, len(events), _EVENT_BATCH):
        batch = events[start:start + _EVENT_BATCH]
        result = http_json(base_url, "POST", "/v1/events/append", {"events": batch})
        if result.get("status") != "OK":
            return result
        appended += int(result.get("appended") or 0)
        deduped += int(result.get("deduped") or 0)
    return {"status": "OK", "pushed": len(events), "appended": appended, "deduped": deduped}


def pull_events(store: Any, base_url: str) -> dict[str, Any]:
    """Pull the canonical ledger from main since the persisted cursor and ingest it locally.

    After ingestion the store is flagged hub-attached for one reduce pass, arming the M10b
    epoch-regression refusal — a rewound main surfaces DENIED_EPOCH_REGRESSION right here."""
    from .. import db
    from . import identity

    key = f"fleet_hub_cursor_{identity.project_id()['project_id']}"
    cursor = db.get_setting(key) or ""
    ingested = deduped = 0
    while True:
        result = http_json(base_url, "GET", f"/v1/events?since={urllib.parse.quote(cursor)}&limit=500")
        if result.get("status") != "OK":
            return result
        events = result.get("events") or []
        if not events:
            break
        outcome = ingest_events(store, events)
        ingested += outcome["appended"]
        deduped += outcome["deduped"]
        cursor = str(result.get("cursor") or cursor)
    db.set_setting(key, cursor)
    store.hub_attached = True
    try:
        reduced = store.pull_and_reduce()
    finally:
        store.hub_attached = False
    return {"status": "OK", "ingested": ingested, "deduped": deduped, "cursor": cursor,
            "max_epoch": reduced["digest"]["max_epoch"]}


def ingest_events(store: Any, events: list[dict[str, Any]]) -> dict[str, Any]:
    """Insert foreign ledger rows VERBATIM (attribution-preserving; PK replay is idempotent)."""
    return store.ingest_foreign_events(events)


# --- submissions (sibling side) -------------------------------------------------------------------

def build_manifest(repo_root: Path, name: str, machine: str, paths: list[str],
                   deletes: list[str], reasoning: str) -> dict[str, Any]:
    """A user-named manifest with SHA-256 for every file and for itself. Paths are repo-relative.

    Every declared path -- files and deletes alike -- passes the shared classifier before anything
    is read or hashed, so a malformed or non-transferable path (notably git metadata) is refused on
    the sending machine rather than travelling to main to be refused there."""
    for rel in sorted(dict.fromkeys(list(paths) + list(deletes))):
        if not safe_relative_path(rel):
            raise KaizenDenied("DENIED_SUBMISSION_PATH", {"path": rel,
                               "required_action": "submit repo-relative paths with no parent segment, "
                                                  "absolute root, drive letter, or .git component"},
                               exit_code=2)
    files = []
    for rel in sorted(dict.fromkeys(paths)):
        source = (repo_root / rel).resolve()
        if repo_root.resolve() not in source.parents and source != repo_root.resolve():
            raise KaizenDenied("DENIED_SUBMISSION_PATH", {"path": rel,
                               "required_action": "submit repo-relative paths only"}, exit_code=2)
        if not source.is_file():
            raise KaizenDenied("DENIED_SUBMISSION_MISSING", {"path": rel,
                               "required_action": "every submitted path must exist"}, exit_code=2)
        data = source.read_bytes()
        files.append({"path": rel.replace("\\", "/"), "sha256": _sha256(data), "bytes": len(data)})
    manifest = {
        "name": _clean_part(name, "submission"),
        "machine": _clean_part(machine, "node"),
        "created_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "reasoning": reasoning,
        "files": files,
        "deletes": sorted(dict.fromkeys(p.replace("\\", "/") for p in deletes)),
    }
    manifest["manifest_sha256"] = manifest_sha256(manifest)
    return manifest


def send_submission(base_url: str, repo_root: Path, manifest: dict[str, Any]) -> dict[str, Any]:
    """Manifest first, then every file in chunks, then the verifying completion call."""
    opened = http_json(base_url, "POST", "/v1/submission/manifest", {"manifest": manifest})
    if opened.get("status") != "OK":
        return opened
    submission_id = str(opened["submission_id"])
    for entry in manifest["files"]:
        data = (repo_root / entry["path"]).read_bytes()
        for index, start in enumerate(range(0, len(data), _CHUNK_RAW_BYTES)):
            chunk = data[start:start + _CHUNK_RAW_BYTES]
            result = http_json(base_url, "POST", "/v1/submission/chunk", {
                "submission_id": submission_id, "path": entry["path"], "index": index,
                "data_b64": base64.b64encode(chunk).decode("ascii"), "chunk_sha256": _sha256(chunk),
            })
            if result.get("status") != "OK":
                return result
        if not data:
            result = http_json(base_url, "POST", "/v1/submission/chunk", {
                "submission_id": submission_id, "path": entry["path"], "index": 0,
                "data_b64": "", "chunk_sha256": _sha256(b""),
            })
            if result.get("status") != "OK":
                return result
    completed = http_json(base_url, "POST", "/v1/submission/complete", {"submission_id": submission_id})
    completed.setdefault("submission_id", submission_id)
    return completed


# --- submissions (main side; called by the ControlService inside the daemon) ----------------------

def staging_root(repo_root: Path) -> Path:
    return repo_root / "AI" / "work"


def safe_relative_path(path: Any) -> bool:
    """True when a submitted path is a plain repo-relative POSIX path.

    Staging writes land at ``<staged>/files/<declared path>``, so a declared path carrying ``..``
    segments, an absolute root, or a drive letter would write OUTSIDE the staging directory. The
    CP-4 threat model is errors rather than adversaries, and a buggy sender emitting a malformed
    path is exactly such an error -- refuse it at the gate instead of scribbling across the tree.

    Git metadata is never transferable content, so any path with a ``.git`` component is refused
    here: this one classifier gates the sender's manifest build, the receiver's manifest check, and
    the chunk writer, so such a path can be neither sent nor staged."""
    text = str(path or "").replace("\\", "/")
    if not text or text.startswith("/") or ":" in text:
        return False
    parts = [part for part in text.split("/") if part]
    if not parts or any(part == ".." for part in parts):
        return False
    return not any(part.casefold() == ".git" for part in parts)


def receive_manifest(repo_root: Path, manifest: Any) -> dict[str, Any]:
    """Validate one manifest, then allocate its retained ordinary-work staging directory."""
    if not isinstance(manifest, dict) or not isinstance(manifest.get("files"), list):
        return {"status": "DENIED", "code": "DENIED_SUBMISSION_MANIFEST",
                "required_action": "send {manifest: {name, machine, files[], deletes[], manifest_sha256}}"}
    if manifest_sha256(manifest) != manifest.get("manifest_sha256"):
        return {"status": "DENIED", "code": "DENIED_SUBMISSION_MANIFEST_HASH",
                "required_action": "recompute manifest_sha256 over the canonical manifest JSON"}
    unsafe = [
        str(entry.get("path") if isinstance(entry, dict) else entry)
        for entry in list(manifest["files"]) + list(manifest.get("deletes") or [])
        if not safe_relative_path(entry.get("path") if isinstance(entry, dict) else entry)
    ]
    if unsafe:
        return {"status": "DENIED", "code": "DENIED_SUBMISSION_PATH", "paths": unsafe[:5],
                "required_action": "every submitted path must be repo-relative with no '..' segments, "
                                   "leading slash, or drive letter"}
    allocation = allocate_tracked_work_directory(
        work_root=staging_root(repo_root),
        subject=_SUBMISSION_SUBJECT,
    )
    target = Path(str(allocation["path"]))
    (target / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=True, sort_keys=True, indent=2), encoding="utf-8")
    return {"status": "OK", "submission_id": allocation["run_id"]}


def receive_chunk(repo_root: Path, body: dict[str, Any]) -> dict[str, Any]:
    """Append one verified chunk to the staged copy of one submitted file."""
    staged = _staged_dir(repo_root, str(body.get("submission_id") or ""))
    if isinstance(staged, dict):
        return staged
    entry = _manifest_entry(staged, str(body.get("path") or ""))
    if isinstance(entry, dict) and entry.get("status") == "DENIED":
        return entry
    try:
        data = base64.b64decode(str(body.get("data_b64") or "").encode("ascii"), validate=True)
    except Exception:
        return {"status": "DENIED", "code": "DENIED_SUBMISSION_CHUNK",
                "required_action": "data_b64 must be valid base64"}
    if _sha256(data) != body.get("chunk_sha256"):
        return {"status": "DENIED", "code": "DENIED_SUBMISSION_CHUNK_HASH",
                "path": body.get("path"), "index": body.get("index"),
                "required_action": "resend the chunk; its bytes did not match chunk_sha256"}
    # Defense in depth: the manifest gate already refuses unsafe paths, but a staged manifest written
    # by an older build could carry one, so containment is re-proven against the resolved directory
    # immediately before the write rather than trusted from the declaration.
    files_root = (staged / "files").resolve()
    destination = staged / "files" / entry["path"]
    if not safe_relative_path(entry["path"]) or files_root not in destination.resolve().parents:
        return {"status": "DENIED", "code": "DENIED_SUBMISSION_PATH", "path": entry["path"],
                "required_action": "every submitted path must stay inside the submission's files/ directory"}
    destination.parent.mkdir(parents=True, exist_ok=True)
    mode = "ab" if int(body.get("index") or 0) > 0 else "wb"
    with destination.open(mode) as stream:
        stream.write(data)
    return {"status": "OK", "path": entry["path"], "bytes": destination.stat().st_size}


def complete_submission(repo_root: Path, submission_id: str) -> dict[str, Any]:
    """Verify every staged file against the manifest hashes; the verdict is the integrity gate."""
    staged = _staged_dir(repo_root, submission_id)
    if isinstance(staged, dict):
        return staged
    manifest = json.loads((staged / "manifest.json").read_text(encoding="utf-8"))
    failures: list[dict[str, Any]] = []
    for entry in manifest["files"]:
        candidate = staged / "files" / entry["path"]
        if not candidate.is_file():
            failures.append({"path": entry["path"], "reason": "missing"})
            continue
        data = candidate.read_bytes()
        if len(data) != int(entry["bytes"]) or _sha256(data) != entry["sha256"]:
            failures.append({"path": entry["path"], "reason": "hash-mismatch"})
    if failures:
        return {"status": "DENIED", "code": "DENIED_SUBMISSION_INCOMPLETE", "failures": failures,
                "required_action": "resend the failed files; nothing was applied"}
    return {"status": "OK", "submission_id": staged.parent.name, "files": len(manifest["files"]),
            "deletes": len(manifest.get("deletes") or []), "staged_at": str(staged)}


def submission_status(repo_root: Path) -> dict[str, Any]:
    """List staged submissions on THIS machine (manifest presence + verification verdict each)."""
    rows: list[dict[str, Any]] = []
    root = staging_root(repo_root)
    for manifest_path in sorted(root.glob(f"*/{_SUBMISSION_SUBJECT}/manifest.json")):
        staged = manifest_path.parent
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (ValueError, OSError):
            rows.append({"submission_id": staged.parent.name, "verified": False, "reason": "manifest-unreadable"})
            continue
        submission_id = staged.parent.name
        verdict = complete_submission(repo_root, submission_id)
        rows.append({
            "submission_id": submission_id,
            "name": manifest.get("name"),
            "machine": manifest.get("machine"),
            "created_at": manifest.get("created_at"),
            "files": len(manifest.get("files") or []),
            "deletes": len(manifest.get("deletes") or []),
            "verified": verdict.get("status") == "OK",
        })
    return {"status": "OK", "submissions": rows, "count": len(rows)}


def apply_submission(store: Any, repo_root: Path, submission_id: str, mode: str = "stage") -> dict[str, Any]:
    """Approve a verified staged submission. This NEVER touches the working tree.

    A sibling machine never writes to main at all: it submits a manifest, main decides, and main
    itself is the only writer -- streaming the approved bytes to exactly one destination, the
    staging folder under AI/work/. That folder is a staging area, not a final destination, so no
    file is copied out of it onto a repository path and no declared delete is executed here. The
    manifest's operations are a description for the reader, not instructions this channel runs.
    Turning staged content into repository changes is a separate SAVMI process the user drives on
    main, after staging. The channel is transport plus gate, never a VCS."""
    if mode == "copy":
        return {"status": "DENIED", "code": "DENIED_HUB_APPLY_MODE", "mode": mode,
                "required_action": "the exchange never writes into the working tree; approve the "
                                   "submission and implement from AI/work/ as a SAVMI process on main"}
    verdict = complete_submission(repo_root, submission_id)
    if verdict.get("status") != "OK":
        return verdict
    staged = _submission_directory(repo_root, submission_id)
    if staged is None:
        return {"status": "DENIED", "code": "DENIED_SUBMISSION_UNKNOWN", "submission_id": submission_id,
                "required_action": "open the submission with /v1/submission/manifest first"}
    manifest = json.loads((staged / "manifest.json").read_text(encoding="utf-8"))
    store.append_coord_event(
        "submission", "approved",
        summary=f"Submission approved and staged for implementation: {submission_id}.",
        payload={"submission_id": submission_id, "mode": "stage",
                 "files": len(manifest.get("files") or []),
                 "declared_deletes": len(manifest.get("deletes") or [])},
    )
    return {"status": "OK", "mode": "stage", "submission_id": submission_id,
            "staged_at": str(staged),
            "files": len(manifest.get("files") or []),
            "declared_deletes": len(manifest.get("deletes") or []),
            "required_action": "implement from the staged folder as a SAVMI process on main; "
                               "the exchange itself writes nothing outside AI/work/"}


def _staged_dir(repo_root: Path, submission_id: str) -> Path | dict[str, Any]:
    staged = _submission_directory(repo_root, submission_id)
    if staged is None or not (staged / "manifest.json").is_file():
        return {"status": "DENIED", "code": "DENIED_SUBMISSION_UNKNOWN", "submission_id": submission_id,
                "required_action": "open the submission with /v1/submission/manifest first"}
    return staged


def _submission_directory(repo_root: Path, submission_id: str) -> Path | None:
    try:
        run_id = validate_run_id(submission_id)
    except TestDataError:
        return None
    return staging_root(repo_root) / run_id / _SUBMISSION_SUBJECT


def _manifest_entry(staged: Path, path: str) -> dict[str, Any]:
    manifest = json.loads((staged / "manifest.json").read_text(encoding="utf-8"))
    normalized = path.replace("\\", "/")
    for entry in manifest["files"]:
        if entry["path"] == normalized:
            return entry
    return {"status": "DENIED", "code": "DENIED_SUBMISSION_PATH_UNKNOWN", "path": path,
            "required_action": "chunks may only target paths declared in the manifest"}
