"""Annotations: notes on records and on code.

An annotation is a recorded note holding something noticed while reading or changing code that
no other record type holds, kept for later review. A note is commentary and never authority: it
enters no content hash, completion gate, verification result, or doctrine projection.

One ``annotation`` table serves every target. A note targets a record named in
ANNOTATION_TARGETS or, as target type ``code``, a path relative to the project folder with an optional
line range; the path must exist in the tree and the lines must lie inside the file. Every family
writes notes of its own layer, stamped by the family that invoked the write, and a body stays
within the configured summary character bound.

Retention is append: replacing a note inserts the successor with ``replaces_annotation_id``
naming the archived row, nothing is updated in place (trigger-enforced), and the only deletion
is ``purge_annotations``, by id, on the owner's instruction.

Vectorization is OFF by default and user-invoked only: no build path in this module or anywhere
else is reachable by a model. Search is lexical and always discloses the absent vector coverage
until the owner enables and builds annotation vectors.
"""
from __future__ import annotations

from kaizen_components.language_text import flag, word

from pathlib import PurePosixPath
from typing import Any, NoReturn
from kaizen_components.configuration_settings import integer
from kaizen_components.db import new_id, now, read_retry, write_tx
from kaizen_components.denials import KaizenDenied
from kaizen_components.hashing import utc_text_hash, validate_character_limit
from kaizen_components.paths import SOURCE_ROOT
from kaizen_components.planning_support import creator_provenance, reject_unknown, required_id, required_text

CODE_TARGET = "code"

# What a note may target: each record type with its table and the column naming its current
# revision. A None table means the doctrine names the type but its backing table has not landed;
# writes refuse with a typed denial until it does. ``code`` is handled apart from the record
# types: its target is a file in the tree, not a row, so it names no table.
ANNOTATION_TARGETS: dict[str, tuple[str, str | None] | None] = {
    CODE_TARGET: (CODE_TARGET, None),
    "goal": ("goals", "current_revision_id"),
    "goal_revision": ("goal_revision", None),
    "plan": ("plans", "current_revision_id"),
    "plan_revision": ("plan_revision", None),
    "task": ("tasks", "current_revision_id"),
    "task_revision": ("task_revision", None),
    "plan_qa": ("plan_qa", None),
    "blocker": ("blocker", None),
    "gotcha": ("gotcha", None),
    "learning": ("learning", None),
    "learned": ("learned", None),
    "retrospective": ("retrospective", None),
    "research": None,
    "session_turn": ("session_turn", None),
}

# Every family writes notes, and only of its own layer. The column is a typed claim about which
# family noticed the thing, not a note about who happened to be running.
OWNING_LAYERS = ("scope", "adapt", "verify", "manage", "improve")

# A note is one observation, so its body carries the summary bound rather than the field bound.
_BODY_CHARACTER_KEY = "record_text.summary_character_limit"

_ANNOTATION_COLUMNS = (
    "id", "target_type", "target_id", "target_revision_id", "line_start", "line_end",
    "owning_layer", "body", "replaces_annotation_id", "created_at", "content_hash",
    "model_execution_id", "machine_id_hash", "creator_kind",
)
# Records, digests, and answers keep the replaces_annotation_id key; only the stored column carries the table's name.
_STORED_COLUMNS = tuple("replaces_annotation_notes_id" if name == "replaces_annotation_id" else name
                        for name in _ANNOTATION_COLUMNS)

_VECTOR_SETTING_KEY = "annotations.vectorize"


def _vector_disclosure(conn: Any) -> dict[str, Any]:
    """Vectors are absent until the owner enables the setting AND invokes a build;
    neither exists yet, so search disclosure reports the gap rather than pretending coverage."""
    del conn
    from kaizen_components.configuration_settings import boolean

    enabled = boolean(_VECTOR_SETTING_KEY)
    return {
        "available": False,
        "setting": _VECTOR_SETTING_KEY,
        "enabled": enabled,
        "note": word('runtime.savmi.records.annotation_lexical_only'),
    }


def _deny_lines(reason: str) -> NoReturn:
    raise KaizenDenied(
        "DENIED_ANNOTATION_LINES",
        {"reason": reason,
         "required_action": word('runtime.savmi.records.annotation_line_action')},
        exit_code=2,
    )


def _line_range(payload: dict[str, Any]) -> tuple[int | None, int | None]:
    start, end = payload.get("line_start"), payload.get("line_end")
    if start is None and end is None:
        return None, None
    if (start is None) != (end is None):
        _deny_lines(word('runtime.savmi.records.annotation_line_pair'))
    if isinstance(start, bool) or not isinstance(start, int):
        _deny_lines(word('runtime.savmi.records.annotation_line_integer', name='line_start'))
    if isinstance(end, bool) or not isinstance(end, int):
        _deny_lines(word('runtime.savmi.records.annotation_line_integer', name='line_end'))
    if start < 1 or end < start:
        _deny_lines(word('runtime.savmi.records.annotation_line_order'))
    return start, end


def _code_target(payload: dict[str, Any], target_id: str) -> tuple[str, int | None, int | None]:
    """A code target is a path relative to the project folder, present in the tree, lines inside it."""

    path = target_id.replace("\\", "/").strip()
    while path.startswith("./"):
        path = path[2:]
    parts = path.split("/")
    if not path or path.startswith("/") or ":" in path or ".." in parts or "" in parts:
        raise KaizenDenied(
            "DENIED_ANNOTATION_CODE_TARGET",
            {"target_id": target_id, "reason": word('runtime.savmi.records.annotation_target_relative'),
             "required_action": word('runtime.savmi.records.annotation_target_action')},
            exit_code=2,
        )
    file = SOURCE_ROOT / PurePosixPath(path)
    if not file.is_file():
        raise KaizenDenied(
            "DENIED_ANNOTATION_CODE_TARGET",
            {"target_id": path, "reason": word('runtime.savmi.records.annotation_target_absent'),
             "required_action": word('runtime.savmi.records.annotation_existing_file')},
            exit_code=2,
        )
    line_start, line_end = _line_range(payload)
    if line_start is not None and line_end is not None:
        count = len(file.read_bytes().decode("utf-8", errors="replace").splitlines())
        if line_end > count:
            _deny_lines(word('runtime.savmi.records.annotation_line_bounds', line_start=f'{line_start}', line_end=f'{line_end}', count=f'{count}'))
    return path, line_start, line_end


def write_annotation(payload: dict[str, Any]) -> dict[str, Any]:
    """Append one note of the writing family's layer, optionally replacing a prior note."""
    reject_unknown(payload, {
        "target_type", "target_id", "owning_layer", "body", "line_start", "line_end",
        "replaces_annotation_id",
    })
    target_type = required_text(payload, "target_type")
    target_id = required_id(payload, "target_id")
    owning_layer = required_text(payload, "owning_layer").lower()
    body = required_text(payload, "body")
    replaces = payload.get("replaces_annotation_id")
    if target_type not in ANNOTATION_TARGETS:
        raise KaizenDenied(
            "DENIED_ANNOTATION_TARGET_TYPE",
            {"target_type": target_type, "allowed": sorted(ANNOTATION_TARGETS)},
            exit_code=2,
        )
    target = ANNOTATION_TARGETS[target_type]
    if target is None:
        raise KaizenDenied(
            "DENIED_ANNOTATION_TARGET_UNAVAILABLE",
            {"target_type": target_type,
             "required_action": word('runtime.savmi.records.annotation_table_unavailable')},
            exit_code=2,
        )
    if owning_layer not in OWNING_LAYERS:
        raise KaizenDenied(
            "DENIED_ANNOTATION_LAYER",
            {"owning_layer": owning_layer, "allowed": list(OWNING_LAYERS),
             "required_action": word('runtime.savmi.records.annotation_family_owner')},
            exit_code=2,
        )
    validate_character_limit("note body", body, limit=integer(_BODY_CHARACTER_KEY))
    line_start = line_end = None
    if target_type == CODE_TARGET:
        target_id, line_start, line_end = _code_target(payload, target_id)
    elif _line_range(payload) != (None, None):
        _deny_lines(word('runtime.savmi.records.annotation_code_range'))
    provenance = creator_provenance().as_dict()
    annotation_id, created_at = new_id("ann"), now()
    table, revision_column = target

    def operation(conn: Any, _attempt: int) -> dict[str, Any]:
        target_revision_id = None
        if target_type != CODE_TARGET:
            target = conn.execute(
                f"SELECT {revision_column or 'NULL'} FROM {table} WHERE id=?", (target_id,),
            ).fetchone()
            if target is None:
                raise KaizenDenied(
                    "DENIED_RECORD_NOT_FOUND", {"id": target_id, "table": table}, exit_code=1,
                )
            target_revision_id = target[0]
        if replaces is not None:
            prior = conn.execute(
                "SELECT target_type, target_id FROM annotation_notes WHERE id=?", (replaces,),
            ).fetchone()
            if prior is None or prior[0] != target_type or prior[1] != target_id:
                raise KaizenDenied(
                    "DENIED_ANNOTATION_REPLACE_MISMATCH",
                    {"replaces_annotation_id": replaces,
                     "required_action": word('runtime.savmi.records.annotation_replace_target')},
                    exit_code=2,
                )
        content_hash = utc_text_hash({
            "id": annotation_id,
            "target_type": target_type,
            "target_id": target_id,
            "target_revision_id": target_revision_id,
            "line_start": line_start,
            "line_end": line_end,
            "owning_layer": owning_layer,
            "body": body,
            "replaces_annotation_id": replaces,
            "created_at": created_at,
            **provenance,
        })
        conn.execute(
            "INSERT INTO annotation_notes (id, target_type, target_id, target_revision_id, "
            "line_start, line_end, owning_layer, body, replaces_annotation_notes_id, created_at, "
            "content_hash, model_execution_id, machine_id_hash, creator_kind) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                annotation_id, target_type, target_id, target_revision_id, line_start, line_end,
                owning_layer, body, replaces, created_at, content_hash,
                provenance["model_execution_id"], provenance["machine_id_hash"],
                provenance["creator_kind"],
            ),
        )
        result = {
            "status": "OK",
            "id": annotation_id,
            "target_type": target_type,
            "target_id": target_id,
            "target_revision_id": target_revision_id,
            "line_start": line_start,
            "line_end": line_end,
            "owning_layer": owning_layer,
            "replaces_annotation_id": replaces,
            "created_at": created_at,
            "content_hash": content_hash,
        }
        return result

    return write_tx(operation)


def _annotation_row(conn: Any, annotation_id: str) -> dict[str, Any]:
    row = conn.execute(
        f"SELECT {', '.join(_STORED_COLUMNS)} FROM annotation_notes WHERE id=?",
        (annotation_id,),
    ).fetchone()
    if row is None:
        raise KaizenDenied(
            "DENIED_RECORD_NOT_FOUND", {"id": annotation_id, "table": "annotation_notes"}, exit_code=1,
        )
    return dict(zip(_ANNOTATION_COLUMNS, row))


def read_annotation(annotation_id: str) -> dict[str, Any]:
    """One note with its target, whether it is current, and the notes that replaced it."""

    def reader(conn: Any) -> dict[str, Any]:
        record = _annotation_row(conn, annotation_id)
        replaced_by = conn.execute(
            "SELECT id FROM annotation_notes WHERE replaces_annotation_notes_id=? ORDER BY created_at, id",
            (annotation_id,),
        ).fetchall()
        return {
            "status": "OK",
            "record": record,
            "target": {
                key: record[key] for key in (
                    "target_type", "target_id", "target_revision_id", "line_start", "line_end",
                )
            },
            "replaced_by": [item[0] for item in replaced_by],
            "current": not replaced_by,
        }

    return read_retry(reader)


def list_annotations(payload: dict[str, Any], limit: int) -> dict[str, Any]:
    """Every current note in creation order, which search answers without a query (owner-invoked;
    never auto-served)."""
    reject_unknown(payload, ())
    current = ("WHERE id NOT IN (SELECT replaces_annotation_notes_id FROM annotation_notes "
               "WHERE replaces_annotation_notes_id IS NOT NULL)")

    def reader(conn: Any) -> dict[str, Any]:
        rows = conn.execute(
            f"SELECT {', '.join(_STORED_COLUMNS)} FROM annotation_notes {current} ORDER BY created_at, id LIMIT ?",
            (limit,),
        ).fetchall()
        archived = conn.execute(
            "SELECT COUNT(DISTINCT replaces_annotation_notes_id) FROM annotation_notes "
            "WHERE replaces_annotation_notes_id IS NOT NULL"
        ).fetchone()[0]
        return {
            "status": "OK",
            "records": [dict(zip(_ANNOTATION_COLUMNS, row)) for row in rows],
            "count": conn.execute(f"SELECT COUNT(*) FROM annotation_notes {current}").fetchone()[0],
            "archived_count": archived,
        }

    return read_retry(reader)


def search_annotations(payload: dict[str, Any], limit: int) -> dict[str, Any]:
    """Lexical search only until annotation vectors exist; the gap is always disclosed."""
    reject_unknown(payload, {"query"})
    query = required_text(payload, "query")
    escaped = query.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")

    def reader(conn: Any) -> dict[str, Any]:
        rows = conn.execute(
            f"SELECT {', '.join(_STORED_COLUMNS)} FROM annotation_notes "
            "WHERE body LIKE ? ESCAPE '\\' ORDER BY created_at DESC, id LIMIT ?",
            (f"%{escaped}%", limit),
        ).fetchall()
        return {
            "status": "OK",
            "query": query,
            "records": [dict(zip(_ANNOTATION_COLUMNS, row)) for row in rows],
            "count": len(rows),
            "match_mode": "lexical",
            "vector_coverage": _vector_disclosure(conn),
        }

    return read_retry(reader)


def _memory_record(record: dict[str, Any]) -> dict[str, Any]:
    """Retrieval returns memory AS memory, labelled, never authority."""
    return {**record, "label": "memory"}


def _position_invalid(anchor: str) -> KaizenDenied:
    """A position naming no existing task, plan, or goal, whatever its prefix."""
    return KaizenDenied(
        "DENIED_ANNOTATION_POSITION_INVALID",
        {"id": anchor,
         "required_action": word('runtime.savmi.records.annotation_proximity_id', flag_id=flag('--id'))},
        exit_code=2,
    )


def _proximity_levels(conn: Any, anchor: str) -> list[tuple[str, str, str | None]]:
    """Resolve one work-axis position to ordered (level, target_type, target_id) rows.

    Nearest-first up the hierarchy: the anchored task, then its plan, then the goal, which only a goal anchor
    names, since nothing below a goal knows the goal. A level whose record cannot be derived is still
    reported, with a null target, so absence is disclosed rather than skipped. An anchor
    naming no existing task, plan, or goal is an invalid position.
    """
    task_id = plan_id = goal_id = None
    if anchor.startswith("t_"):
        row = conn.execute(
            "SELECT plan_id FROM tasks WHERE id=?", (anchor,)
        ).fetchone()
        if row is None:
            raise _position_invalid(anchor)
        task_id, plan_id = anchor, str(row[0])
    elif anchor.startswith("p_"):
        if conn.execute(
            "SELECT 1 FROM plans WHERE id=?", (anchor,)
        ).fetchone() is None:
            raise _position_invalid(anchor)
        plan_id = anchor
    elif anchor.startswith("g_"):
        if conn.execute(
            "SELECT 1 FROM goals WHERE id=?", (anchor,)
        ).fetchone() is None:
            raise _position_invalid(anchor)
        goal_id = anchor
    else:
        raise _position_invalid(anchor)
    levels: list[tuple[str, str, str | None]] = []
    if task_id is not None:
        levels.append(("task", "task", task_id))
    if plan_id is not None:
        levels.append(("plan", "plan", plan_id))
    levels.append(("goal", "goal", goal_id))
    return levels


def proximity_annotations(anchor: str, limit: int) -> dict[str, Any]:
    """Work-axis retrieval: nearest level first, most recent first within
    a level, bounded overall, with per-level omission disclosure."""

    def reader(conn: Any) -> dict[str, Any]:
        levels = _proximity_levels(conn, anchor)
        remaining = limit
        served_levels: list[dict[str, Any]] = []
        omitted_total = 0
        for level, target_type, target_id in levels:
            if target_id is None:
                served_levels.append({
                    "level": level, "target_type": target_type, "target_id": None,
                    "records": [], "count": 0, "total": 0, "omitted": 0,
                    "note": word('runtime.savmi.records.annotation_missing_level', level=word('area.' + f'{level}')),
                })
                continue
            rows = conn.execute(
                f"SELECT {', '.join(_STORED_COLUMNS)} FROM annotation_notes "
                "WHERE target_type=? AND target_id=? "
                "ORDER BY created_at DESC, id DESC",
                (target_type, target_id),
            ).fetchall()
            records: list[dict[str, Any]] = [dict(zip(_ANNOTATION_COLUMNS, row)) for row in rows]
            replaced = {r["replaces_annotation_id"] for r in records
                        if r["replaces_annotation_id"]}
            current = [r for r in records if r["id"] not in replaced]
            served = [_memory_record(r) for r in current[:max(remaining, 0)]]
            omitted = len(current) - len(served)
            omitted_total += omitted
            remaining -= len(served)
            served_levels.append({
                "level": level, "target_type": target_type, "target_id": target_id,
                "records": served, "count": len(served), "total": len(current),
                "omitted": omitted,
            })
        return {
            "status": "OK",
            "anchor": anchor,
            "ordering": word('runtime.savmi.records.annotation_work_order'),
            "levels": served_levels,
            "count": sum(entry["count"] for entry in served_levels),
            "limit": limit,
            "omitted_total": omitted_total,
            "authority": word('runtime.savmi.records.annotation_authority'),
            "vector_coverage": _vector_disclosure(conn),
        }

    return read_retry(reader)


def _code_position(match: str) -> tuple[str, int | None]:
    """Parse the ``path[:line]`` code-axis position, normalized to posix form."""
    raw = match.strip().replace("\\", "/")
    line: int | None = None
    if ":" in raw:
        head, _, tail = raw.rpartition(":")
        if tail.isdigit():
            raw, line = head, int(tail)
    raw = raw.strip("/")
    if not raw or raw.startswith("..") or raw.startswith("/") or ":" in raw:
        raise KaizenDenied(
            "DENIED_ANNOTATION_POSITION_INVALID",
            {"match": match,
             "required_action": word('runtime.savmi.records.annotation_code_position')},
            exit_code=2,
        )
    return raw, line


def code_axis_annotations(match: str, limit: int,
                          exclude_ids: set[str] | None = None) -> dict[str, Any]:
    """Code-axis retrieval by the locality of code notes: the exact noted line,
    then the same file, then the same directory. Directory proximity stops at
    the work root by construction: paths are stored work-root-relative and the
    directory bucket matches one literal directory prefix, never a parent walk
    into the tool root. ``exclude_ids`` deduplicates a combined dual-axis read;
    a note already served on the work axis is not repeated."""

    path, line = _code_position(match)
    directory = path.rsplit("/", 1)[0] if "/" in path else ""

    def reader(conn: Any) -> dict[str, Any]:
        if directory:
            candidates = (path, directory + "/%")
            where = "(target_id=? OR target_id LIKE ?)"
        else:
            # A top-level file's directory IS the work root: same-directory
            # means other top-level paths only, never a walk anywhere else.
            candidates = (path,)
            where = "(target_id=? OR target_id NOT LIKE '%/%')"
        rows = conn.execute(
            f"SELECT {', '.join(_STORED_COLUMNS)} FROM annotation_notes "
            f"WHERE target_type=? AND {where} "
            "ORDER BY created_at DESC, id DESC",
            (CODE_TARGET, *candidates),
        ).fetchall()
        buckets: dict[str, list[dict[str, Any]]] = {
            "exact_line": [], "same_file": [], "same_directory": [],
        }
        seen: set[str] = set(exclude_ids or ())
        for row in rows:
            record: dict[str, Any] = dict(zip(_ANNOTATION_COLUMNS, row))
            noted_path = record["target_id"]
            line_start, line_end = record["line_start"], record["line_end"]
            if record["id"] in seen:
                continue
            if directory and "/" in noted_path and noted_path.rsplit("/", 1)[0] != directory \
                    and noted_path != path:
                continue
            if noted_path == path and line is not None and line_start is not None \
                    and line_start <= line <= line_end:
                bucket = "exact_line"
            elif noted_path == path:
                bucket = "same_file"
            else:
                bucket = "same_directory"
            seen.add(record["id"])
            buckets[bucket].append(_memory_record(record))
        remaining = limit
        levels = []
        omitted_total = 0
        for name in ("exact_line", "same_file", "same_directory"):
            total = len(buckets[name])
            served = buckets[name][:max(remaining, 0)]
            omitted = total - len(served)
            omitted_total += omitted
            remaining -= len(served)
            levels.append({"level": name, "records": served, "count": len(served),
                           "total": total, "omitted": omitted})
        return {
            "status": "OK",
            "position": {"path": path, "line": line},
            "ordering": word('runtime.savmi.records.annotation_code_order'),
            "levels": levels,
            "count": sum(entry["count"] for entry in levels),
            "limit": limit,
            "omitted_total": omitted_total,
            "authority": word('runtime.savmi.records.annotation_authority'),
            "vector_coverage": _vector_disclosure(conn),
        }

    return read_retry(reader)


def dual_axis_annotations(anchor: str, match: str, limit: int) -> dict[str, Any]:
    """One combined read over both axes. A note is reachable from either axis
    and never duplicated when both are queried together: the work axis serves
    it and the code axis skips it by id."""
    work = proximity_annotations(anchor, limit)
    served = {record["id"] for level in work["levels"] for record in level["records"]}
    code = code_axis_annotations(match, limit, exclude_ids=served)
    return {
        "status": "OK",
        "anchor": anchor,
        "position": code["position"],
        "work_axis": work,
        "code_axis": code,
        "count": work["count"] + code["count"],
        "deduplicated_note": word('runtime.savmi.records.annotation_deduplicated'),
        "authority": word('runtime.savmi.records.annotation_authority'),
    }



__all__ = ['ANNOTATION_TARGETS', 'CODE_TARGET', 'OWNING_LAYERS', 'code_axis_annotations', 'dual_axis_annotations', 'list_annotations', 'proximity_annotations', 'read_annotation', 'search_annotations', 'write_annotation']

