"""Two-phase removal of the pre-Q12 ``code-audit`` vector corpus.

The reset is deliberately not part of routine schema initialization. Callers first render
``inspect_legacy_reset`` to the owner, then pass its exact confirmation hash to
``reset_legacy_corpus``. Q11 inventory/history rows are snapshotted and compared around the
bounded reset; source inventory is never deleted.
"""

from __future__ import annotations

import hashlib
import json
import shutil
import time
from pathlib import Path
from typing import Any, Callable

from . import status_projection
from ..denials import KaizenDenied
from ..orchestration.children import pid_alive


LEGACY_CORPUS_ID = "code-audit"
CURRENT_CORPUS_ID = "code-vectors"
_SIDECAR_SUFFIXES = ("-wal", "-shm", "-journal")
_Q11_PRESERVED_TABLES = (
    "verification_code_inventory_state",
    "verification_code_directories",
    "verification_code_files",
    "verification_code_lines",
    "verification_code_file_location_history",
    "verification_code_file_history",
    "verification_code_audit_state",
    "verification_code_audit_runs",
    "verification_code_audit_findings",
    "verification_code_token_metrics",
    "verification_code_filename_reviews",
)
_LEGACY_VECTOR_VIEWS = (
    "verification_code_vector_build_status_view",
    "verification_code_vector_warning_view",
)
_LEGACY_VECTOR_TABLES = (
    "verification_code_file_vector_profiles",
    "verification_code_line_vector_profiles",
    "verification_code_file_vector_status",
    "verification_code_file_vectors_float32",
    "verification_code_line_vectors_float32",
    "verification_code_file_vectors_float64",
    "verification_code_line_vectors_float64",
    "verification_code_vector_build_control",
    "verification_code_vector_storage_calibration",
    "verification_code_vector_capacity_projection",
    "verification_code_reranker_profiles",
)


def _under(root: Path, target: Path) -> Path:
    root = root.resolve()
    target = target.resolve(strict=False)
    if target != root and root not in target.parents:
        raise KaizenDenied(
            "DENIED_Q12_LEGACY_RESET_PATH",
            {"path": str(target), "required_action": "repair the legacy corpus path before reset"},
            exit_code=2,
        )
    return target


def _runtime_artifacts(runtime_dir: Path) -> list[str]:
    if not runtime_dir.exists():
        return []
    if runtime_dir.is_symlink():
        raise KaizenDenied(
            "DENIED_Q12_LEGACY_RESET_PATH",
            {"path": str(runtime_dir), "required_action": "remove the runtime link manually"},
            exit_code=2,
        )
    artifacts: list[str] = []
    for path in sorted(runtime_dir.rglob("*"), key=lambda item: item.as_posix()):
        if path.is_symlink():
            raise KaizenDenied(
                "DENIED_Q12_LEGACY_RESET_PATH",
                {"path": str(path), "required_action": "remove the runtime link manually"},
                exit_code=2,
            )
        artifacts.append(str(path))
    return artifacts


def _pid(runtime_dir: Path, registry_pid: Any) -> int | None:
    pidfile = runtime_dir / "funnel.json"
    if pidfile.is_file():
        try:
            payload = json.loads(pidfile.read_text(encoding="utf-8"))
            return int(payload["pid"])
        except (KeyError, OSError, TypeError, ValueError, json.JSONDecodeError):
            pass
    try:
        return int(registry_pid) if registry_pid is not None else None
    except (TypeError, ValueError):
        return None


def _funnel_live(runtime_dir: Path, process_id: int | None) -> bool:
    """A live pid is not a live funnel: only a published identity plus that pid is (CLAUDE F-13).

    The funnel publishes and retires its identity file under a lifetime lock, so the file's presence
    is the owner's own claim. Without it a live pid means only that the OS reused the number, and
    treating that as a live funnel wedges the reset behind DENIED_Q12_LEGACY_FUNNEL_LIVE forever.
    """
    return bool((runtime_dir / "funnel.json").is_file() and process_id and pid_alive(process_id))


def _reset_hash(report: dict[str, Any]) -> str:
    body = {key: value for key, value in report.items() if key != "confirmation_sha256"}
    encoded = json.dumps(body, ensure_ascii=True, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(encoded).hexdigest()


def inspect_legacy_reset(conn: Any, repo_root: Path) -> dict[str, Any]:
    """Resolve the exact old row, files, runtime state, and confirmation hash without mutating."""

    row = conn.execute(
        "SELECT corpus_id,corpus_type,shard_path,model_identity,model_revision,index_state,"
        "funnel_pid,funnel_started_at,updated_at FROM vector_corpora WHERE corpus_id=?",
        (LEGACY_CORPUS_ID,),
    ).fetchone()
    vectors_root = _under(repo_root, repo_root / "AI" / "db" / "vectors")
    runtime_root = _under(repo_root, repo_root / "AI" / "runtime" / "orchestration" / "vector")
    runtime_dir = _under(runtime_root, runtime_root / LEGACY_CORPUS_ID)
    registry = None
    shard: Path | None = None
    if row is not None:
        keys = (
            "corpus_id", "corpus_type", "shard_path", "model_identity", "model_revision",
            "index_state", "funnel_pid", "funnel_started_at", "updated_at",
        )
        registry = dict(zip(keys, row, strict=True))
        raw_shard = Path(str(registry["shard_path"]))
        shard = _under(vectors_root, raw_shard if raw_shard.is_absolute() else repo_root / raw_shard)
    sidecars = [
        str(Path(str(shard) + suffix))
        for suffix in _SIDECAR_SUFFIXES
        if shard is not None and Path(str(shard) + suffix).exists()
    ]
    process_id = _pid(runtime_dir, registry["funnel_pid"] if registry else None)
    report: dict[str, Any] = {
        "legacy_corpus_id": LEGACY_CORPUS_ID,
        "replacement_corpus_id": CURRENT_CORPUS_ID,
        "registry_row": registry,
        "shard_file": str(shard) if shard is not None else None,
        "shard_exists": bool(shard and shard.is_file()),
        "sidecars": sidecars,
        "runtime_directory": str(runtime_dir),
        "runtime_artifacts": _runtime_artifacts(runtime_dir),
        "funnel_pid": process_id,
        "funnel_live": _funnel_live(runtime_dir, process_id),
    }
    report["confirmation_sha256"] = _reset_hash(report)
    return report


def _table_rows(conn: Any, table: str) -> tuple[tuple[Any, ...], ...] | None:
    exists = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
        (table,),
    ).fetchone()
    if exists is None:
        return None
    return tuple(tuple(row) for row in conn.execute(f"SELECT * FROM {table} ORDER BY rowid").fetchall())


def _q11_snapshot(conn: Any) -> dict[str, tuple[tuple[Any, ...], ...] | None]:
    return {table: _table_rows(conn, table) for table in _Q11_PRESERVED_TABLES}


def _wait_for_shutdown(runtime_dir: Path, process_id: int | None) -> None:
    """Wait for the funnel's own cleanup proof: the identity file it retires under its lifetime lock.

    The pid is deliberately not part of the condition. It is reported in the denial, but a pid the
    OS recycled to an unrelated process never dies, and waiting on it turned a completed shutdown
    into a permanent denial.
    """
    deadline = time.monotonic() + 10.0
    while time.monotonic() < deadline:
        if not (runtime_dir / "funnel.json").exists():
            return
        time.sleep(0.1)
    raise KaizenDenied(
        "DENIED_Q12_LEGACY_FUNNEL_LIVE",
        {
            "corpus_id": LEGACY_CORPUS_ID,
            "pid": process_id,
            "required_action": "stop the legacy funnel cleanly and rerun the same inspected reset",
        },
        exit_code=2,
    )


def reset_legacy_corpus(
    conn: Any,
    repo_root: Path,
    confirmation_sha256: str,
    *,
    shutdown: Callable[[str], bool] | None = None,
) -> dict[str, Any]:
    """Apply one exact inspected reset and prove Q11 inventory/history is unchanged."""

    report = inspect_legacy_reset(conn, repo_root)
    if confirmation_sha256 != report["confirmation_sha256"]:
        raise KaizenDenied(
            "DENIED_Q12_LEGACY_RESET_CONFIRMATION",
            {
                "expected_confirmation_sha256": report["confirmation_sha256"],
                "required_action": "inspect and report the exact legacy reset targets before retrying",
            },
            exit_code=2,
        )
    before = _q11_snapshot(conn)
    runtime_dir = Path(report["runtime_directory"])
    process_id = report["funnel_pid"]
    if report["funnel_live"]:
        if shutdown is None:
            from ..vector_store import shutdown as shutdown
        if not shutdown(LEGACY_CORPUS_ID):
            raise KaizenDenied(
                "DENIED_Q12_LEGACY_FUNNEL_LIVE",
                {
                    "corpus_id": LEGACY_CORPUS_ID,
                    "pid": process_id,
                    "required_action": "stop the legacy funnel cleanly before reset",
                },
                exit_code=2,
            )
        _wait_for_shutdown(runtime_dir, process_id)
    for view in _LEGACY_VECTOR_VIEWS:
        conn.execute(f"DROP VIEW IF EXISTS {view}")
    for table in _LEGACY_VECTOR_TABLES:
        conn.execute(f"DROP TABLE IF EXISTS {table}")
    conn.execute("DELETE FROM vector_corpora WHERE corpus_id=?", (LEGACY_CORPUS_ID,))
    if report["registry_row"] is not None:
        conn.execute(
            "INSERT OR IGNORE INTO vector_corpora "
            "(corpus_id,corpus_type,shard_path,index_state,updated_at) "
            "VALUES (?,?,?,'empty',?)",
            (
                CURRENT_CORPUS_ID,
                "code",
                "AI/db/vectors/code-vectors.db",
                report["registry_row"]["updated_at"],
            ),
        )
    # On the caller's OPEN transaction, so the projection change commits or rolls back with the
    # reset itself (task 7.1). The legacy corpus is gone, so its row is deleted rather than zeroed:
    # a row saying "idle, no warnings" would describe a corpus that no longer exists. The
    # replacement corpus is re-seeded at ``index_state='empty'``, which IS a rebuild requirement,
    # and recording it here is the only moment anything knows that as a fact rather than a guess.
    status_projection.clear(LEGACY_CORPUS_ID, conn=conn)
    status_projection.clear(CURRENT_CORPUS_ID, conn=conn)
    status_projection.flag_rebuild_required(CURRENT_CORPUS_ID, True, conn=conn)
    after = _q11_snapshot(conn)
    if after != before:
        raise RuntimeError("Q12 legacy reset changed Q11 inventory or history rows")
    removed: list[str] = []
    for raw in [report["shard_file"], *report["sidecars"]]:
        if not raw:
            continue
        path = Path(raw)
        if path.exists():
            path.unlink()
            removed.append(str(path))
    if runtime_dir.exists():
        shutil.rmtree(runtime_dir)
        removed.append(str(runtime_dir))
    verified = inspect_legacy_reset(conn, repo_root)
    if verified["registry_row"] is not None or verified["shard_exists"] or verified["runtime_artifacts"]:
        raise RuntimeError("Q12 legacy reset left old corpus state behind")
    return {
        "status": "OK",
        "legacy_corpus_id": LEGACY_CORPUS_ID,
        "replacement_corpus_id": CURRENT_CORPUS_ID,
        "removed": removed,
        "q11_tables_preserved": list(_Q11_PRESERVED_TABLES),
        "old_vector_data_recoverable": False,
    }


__all__ = ["inspect_legacy_reset", "reset_legacy_corpus"]
