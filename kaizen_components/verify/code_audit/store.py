"""Code audit run lifecycle and last-complete snapshot reads."""

from __future__ import annotations

from kaizen_components.json_text import json_text
from kaizen_components import message_display as display

from kaizen_components.language_text import command, flag, word
import json
import secrets
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Iterable

from kaizen_components.db import read_retry, write_tx
from kaizen_components.denials import KaizenDenied
from kaizen_components.verify.code_audit.checks import AuditFinding
from kaizen_components.verify.code_audit.tokens import TOKENIZER_SHA256


LEASE_STALE_AFTER = timedelta(minutes=5)
DEFAULT_FINDING_LIMIT = 100
MAX_FINDING_LIMIT = 500


@dataclass(frozen=True)
class AuditRun:
    run_id: str
    lease_token: str
    started_at: str


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _is_stale(raw: str, now: datetime) -> bool:
    try:
        heartbeat = datetime.fromisoformat(raw)
    except ValueError:
        return True
    if heartbeat.tzinfo is None:
        heartbeat = heartbeat.replace(tzinfo=timezone.utc)
    return now - heartbeat.astimezone(timezone.utc) > LEASE_STALE_AFTER


def begin_run(scope: dict[str, object], *, now_text: str | None = None) -> AuditRun:
    """Acquire the singleton audit lease, recovering a stale run deterministically."""

    timestamp = now_text or _now()
    now = datetime.fromisoformat(timestamp)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    run = AuditRun(uuid.uuid4().hex, secrets.token_hex(24), timestamp)

    def operation(conn: Any, _attempt: int) -> AuditRun:
        conn.execute(
            "INSERT OR IGNORE INTO verification_code_audit_state (state_id) VALUES (1)"
        )
        active = conn.execute(
            "SELECT active_run_id,lease_token,heartbeat_at "
            "FROM verification_code_audit_state WHERE state_id=1"
        ).fetchone()
        if active and active[0] is not None:
            if not _is_stale(str(active[2]), now):
                raise KaizenDenied(
                    "DENIED_CODE_AUDIT_ACTIVE",
                    {
                        "active_run_id": str(active[0]),
                        "heartbeat_at": str(active[2]),
                        "required_action": word('operation.verify.audit.active'),
                    },
                    exit_code=2,
                )
            conn.execute(
                "UPDATE verification_code_audit_runs "
                "SET state='interrupted',completed_at=?,failure_code='STALE_LEASE',"
                "failure_message='audit lease heartbeat expired' "
                "WHERE run_id=? AND state='running'",
                (timestamp, str(active[0])),
            )
        conn.execute(
            "INSERT INTO verification_code_audit_runs "
            "(run_id,state,lease_token,scope_json,started_at,heartbeat_at) "
            "VALUES (?,'running',?,?,?,?)",
            (
                run.run_id,
                run.lease_token,
                json_text(scope, sort_keys=True, separators=(",", ":")),
                timestamp,
                timestamp,
            ),
        )
        conn.execute(
            "UPDATE verification_code_audit_state "
            "SET active_run_id=?,lease_token=?,heartbeat_at=? WHERE state_id=1",
            (run.run_id, run.lease_token, timestamp),
        )
        return run

    return write_tx(operation)


def heartbeat(run: AuditRun, *, files_total: int, files_checked: int) -> None:
    timestamp = _now()

    def operation(conn: Any, _attempt: int) -> None:
        active = conn.execute(
            "SELECT active_run_id,lease_token FROM verification_code_audit_state WHERE state_id=1"
        ).fetchone()
        if active != (run.run_id, run.lease_token):
            raise KaizenDenied(
                "DENIED_CODE_AUDIT_LEASE_LOST",
                {
                    "run_id": run.run_id,
                    "required_action": word('operation.verify.audit.lease_lost', command_verify_audit_lint=command('verify', 'audit', 'lint')),
                },
                exit_code=2,
            )
        conn.execute(
            "UPDATE verification_code_audit_runs "
            "SET files_total=?,files_checked=?,heartbeat_at=? WHERE run_id=? AND state='running'",
            (files_total, files_checked, timestamp, run.run_id),
        )
        conn.execute(
            "UPDATE verification_code_audit_state SET heartbeat_at=? WHERE state_id=1",
            (timestamp,),
        )

    write_tx(operation)


def complete_run(
    run: AuditRun,
    *,
    inventory_revision: int,
    findings: Iterable[AuditFinding],
    token_rows: Iterable[tuple[str, str, int]],
    review_rows: Iterable[
        tuple[str, str, str, str, str, str, str, str, int, str]
    ] = (),
) -> dict[str, int]:
    """Persist a complete snapshot and atomically advance the authoritative pointer."""

    finding_rows = tuple(findings)
    tokens = tuple(token_rows)
    reviews = tuple(review_rows)
    completed_at = _now()
    must_count = sum(item.severity == "MUST" for item in finding_rows)
    should_count = sum(item.severity == "SHOULD" for item in finding_rows)

    def operation(conn: Any, _attempt: int) -> dict[str, int]:
        active = conn.execute(
            "SELECT active_run_id,lease_token FROM verification_code_audit_state WHERE state_id=1"
        ).fetchone()
        if active != (run.run_id, run.lease_token):
            raise KaizenDenied(
                "DENIED_CODE_AUDIT_LEASE_LOST",
                {
                    "run_id": run.run_id,
                    "required_action": word('operation.verify.audit.lease_lost', command_verify_audit_lint=command('verify', 'audit', 'lint')),
                },
                exit_code=2,
            )
        current = conn.execute(
            "SELECT inventory_revision FROM verification_code_inventory_state WHERE state_id=1"
        ).fetchone()
        if current is None or int(current[0]) != inventory_revision:
            raise KaizenDenied(
                "DENIED_CODE_AUDIT_INVENTORY_CHANGED",
                {
                    "captured_revision": inventory_revision,
                    "current_revision": None if current is None else int(current[0]),
                    "required_action": word('operation.verify.audit.inventory_changed', command_verify_audit_lint=command('verify', 'audit', 'lint')),
                },
                exit_code=2,
            )
        conn.executemany(
            "INSERT INTO verification_code_audit_findings "
            "(run_id,finding_id,finding_type,severity,path,line_number,observed_value,"
            "limit_value,message,content_identity,created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            [
                (
                    run.run_id,
                    item.finding_id,
                    item.finding_type,
                    item.severity,
                    item.path,
                    item.line,
                    None if item.observed is None else json_text(item.observed),
                    None if item.limit is None else json_text(item.limit),
                    item.message,
                    item.content_identity,
                    completed_at,
                )
                for item in finding_rows
            ],
        )
        conn.executemany(
            "INSERT OR REPLACE INTO verification_code_filename_reviews "
            "(path,content_sha256,model_id,review_contract_sha256,purpose_label,"
            "proposed_filename,filename_verdict,bounded_reason,attempt_count,reviewed_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?)",
            reviews,
        )
        conn.executemany(
            "INSERT INTO verification_code_token_metrics "
            "(run_id,path,content_sha256,token_count,tokenizer_sha256) VALUES (?,?,?,?,?)",
            [
                (run.run_id, path, content_sha256, token_count, TOKENIZER_SHA256)
                for path, content_sha256, token_count in tokens
            ],
        )
        # One complete run's worth of token counts, never a run per audit. Every reader asks what the
        # codebase measures now, and this run answers it for every file, so the rows of earlier runs
        # are a copy of the corpus per audit that nothing consults.
        conn.execute(
            "DELETE FROM verification_code_token_metrics WHERE run_id<>?", (run.run_id,)
        )
        conn.execute(
            "UPDATE verification_code_audit_runs SET state='complete',inventory_revision=?,"
            "files_total=?,files_checked=?,must_count=?,should_count=?,heartbeat_at=?,completed_at=? "
            "WHERE run_id=? AND state='running'",
            (
                inventory_revision,
                len(tokens),
                len(tokens),
                must_count,
                should_count,
                completed_at,
                completed_at,
                run.run_id,
            ),
        )
        if int(conn.execute("SELECT changes()").fetchone()[0]) != 1:
            raise display.exception(RuntimeError, 'core.verify.audit_errors.run.running_row')
        conn.execute(
            "UPDATE verification_code_audit_state SET active_run_id=NULL,lease_token=NULL,"
            "heartbeat_at=NULL,last_complete_run_id=?,last_complete_at=? WHERE state_id=1",
            (run.run_id, completed_at),
        )
        return {"must": must_count, "should": should_count, "findings": len(finding_rows)}

    return write_tx(operation)


def mark_incomplete(run: AuditRun, code: str, message: str) -> None:
    """Release this run's lease without replacing the last complete snapshot."""

    completed_at = _now()

    def operation(conn: Any, _attempt: int) -> None:
        conn.execute(
            "UPDATE verification_code_audit_runs "
            "SET state='incomplete',completed_at=?,heartbeat_at=?,failure_code=?,failure_message=? "
            "WHERE run_id=? AND lease_token=? AND state='running'",
            (completed_at, completed_at, code, message[:1000], run.run_id, run.lease_token),
        )
        conn.execute(
            "UPDATE verification_code_audit_state SET active_run_id=NULL,lease_token=NULL,"
            "heartbeat_at=NULL WHERE state_id=1 AND active_run_id=? AND lease_token=?",
            (run.run_id, run.lease_token),
        )

    try:
        write_tx(operation)
    except Exception:
        return


def status_read() -> dict[str, object]:
    """Read active progress and model-free last-complete counts."""

    def operation(conn: Any) -> dict[str, object]:
        state = conn.execute(
            "SELECT active_run_id,heartbeat_at,last_complete_run_id,last_complete_at "
            "FROM verification_code_audit_state WHERE state_id=1"
        ).fetchone()
        if state is None:
            return {
                "status": "OK",
                "active_run": None,
                "last_complete": None,
                "finding_counts": {},
            }
        active = None
        if state[0] is not None:
            row = conn.execute(
                "SELECT run_id,state,files_total,files_checked,started_at,heartbeat_at "
                "FROM verification_code_audit_runs WHERE run_id=?",
                (str(state[0]),),
            ).fetchone()
            if row:
                active = {
                    "run_id": str(row[0]),
                    "state": str(row[1]),
                    "files_total": int(row[2]),
                    "files_checked": int(row[3]),
                    "started_at": str(row[4]),
                    "heartbeat_at": str(row[5]),
                    "stale": _is_stale(str(row[5]), datetime.now(timezone.utc)),
                }
        counts: dict[str, int] = {}
        if state[2] is not None:
            counts = {
                str(row[0]): int(row[1])
                for row in conn.execute(
                    "SELECT finding_type,COUNT(*) FROM verification_code_audit_findings "
                    "WHERE run_id=? GROUP BY finding_type ORDER BY finding_type",
                    (str(state[2]),),
                ).fetchall()
            }
        return {
            "status": "OK",
            "active_run": active,
            "last_complete": None if state[2] is None else {
                "run_id": str(state[2]),
                "completed_at": str(state[3]),
                "finding_count": sum(counts.values()),
            },
            "finding_counts": counts,
        }

    return read_retry(operation)


def findings_read(
    *,
    run_id: str | None = None,
    finding_type: str | None = None,
    severity: str | None = None,
    path: str | None = None,
    limit: int = DEFAULT_FINDING_LIMIT,
    offset: int = 0,
) -> dict[str, Any]:
    """Page through one named run's findings, or the last complete snapshot when none is named."""

    if not 1 <= limit <= MAX_FINDING_LIMIT:
        raise KaizenDenied(
            "DENIED_CODE_AUDIT_FINDINGS_LIMIT",
            {
                "limit": limit,
                "required_action": word('operation.verify.audit.finding_limit', MAX_FINDING_LIMIT=MAX_FINDING_LIMIT, flag_limit=flag('--limit')),
            },
            exit_code=2,
        )
    if offset < 0:
        raise KaizenDenied(
            "DENIED_CODE_AUDIT_FINDINGS_OFFSET",
            {"offset": offset, "required_action": word('operation.verify.audit.finding_offset')},
            exit_code=2,
        )
    normalized_severity = severity.upper() if severity else None
    if normalized_severity not in {None, "MUST", "SHOULD"}:
        raise KaizenDenied(
            "DENIED_CODE_AUDIT_FINDINGS_SEVERITY",
            {
                "severity": severity,
                "required_action": word('operation.verify.audit.finding_severity'),
            },
            exit_code=2,
        )

    def operation(conn: Any) -> dict[str, object]:
        if run_id is not None:
            # A named run answers in whatever state it reached, because an incomplete run holds no
            # findings and an answer of none must say why rather than read as a clean run.
            named = conn.execute(
                "SELECT run_id,state,completed_at FROM verification_code_audit_runs WHERE run_id=?",
                (run_id,),
            ).fetchone()
            if named is None:
                raise KaizenDenied(
                    "DENIED_RECORD_NOT_FOUND",
                    {"id": run_id, "table": "verification_code_audit_runs",
                     "required_action": word('operation.verify.audit.run_unknown', command_verify_audit_lint=command('verify', 'audit', 'lint'), command_verify_audit_search=command('verify', 'audit', 'search'))},
                    exit_code=1,
                )
            state = (str(named[0]), named[2], str(named[1]))
        else:
            pointer = conn.execute(
                "SELECT last_complete_run_id,last_complete_at "
                "FROM verification_code_audit_state WHERE state_id=1"
            ).fetchone()
            state = None if pointer is None or pointer[0] is None else (
                str(pointer[0]), pointer[1], "complete")
        if state is None:
            return {
                "status": "OK",
                "run": None,
                "findings": [],
                "limit": limit,
                "offset": offset,
                "total": 0,
            }
        clauses = ["run_id=?"]
        params: list[object] = [str(state[0])]
        if finding_type:
            clauses.append("finding_type=?")
            params.append(finding_type)
        if normalized_severity:
            clauses.append("severity=?")
            params.append(normalized_severity)
        if path:
            normalized_path = path.replace("\\", "/").strip("/")
            clauses.append("(path=? OR path LIKE ?)")
            params.extend((normalized_path, normalized_path + "/%"))
        where = " AND ".join(clauses)
        total = int(conn.execute(
            f"SELECT COUNT(*) FROM verification_code_audit_findings WHERE {where}",
            tuple(params),
        ).fetchone()[0])
        rows = conn.execute(
            "SELECT finding_id,finding_type,severity,path,line_number,observed_value,"
            "limit_value,message,content_identity,created_at "
            f"FROM verification_code_audit_findings WHERE {where} "
            "ORDER BY finding_type,path COLLATE NOCASE,path,line_number,finding_id LIMIT ? OFFSET ?",
            (*params, limit, offset),
        ).fetchall()
        return {
            "status": "OK",
            "run": {"run_id": state[0], "state": state[2],
                    "completed_at": None if state[1] is None else str(state[1])},
            "findings": [
                {
                    "finding_id": str(row[0]),
                    "finding_type": str(row[1]),
                    "severity": str(row[2]),
                    "path": str(row[3]),
                    "line": None if row[4] is None else int(row[4]),
                    "observed": None if row[5] is None else json.loads(str(row[5])),
                    "limit": None if row[6] is None else json.loads(str(row[6])),
                    "message": str(row[7]),
                    "content_identity": str(row[8]),
                    "timestamp": str(row[9]),
                }
                for row in rows
            ],
            "limit": limit,
            "offset": offset,
            "total": total,
        }

    return read_retry(operation)


__all__ = [
    "AuditRun",
    "begin_run",
    "complete_run",
    "findings_read",
    "heartbeat",
    "mark_incomplete",
    "status_read",
]
