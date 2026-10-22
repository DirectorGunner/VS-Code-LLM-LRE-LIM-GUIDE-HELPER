"""Retrospectives: the speculative process record.

A retrospective is written to figure something out rather than to report. It carries the anchor it
is about, its notes, and whatever hypotheses and proposed changes it has developed so far, which may
be none, one, or many of either. Nothing else is required of it beyond the doctrine that a factual
claim carries a citation and a hypothesis is labelled unverified with no verdict. `manage report`
owns general reporting: cited claims about what was done and observed, carrying no hypothesis
and no proposal.

A retrospective opens nothing by itself. When the owner acts on one of its proposals, the goal
created in Scope cites the retrospective, which is how Improve feeds Scope without any improvement
applying itself.

One ``retrospective`` table holds every version. ``revise`` inserts the successor naming the row it
replaces, an update in place is refused by trigger, and the unique index over the replaced id keeps
a version from being replaced twice, so exactly one row of each chain is current. A revision takes
its anchor from the row it replaces, so a chain stays about the one thing it opened on. The anchor
is recorded as the caller states it: no table owns every record a retrospective can be about, so
resolving it here would claim a check the surface cannot perform.
"""

from __future__ import annotations

from kaizen_components.json_text import json_text
from kaizen_components.language_text import word
import json
from typing import Any

from kaizen_components.db import new_id, now, read_retry, write_tx
from kaizen_components.denials import KaizenDenied
from kaizen_components.hashing import utc_text_hash
from kaizen_components.planning_support import (
    creator_provenance,
    named_ids,
    reject_unknown,
    required_id,
    required_text,
)

_COLUMNS = (
    "id", "anchor", "notes", "hypotheses", "proposed_changes", "replaces_retrospective_id",
    "created_at", "content_hash",
)
_CREATE_FIELDS = {"anchor", "notes", "hypotheses", "proposed_changes"}
# A revision restates the version whole and inherits the anchor of the row it replaces, which the
# service takes from --id, so neither is a payload field.
_REVISE_FIELDS = {"notes", "hypotheses", "proposed_changes",
                  "replaces_retrospective_id"}


def _developed(payload: dict[str, Any], field: str) -> list[str]:
    """What the retrospective has developed so far: absent reads as none, each entry a statement."""
    value = payload.get(field)
    if value is None:
        return []
    if not isinstance(value, list) or any(
        not isinstance(item, str) or not item.strip() for item in value
    ):
        raise KaizenDenied(
            "DENIED_RETROSPECTIVE_LIST_INVALID",
            {"field": field,
             "required_action": word('operation.improve.retrospective.statements', field=field)},
            exit_code=2,
        )
    return [item.strip() for item in value]


def _serve(row: tuple[Any, ...]) -> dict[str, Any]:
    record: dict[str, Any] = dict(zip(_COLUMNS, row))
    record["hypotheses"] = json.loads(record["hypotheses"])
    record["proposed_changes"] = json.loads(record["proposed_changes"])
    return record


def _prior_anchor(conn: Any, replaces: str) -> str:
    """The anchor a revision inherits, refusing a version that no longer heads its chain."""
    prior = conn.execute(
        "SELECT anchor FROM retrospective WHERE id=?", (replaces,)
    ).fetchone()
    if prior is None:
        raise KaizenDenied(
            "DENIED_RECORD_NOT_FOUND",
            {"id": replaces, "table": "retrospective",
             "required_action": word('operation.improve.retrospective.record_unknown')},
            exit_code=1,
        )
    superseded = conn.execute(
        "SELECT id FROM retrospective WHERE replaces_retrospective_id=?", (replaces,)
    ).fetchone()
    if superseded is not None:
        raise KaizenDenied(
            "DENIED_RETROSPECTIVE_NOT_CURRENT",
            {"id": replaces, "replaced_by": superseded[0],
             "required_action": word('operation.improve.retrospective.current_version')},
            exit_code=2,
        )
    return str(prior[0])


def _write(payload: dict[str, Any], replaces: str | None) -> dict[str, Any]:
    created_anchor = required_id(payload, "anchor") if replaces is None else None
    notes = required_text(payload, "notes")
    hypotheses = _developed(payload, "hypotheses")
    proposed_changes = _developed(payload, "proposed_changes")
    provenance = creator_provenance().as_dict()
    retrospective_id, created_at = new_id("ret"), now()

    def operation(conn: Any, _attempt: int) -> dict[str, Any]:
        anchor = created_anchor if replaces is None else _prior_anchor(conn, replaces)
        content_hash = utc_text_hash({
            "id": retrospective_id, "anchor": anchor, "notes": notes, "hypotheses": hypotheses,
            "proposed_changes": proposed_changes, "replaces_retrospective_id": replaces,
            "created_at": created_at, **provenance,
        })
        conn.execute(
            "INSERT INTO retrospective (id, anchor, notes, hypotheses, proposed_changes, "
            "replaces_retrospective_id, created_at, content_hash, model_execution_id, "
            "machine_id_hash, creator_kind) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (
                retrospective_id, anchor, notes, json_text(hypotheses),
                json_text(proposed_changes), replaces, created_at, content_hash,
                provenance["model_execution_id"], provenance["machine_id_hash"],
                provenance["creator_kind"],
            ),
        )
        result = {
            "status": "OK", "id": retrospective_id, "anchor": anchor, "notes": notes,
            "hypotheses": hypotheses, "proposed_changes": proposed_changes,
            "replaces_retrospective_id": replaces, "created_at": created_at,
            "content_hash": content_hash,
        }
        return result

    return write_tx(operation)


def create_retrospective(payload: dict[str, Any]) -> dict[str, Any]:
    """Open a retrospective on one anchor, with whatever it has developed so far."""
    reject_unknown(payload, _CREATE_FIELDS)
    return _write(payload, None)


def revise_retrospective(payload: dict[str, Any]) -> dict[str, Any]:
    """Append the next version, which is the one current row of its chain from then on."""
    reject_unknown(payload, _REVISE_FIELDS)
    return _write(payload, required_id(payload, "replaces_retrospective_id"))


# The versions of one retrospective are the rows that replace one another, walked backwards from
# the named row through what it replaces and forwards through what replaces it. Selecting by anchor
# would gather every retrospective written about the same target, which are separate records.
_CHAIN_SQL = """
WITH RECURSIVE earlier(id, created_at, replaces_retrospective_id) AS (
    SELECT id, created_at, replaces_retrospective_id FROM retrospective WHERE id = ?
    UNION
    SELECT r.id, r.created_at, r.replaces_retrospective_id
    FROM retrospective r JOIN earlier e ON r.id = e.replaces_retrospective_id
),
later(id, created_at, replaces_retrospective_id) AS (
    SELECT id, created_at, replaces_retrospective_id FROM retrospective WHERE id = ?
    UNION
    SELECT r.id, r.created_at, r.replaces_retrospective_id
    FROM retrospective r JOIN later l ON r.replaces_retrospective_id = l.id
)
SELECT id, created_at, replaces_retrospective_id FROM earlier
UNION
SELECT id, created_at, replaces_retrospective_id FROM later
ORDER BY created_at, id
"""


def purge_retrospectives(payload: dict[str, Any]) -> dict[str, Any]:
    """Delete the named retrospectives on the owner's instruction, asking for no backup.

    A named version whose replacement is not named too is refused: deleting it would leave the
    replacement citing a row that no longer exists, so a chain is purged whole from the named
    version forward.
    """
    reject_unknown(payload, {"retrospective_ids"})
    ids = named_ids(payload, "retrospective_ids", "DENIED_RETROSPECTIVE_PURGE_EMPTY", "retrospective")
    provenance = creator_provenance().as_dict()
    created_at = now()
    marks = ",".join("?" for _ in ids)

    def operation(conn: Any, _attempt: int) -> dict[str, Any]:
        present = {str(row[0]) for row in conn.execute(f"SELECT id FROM retrospective WHERE id IN ({marks})", ids)}
        missing = [item for item in ids if item not in present]
        if missing:
            raise KaizenDenied(
                "DENIED_RECORD_NOT_FOUND",
                {"id": missing[0], "table": "retrospective", "missing": missing}, exit_code=1,
            )
        unnamed = conn.execute(
            f"SELECT replaces_retrospective_id, id FROM retrospective WHERE replaces_retrospective_id IN ({marks}) "
            f"AND id NOT IN ({marks}) ORDER BY 1, 2", [*ids, *ids],
        ).fetchone()
        if unnamed is not None:
            raise KaizenDenied(
                "DENIED_RETROSPECTIVE_PURGE_REPLACED",
                {"retrospective_id": unnamed[0], "replaced_by": unnamed[1],
                 "required_action": word('operation.improve.retrospective.purge_successor')},
                exit_code=2,
            )
        deleted = conn.execute(f"DELETE FROM retrospective WHERE id IN ({marks})", ids).rowcount or 0
        remaining = int(conn.execute("SELECT COUNT(*) FROM retrospective").fetchone()[0])
        result = {
            "status": "OK", "purged": ids, "count": deleted, "remaining": remaining,

        }
        return result

    return write_tx(operation)


def read_retrospective(retrospective_id: str) -> dict[str, Any]:
    """One version, whether it is current, and every version of the chain it belongs to."""

    def reader(conn: Any) -> dict[str, Any]:
        row = conn.execute(
            f"SELECT {', '.join(_COLUMNS)} FROM retrospective WHERE id=?", (retrospective_id,)
        ).fetchone()
        if row is None:
            raise KaizenDenied(
                "DENIED_RECORD_NOT_FOUND",
                {"id": retrospective_id, "table": "retrospective",
                 "required_action": word('operation.improve.retrospective.record_unknown')},
                exit_code=1,
            )
        record = _serve(row)
        successor = conn.execute(
            "SELECT id FROM retrospective WHERE replaces_retrospective_id=?", (retrospective_id,)
        ).fetchone()
        versions = conn.execute(_CHAIN_SQL, (retrospective_id, retrospective_id)).fetchall()
        return {
            "status": "OK", "record": record, "current": successor is None,
            "replaced_by": successor[0] if successor else None,
            "versions": [
                {"id": item[0], "created_at": item[1], "replaces_retrospective_id": item[2]}
                for item in versions
            ],
        }

    return read_retry(reader)


def search_retrospectives(query: str | None, limit: int) -> dict[str, Any]:
    """Current versions newest first, narrowed by a substring of the anchor or the notes."""

    def reader(conn: Any) -> dict[str, Any]:
        conditions = ["NOT EXISTS (SELECT 1 FROM retrospective later "
                      "WHERE later.replaces_retrospective_id = retrospective.id)"]
        values: list[Any] = []
        if query:
            conditions.append("(anchor LIKE ? OR notes LIKE ?)")
            values.extend([f"%{query}%", f"%{query}%"])
        rows = conn.execute(
            f"SELECT {', '.join(_COLUMNS)} FROM retrospective WHERE {' AND '.join(conditions)} "
            "ORDER BY created_at DESC, id DESC LIMIT ?",
            (*values, limit),
        ).fetchall()
        records = [_serve(row) for row in rows]
        return {"status": "OK", "records": records, "count": len(records)}

    return read_retry(reader)


__all__ = [
    "create_retrospective",
    "purge_retrospectives",
    "read_retrospective",
    "revise_retrospective",
    "search_retrospectives",
]
