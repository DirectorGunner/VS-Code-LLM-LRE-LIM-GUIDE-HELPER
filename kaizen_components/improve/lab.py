"""The Kaizen Improvement Lab.

A kaizen-native, dependency-free recontextualization of the signature, metric, optimizer,
demonstration, and compile ideas: it closes the SAVMI Improve loop with evidence. The lab
assembles a case set plus exemplars for a task contract, records candidate variants as
improvement proposals, and orders them by priority. The agent supplies creative variant
generation; this tool supplies the deterministic case-set assembly, record-keeping, and
ordering.

An evaluation answers one closed question. A proposal carries a yes or no verdict and a
priority level, never a number: nothing here computes a score, a delta, or a rank. The judge
pass is advisory and writes only the judge verdict and the priority it suggests, kept apart
from the owner's own pair so a suggestion can never read as the decision. Proposals are never
auto-applied: a human promotes the winner through `verify learned create` and
`manage gotcha create`.
"""

from __future__ import annotations

from kaizen_components.language_text import command
import hashlib
from typing import Any

from kaizen_components.db import fetch_all, new_id, now, read_retry, write_tx
from kaizen_components.denials import KaizenDenied
from kaizen_components.hashing import file_sha256, utc_text_hash, validate_text_fields
from kaizen_components.improve.lab_cases import search_lab_cases
from kaizen_components.paths import REPORT_ROOT, stored_path
from kaizen_components.planning_support import (
    creator_provenance,
    reject_unknown,
    required_id,
    required_text,
)
from kaizen_components.schemas import validate_record
from kaizen_components.schemas.registry import EVAL_VERDICTS
from kaizen_components.schemas.registry_vocabulary import KAIZEN_ENUMS
from kaizen_components.savmi.catalogue import word

# Highest first. A proposal with no priority yet sorts after every prioritized one.
PRIORITY_RANK: dict[str, int] = {
    name: rank for rank, name in enumerate(reversed(KAIZEN_ENUMS["priority"]))
}
_UNPRIORITIZED_RANK = len(PRIORITY_RANK)

_PROPOSAL_COLUMNS = (
    "id", "created_at", "contract", "status", "title", "summary", "body",
    "verdict", "priority", "judge_verdict", "judge_priority",
)


def _slug(name: str) -> str:
    """Purpose (contract -> filesystem-safe slug for report filenames); neutralizes path separators/dots/whitespace to `-`; empty/whitespace -> `"contract"` fallback. NOTE the lossy collision (distinct contracts can share a slug)."""
    normalized = name.strip().lower()
    slug = "".join(ch if ch.isalnum() or ch in "-_" else "-" for ch in normalized) or "contract"
    return slug if slug == normalized else f"{slug}-{hashlib.sha256(name.encode('utf-8')).hexdigest()[:8]}"


def _require_contract(contract: Any) -> str:
    """Return the required task-contract name; raise `DENIED_CONTRACT_REQUIRED` (exit 2) when absent."""
    if not contract or not str(contract).strip():
        raise KaizenDenied(
            "DENIED_CONTRACT_REQUIRED",
            {"required_action": word('operation.improve.lab.contract_required')},
            exit_code=2,
        )
    return str(contract).strip()


def _require_choice(value: Any, field: str, allowed: list[str]) -> str:
    """Return one value from a closed vocabulary, or deny naming the vocabulary."""
    if not isinstance(value, str) or value.strip() not in allowed:
        raise KaizenDenied(
            "DENIED_FIELD_VALUE_INVALID",
            {"field": field, "allowed": list(allowed),
             "required_action": word('operation.improve.lab.choice', field=field)},
            exit_code=2,
        )
    return value.strip()


def _order_key(row: dict[str, Any]) -> tuple[int, str, str]:
    return (
        PRIORITY_RANK.get(row["priority"] or "", _UNPRIORITIZED_RANK),
        row["created_at"],
        row["id"],
    )


def assemble_case_set(args: Any) -> dict[str, Any]:
    """Gather lab cases, LEARNED exemplars, and active GOTCHAs for one contract into a report."""
    contract = _require_contract(getattr(args, "contract", None))
    limit = int(getattr(args, "limit", None) or 50)
    category = getattr(args, "category", None)
    cases = [
        (case["id"], case["category"], case["title"], case["summary"])
        for case in search_lab_cases({"category": category or None, "--limit": limit})["records"]
    ]
    exemplars = fetch_all(
        "SELECT id, title, summary FROM learned "
        "ORDER BY created_at DESC LIMIT ?",
        (limit,),
    )
    gotchas = fetch_all(
        "SELECT id, title, summary FROM gotcha WHERE status = 'active' "
        "ORDER BY created_at DESC LIMIT ?",
        (limit,),
    )

    out_dir = REPORT_ROOT
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"lab-caseset-{_slug(contract)}.md"
    lines = [
        f"# Lab case set: {contract}",
        "",
        word("lab.case_set.count", count=len(cases)),
        f"LEARNED exemplars: {len(exemplars)}",
        f"Active GOTCHAs: {len(gotchas)}",
        "",
        word("lab.case_set.heading"),
    ]
    lines.extend(f"- `{c[0]}` [{c[1]}] {c[2]} - {c[3]}" for c in cases)
    lines.append("")
    lines.append("## LEARNED exemplars (demonstrations)")
    lines.extend(f"- `{e[0]}` {e[1]} - {e[2]}" for e in exemplars)
    lines.append("")
    lines.append("## Active GOTCHAs (failure signals)")
    lines.extend(f"- `{g[0]}` {g[1]} - {g[2]}" for g in gotchas)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")

    return {
        "status": "OK",
        "contract": contract,
        "lab_cases": len(cases),
        "exemplars": len(exemplars),
        "active_gotchas": len(gotchas),
        "path": stored_path(path),
        "sha256": file_sha256(path),
    }


def add_proposal(payload: dict[str, Any]) -> dict[str, Any]:
    """Record one candidate variant as an improvement proposal, never auto-applied.

    A new proposal enters at status ``proposed`` with no verdict and no priority: both arrive
    later through the record path, and the advisory judge fills only its own pair.
    """
    reject_unknown(payload, {"contract", "title", "summary", "body"})
    contract = _require_contract(payload.get("contract"))
    title = required_text(payload, "title")
    summary = required_text(payload, "summary")
    body = payload.get("body") or ""
    if not isinstance(body, str):
        raise KaizenDenied(
            "DENIED_FIELD_VALUE_INVALID",
            {"field": "body", "required_action": word('operation.improve.lab.body_text')},
            exit_code=2,
        )
    record = {"contract": contract, "title": title, "summary": summary, "body": body}
    # The registry schema enforces the summary and body character bounds and the title's 40-word cap.
    # The title's character bound has no schema rule, so it is checked here.
    validate_record("improvement_proposal", {k: v for k, v in record.items() if v})
    validate_text_fields({"title": title}, summary_required=False, record_type="improvement_proposal")

    provenance = creator_provenance().as_dict()
    record_id, created_at = new_id("ip"), now()
    content_hash = utc_text_hash({"id": record_id, **record, "status": "proposed"})

    def operation(conn: Any, _attempt: int) -> dict[str, Any]:
        conn.execute(
            "INSERT INTO improvement_proposals "
            "(id, created_at, contract, status, title, summary, body, content_hash) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (record_id, created_at, contract, "proposed", title, summary, body, content_hash),
        )
        result = {"status": "OK", "id": record_id, "contract": contract,
                "created_at": created_at, "content_hash": content_hash,
                }
        return result

    return write_tx(operation)


def list_proposals(contract: str | None = None, limit: int | None = None) -> dict[str, Any]:
    """List proposals highest priority first, then oldest, carrying both verdict pairs."""
    columns = ", ".join(_PROPOSAL_COLUMNS)
    if contract:
        rows = fetch_all(
            f"SELECT {columns} FROM improvement_proposals WHERE contract = ?",
            (contract,),
        )
    else:
        rows = fetch_all(f"SELECT {columns} FROM improvement_proposals", ())
    records: list[dict[str, Any]] = [dict(zip(_PROPOSAL_COLUMNS, row)) for row in rows]
    records.sort(key=_order_key)
    if limit is not None:
        records = records[:limit]
    return {"status": "OK", "contract": contract, "records": records, "count": len(records)}


def read_proposal(proposal_id: str) -> dict[str, Any]:
    """Return one proposal by id, or deny with DENIED_RECORD_NOT_FOUND."""
    columns = ", ".join(_PROPOSAL_COLUMNS)

    def reader(conn: Any) -> dict[str, Any]:
        row = conn.execute(
            f"SELECT {columns} FROM improvement_proposals WHERE id = ?", (proposal_id,),
        ).fetchone()
        if row is None:
            raise KaizenDenied(
                "DENIED_RECORD_NOT_FOUND",
                {"id": proposal_id, "table": "improvement_proposals"},
                exit_code=1,
            )
        return {"status": "OK", "record": dict(zip(_PROPOSAL_COLUMNS, row))}

    return read_retry(reader)


def record_verdict(payload: dict[str, Any]) -> dict[str, Any]:
    """Set the owner verdict and priority on one proposal. Both are required together.

    A verdict without a priority says a proposal is worth doing and nothing about when, and a
    priority without a verdict ranks a proposal nobody has accepted. Neither half is a decision,
    so the pair is written in one statement or not at all.
    """
    reject_unknown(payload, {"id", "verdict", "priority"})
    proposal_id = required_id(payload, "id")
    verdict = _require_choice(payload.get("verdict"), "verdict", EVAL_VERDICTS)
    priority = _require_choice(payload.get("priority"), "priority", KAIZEN_ENUMS["priority"])

    def operation(conn: Any, _attempt: int) -> dict[str, Any]:
        row = conn.execute(
            "SELECT id FROM improvement_proposals WHERE id = ?", (proposal_id,),
        ).fetchone()
        if row is None:
            raise KaizenDenied(
                "DENIED_RECORD_NOT_FOUND",
                {"id": proposal_id, "table": "improvement_proposals"},
                exit_code=1,
            )
        conn.execute(
            "UPDATE improvement_proposals SET verdict = ?, priority = ? WHERE id = ?",
            (verdict, priority, proposal_id),
        )
        return {"status": "OK", "id": proposal_id, "verdict": verdict, "priority": priority}

    return write_tx(operation)


def _highest_priority(suggested: list[str]) -> str | None:
    """The strongest priority any case proposed, or None when no case proposed one."""
    ranked = [name for name in suggested if name in PRIORITY_RANK]
    return min(ranked, key=lambda name: PRIORITY_RANK[name]) if ranked else None


def lab_evaluate(payload: dict[str, Any]) -> dict[str, Any]:
    """Ask the configured text backend to judge a contract's proposals against its lab cases.

    Advisory only. One yes or no per proposal, yes exactly when every case says yes, plus the
    strongest priority any case proposed. It never changes status, never touches the owner's
    verdict pair, and never promotes: a human promotes the winner through
    `verify learned create` and `manage gotcha create`.
    """

    from kaizen_components.backends import get_text_backend
    from kaizen_components.model_ops import judge_candidate

    reject_unknown(payload, {"contract", "limit", "category"})
    backend = get_text_backend()
    if backend is None:
        raise KaizenDenied(
            "DENIED_BACKEND_UNCONFIGURED",
            {"required_action": word('operation.improve.lab.backend')},
            exit_code=2,
        )
    contract = _require_contract(payload.get("contract"))
    limit = int(payload.get("limit") or 50)
    category = payload.get("category")
    cases = [
        (case["id"], case["summary"], case["expected_json"], case["body"])
        for case in search_lab_cases({"category": category or None, "--limit": limit})["records"]
    ]
    if not cases:
        raise KaizenDenied(
            "DENIED_NO_LAB_CASES",
            {"required_action": word("lab.case.required")},
            exit_code=2,
        )
    proposals = fetch_all(
        "SELECT id, title, body FROM improvement_proposals WHERE contract = ? "
        "ORDER BY created_at DESC",
        (contract,),
    )
    if not proposals:
        return {"status": "OK", "advisory": True, "contract": contract, "evaluated": 0,
                "cases": len(cases), "proposals": [],
                "note": word('operation.improve.lab.no_proposals', command_improve_lab_propose=command('improve', 'lab', 'propose'))}

    judged_rows: list[dict[str, Any]] = []
    for proposal_id, title, body in proposals:
        candidate = body or title or ""
        verdicts: list[str | None] = []
        suggested: list[str] = []
        for _case_id, case_summary, case_expected, case_body in cases:
            rubric = case_expected or case_body or case_summary
            result = judge_candidate(backend, rubric, candidate)["verdict"]
            verdicts.append(result["verdict"])
            if result["priority"]:
                suggested.append(result["priority"])
        judge_verdict = "yes" if verdicts and all(v == "yes" for v in verdicts) else "no"
        judge_priority = _highest_priority(suggested)

        def _update(conn: Any, _attempt: int, _id: str = proposal_id,
                    _verdict: str = judge_verdict, _priority: str | None = judge_priority) -> None:
            conn.execute(
                "UPDATE improvement_proposals SET judge_verdict = ?, judge_priority = ? WHERE id = ?",
                (_verdict, _priority, _id),
            )

        write_tx(_update)
        judged_rows.append({"proposal_id": proposal_id, "judge_verdict": judge_verdict,
                            "judge_priority": judge_priority, "cases": len(cases)})

    return {
        "status": "OK",
        "advisory": True,
        "contract": contract,
        "evaluated": len(judged_rows),
        "cases": len(cases),
        "proposals": judged_rows,
        "note": word('operation.improve.lab.advisory', command_verify_learned_create=command('verify', 'learned', 'create'), command_manage_gotcha_create=command('manage', 'gotcha', 'create')),
    }
