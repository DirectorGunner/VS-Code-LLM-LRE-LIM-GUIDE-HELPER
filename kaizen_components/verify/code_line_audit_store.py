"""Transactional code audit normalized inventory and change-only history reconciliation."""

from __future__ import annotations

from kaizen_components import message_display as display

from kaizen_components.language_text import command, word
from collections import defaultdict
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import Any, Iterable

from kaizen_components.verify.code_line_audit_paths import validate_new_locations
from kaizen_components.verify.code_line_audit_scan import AuditedFile
from kaizen_components.verify.code_line_audit_scan import AuditError
from kaizen_components.db import write_tx

# Key carrying the code-vector shard-maintenance effects out of `reconcile_inventory`'s return dict, alongside
# the published counts rather than instead of them. Private because the caller MUST pop it before the
# payload is serialized: `output.py` emits with no `default=` handler, so a set here is a TypeError,
# and `eligible_file_ids` is every eligible file in the database, not only this scan's churn. Named
# once so the producer, the consumer, and their tests cannot drift apart on a bare string.
MAINTENANCE_EFFECTS = "_maintenance_effects"
_FILE_METRIC_COLUMNS = (
    "total_line_count", "comment_docstring_line_count", "code_line_count",
    "blank_line_count", "longest_line_characters", "token_count",
)


@dataclass(frozen=True)
class _ExistingFile:
    file_id: int
    directory_id: int
    path: str
    filename: str
    total: int
    comments: int
    code: int
    blank: int
    longest: int
    tokens: int
    sha256: str
    last_checked: str

    @property
    def full_path(self) -> str:
        return f"{self.path}/{self.filename}" if self.path else self.filename


def _next_id(conn: Any, table: str, column: str) -> int:
    return int(conn.execute(f"SELECT COALESCE(MAX({column}), 0) + 1 FROM {table}").fetchone()[0])


def _next_unissued_id(conn: Any, column: str, table: str, id_column: str) -> int:
    """Allocate above the highest id ever issued, which the state row keeps: these rows hard-delete, so
    MAX falls and would reissue freed ids to unrelated content. The live maximum still counts, because a
    database written before that column existed carries a zero there above populated rows."""
    stored = conn.execute(
        f"SELECT {column} FROM verification_code_inventory_state WHERE state_id=1"
    ).fetchone()
    return max(int(stored[0]) + 1, _next_id(conn, table, id_column))


def _next_file_id(conn: Any) -> int:
    """A retired file id must not return either. Its exposure is not the vector plane, a stale
    ``code_vector_file_status`` row is caught by ``source_sha256`` against the control content hash
    (``code_vectors/maintenance.py:261``), but the append-only archive, whose ``former_file_id``
    is a file's durable identity and which nothing deletes from, so a reissued id merges two unrelated
    files' histories under one key permanently and no sweep can unpick it."""
    return _next_unissued_id(conn, "highest_file_id", "verification_code_files", "file_id")


def _parts(path: str) -> tuple[str, ...]:
    return tuple(part for part in path.split("/") if part)


def _directory_paths(records: Iterable[AuditedFile]) -> set[str]:
    paths = {""}
    for record in records:
        parts = _parts(record.directory_path)
        paths.update("/".join(parts[:index]) for index in range(1, len(parts) + 1))
    return paths


def _file_rows(conn: Any) -> list[_ExistingFile]:
    metrics = ",".join(f"f.{column}" for column in _FILE_METRIC_COLUMNS)
    rows = conn.execute(
        f"SELECT f.file_id,f.directory_id,d.path,f.filename,{metrics},f.content_sha256,f.last_checked "
        "FROM verification_code_files f JOIN verification_code_directories d ON d.directory_id=f.directory_id "
        "ORDER BY f.file_id"
    ).fetchall()
    return [_ExistingFile(int(row[0]), int(row[1]), *row[2:]) for row in rows]


def _directory_signatures(
    paths: Iterable[str],
    files: Iterable[tuple[str, str]],
) -> dict[str, tuple[tuple[str, str], ...]]:
    pairs = tuple(files)
    result: dict[str, tuple[tuple[str, str], ...]] = {}
    for path in paths:
        prefix = path + "/" if path else ""
        members = sorted(
            (full[len(prefix):], sha256)
            for full, sha256 in pairs
            if full.startswith(prefix)
        )
        if members:
            result[path] = tuple(members)
    return result


def _infer_directory_moves(
    old_paths: set[str],
    new_paths: set[str],
    old_files: Iterable[_ExistingFile],
    records: Iterable[AuditedFile],
    explicit: dict[str, str],
) -> dict[str, str]:
    moves = {
        old: new
        for old, new in explicit.items()
        if old in old_paths and new in new_paths and old != new
    }
    unmatched_old = old_paths - new_paths - set(moves)
    # The workspace root is directory 1 in every inventory, so no stored directory moves into it.
    unmatched_new = new_paths - old_paths - set(moves.values()) - {""}
    old_signatures = _directory_signatures(
        unmatched_old,
        ((row.full_path, row.sha256) for row in old_files),
    )
    new_signatures = _directory_signatures(
        unmatched_new,
        ((row.relative_file, row.content_sha256) for row in records),
    )
    old_by_signature: dict[tuple[tuple[str, str], ...], list[str]] = defaultdict(list)
    new_by_signature: dict[tuple[tuple[str, str], ...], list[str]] = defaultdict(list)
    for path, signature in old_signatures.items():
        old_by_signature[signature].append(path)
    for path, signature in new_signatures.items():
        new_by_signature[signature].append(path)
    for signature, candidates in old_by_signature.items():
        destinations = new_by_signature.get(signature, [])
        if len(candidates) == len(destinations) == 1:
            moves[candidates[0]] = destinations[0]
    if len(set(moves.values())) != len(moves):
        raise display.exception(AuditError, 'core.verify.audit_errors.inventory.directory_moves')
    return moves


def _directory_kind(old: str, new: str) -> str:
    old_parent, old_name = str(PurePosixPath(old).parent), PurePosixPath(old).name
    new_parent, new_name = str(PurePosixPath(new).parent), PurePosixPath(new).name
    old_parent = "" if old_parent == "." else old_parent
    new_parent = "" if new_parent == "." else new_parent
    if old_parent == new_parent:
        return "rename"
    return "move" if old_name == new_name else "move_and_rename"


def _reconcile_directories(
    conn: Any,
    desired_paths: set[str],
    old_files: list[_ExistingFile],
    records: tuple[AuditedFile, ...],
    full: bool,
    explicit: dict[str, str],
    checked_at: str,
) -> tuple[dict[str, int], dict[str, str]]:
    existing = {
        str(row[1]): int(row[0])
        for row in conn.execute("SELECT directory_id,path FROM verification_code_directories").fetchall()
    }
    conn.execute(
        "INSERT OR IGNORE INTO verification_code_directories "
        "(directory_id,parent_directory_id,path,path_casefold,name,name_casefold,updated_at) "
        "VALUES (1,NULL,'','','','',?)",
        (checked_at,),
    )
    existing[""] = 1
    # Every stored directory but the workspace root, which stays directory 1 and never moves or retires.
    old_paths = {path for path in existing if path}
    moves = _infer_directory_moves(old_paths, desired_paths, old_files, records, explicit) if full else {}
    reverse_moves = {new: old for old, new in moves.items()}
    assigned: dict[str, int] = {"": 1}
    for path in sorted(desired_paths, key=lambda value: (len(_parts(value)), value.casefold(), value)):
        if not path:
            continue
        source = reverse_moves.get(path, path)
        if source in existing:
            assigned[path] = existing[source]
        else:
            assigned[path] = _next_id(conn, "verification_code_directories", "directory_id")
            existing[source] = assigned[path]
            conn.execute(
                "INSERT INTO verification_code_directories "
                "(directory_id,parent_directory_id,path,path_casefold,name,name_casefold,updated_at) "
                "VALUES (?,?,?,?,?,?,?)",
                (assigned[path], 1, f"__audit_new__/{assigned[path]}", f"__audit_new__/{assigned[path]}",
                 f"__audit_new__{assigned[path]}", f"__audit_new__{assigned[path]}", checked_at),
            )
    if full:
        for path in sorted(old_paths, key=lambda value: (-len(_parts(value)), value)):
            directory_id = existing[path]
            conn.execute(
                "UPDATE verification_code_directories SET parent_directory_id=1,path=?,path_casefold=?,"
                "name=?,name_casefold=?,updated_at=? WHERE directory_id=?",
                (f"__audit_old__/{directory_id}", f"__audit_old__/{directory_id}",
                 f"__audit_old__{directory_id}", f"__audit_old__{directory_id}", checked_at, directory_id),
            )
    history_id = _next_id(conn, "verification_code_directory_history", "directory_history_id")
    for path in sorted(desired_paths, key=lambda value: (len(_parts(value)), value.casefold(), value)):
        if not path:
            continue
        parent_path = str(PurePosixPath(path).parent)
        parent_path = "" if parent_path == "." else parent_path
        name = PurePosixPath(path).name
        conn.execute(
            "UPDATE verification_code_directories SET parent_directory_id=?,path=?,path_casefold=?,"
            "name=?,name_casefold=?,updated_at=? WHERE directory_id=?",
            (assigned[parent_path], path, path.casefold(), name, name.casefold(), checked_at, assigned[path]),
        )
        old = reverse_moves.get(path)
        if old is not None:
            conn.execute(
                "INSERT INTO verification_code_directory_history "
                "(directory_history_id,former_directory_id,change_kind,old_path,new_path,changed_at) "
                "VALUES (?,?,?,?,?,?)",
                (history_id, assigned[path], _directory_kind(old, path), old, path, checked_at),
            )
            history_id += 1
    if full:
        retained_source_paths = set(reverse_moves.values()) | (old_paths & desired_paths)
        for old_path in sorted(old_paths - retained_source_paths, key=lambda value: (-len(_parts(value)), value)):
            directory_id = existing[old_path]
            conn.execute(
                "INSERT INTO verification_code_directory_history "
                "(directory_history_id,former_directory_id,change_kind,old_path,new_path,changed_at) "
                "VALUES (?,?, 'deleted', ?, NULL, ?)",
                (history_id, directory_id, old_path, checked_at),
            )
            history_id += 1
            conn.execute("DELETE FROM verification_code_directories WHERE directory_id=?", (directory_id,))
    return assigned, moves


def _mapped_location(full_path: str, directory_moves: dict[str, str]) -> str:
    for old, new in sorted(directory_moves.items(), key=lambda item: -len(_parts(item[0]))):
        if full_path == old or full_path.startswith(old + "/"):
            return new + full_path[len(old):]
    return full_path


def _match_files(
    old_files: list[_ExistingFile],
    records: tuple[AuditedFile, ...],
    directory_moves: dict[str, str],
    explicit: dict[str, str],
    *,
    full: bool,
    declared: bool = False,
) -> tuple[dict[int, AuditedFile], list[_ExistingFile], list[AuditedFile]]:
    old_by_path = {row.full_path.casefold(): row for row in old_files}
    new_by_path = {row.relative_file.casefold(): row for row in records}
    matches: dict[int, AuditedFile] = {}
    used_new: set[str] = set()
    for old in old_files:
        destination = explicit.get(old.full_path, _mapped_location(old.full_path, directory_moves))
        record = new_by_path.get(destination.casefold())
        if record is not None:
            matches[old.file_id] = record
            used_new.add(record.relative_file.casefold())
    if full:
        old_hashes: dict[str, list[_ExistingFile]] = defaultdict(list)
        new_hashes: dict[str, list[AuditedFile]] = defaultdict(list)
        for old in old_files:
            if old.file_id not in matches:
                old_hashes[old.sha256].append(old)
        for record in records:
            if record.relative_file.casefold() not in used_new:
                new_hashes[record.content_sha256].append(record)
        for sha256 in sorted(set(old_hashes) & set(new_hashes)):
            old_group, new_group = old_hashes[sha256], new_hashes[sha256]
            if len(old_group) != 1 or len(new_group) != 1:
                raise display.exception(AuditError, 'core.verify.audit_errors.inventory.ambiguous', hash=display.capture(sha256), field=display.capture(display.text('field.relocations')))
            matches[old_group[0].file_id] = new_group[0]
            used_new.add(new_group[0].relative_file.casefold())
    removed = [row for row in old_files if row.file_id not in matches]
    added = [row for row in records if row.relative_file.casefold() not in used_new]
    if full and removed and added and not declared:
        raise display.exception(AuditError, 'core.verify.audit_errors.inventory.unmatched', field=display.capture(display.text('field.relocations')))
    return matches, removed, added


def _archive_file(conn: Any, row: _ExistingFile, kind: str, archived_at: str, history_id: int) -> None:
    metrics = ",".join(_FILE_METRIC_COLUMNS)
    conn.execute(
        "INSERT INTO verification_code_file_history "
        f"(file_history_id,former_file_id,change_kind,path,filename,{metrics},"
        "content_sha256,last_checked,archived_at) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (history_id, row.file_id, kind, row.path, row.filename, row.total, row.comments, row.code,
         row.blank, row.longest, row.tokens, row.sha256, row.last_checked, archived_at),
    )


def _remove_file(conn: Any, row: _ExistingFile, archived_at: str, history_id: int,
                 invalidated_file_sink: set[int]) -> None:
    _archive_file(conn, row, "deleted", archived_at, history_id)
    invalidated_file_sink.add(row.file_id)
    conn.execute("DELETE FROM verification_code_files WHERE file_id=?", (row.file_id,))


def _location_kind(old: _ExistingFile, record: AuditedFile, directory_moves: dict[str, str]) -> str:
    if old.path == record.directory_path:
        return "rename"
    if old.filename != record.filename:
        return "move_and_rename"
    if any(old.path == source or old.path.startswith(source + "/") for source in directory_moves):
        mapped_kind = _directory_kind(old.path, record.directory_path)
        return "directory_rename" if mapped_kind == "rename" else "directory_move"
    return "move"


def reconcile_inventory(
    records: tuple[AuditedFile, ...],
    *,
    full_scan: bool,
    checked_at: str,
    relocations: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Atomically reconcile one complete or targeted code audit scan into current/history tables.

    Returns the published counts plus one `MAINTENANCE_EFFECTS` entry: the derived-plane consequences
    of this reconcile, which only the transaction knows. The code-vector shard maintenance reads
    exactly four keys (the invalidated file ids, whether a running build must be interrupted, this
    scan's timestamp, and the whole-corpus eligible file set its profile-count refresh expects) and
    there is no second place that can recover the first two: a file row carries no record of having
    changed, so anything reading afterwards sees only the result, never the difference.
    """

    paths = [record.relative_file.casefold() for record in records]
    if len(paths) != len(set(paths)):
        raise display.exception(AuditError, 'core.verify.audit_errors.inventory.collision')
    unmeasured = [record.relative_file for record in records if record.token_count is None]
    if unmeasured:
        raise AuditError(
            f"{len(unmeasured)} audited files carry no token count, the first being "
            f"{unmeasured[0]}; the inventory records every per-file metric or none",
            required_action=word('operation.verify.audit.tokenizer_required', command_verify_audit_lint=command('verify', 'audit', 'lint')),
        )
    explicit = dict(relocations or {})
    # A declared list, even empty, records every other unmatched file as a deletion or an addition.
    declared = relocations is not None

    def operation(conn: Any, _attempt: int) -> dict[str, object]:
        invalidated_file_ids: set[int] = set()
        conn.execute(
            "INSERT OR IGNORE INTO verification_code_inventory_state "
            "(state_id,inventory_revision,updated_at) VALUES (1,0,?)",
            (checked_at,),
        )
        old_files = _file_rows(conn)
        existing_directories = {
            str(row[0]).casefold()
            for row in conn.execute("SELECT path FROM verification_code_directories").fetchall()
        }
        desired_dirs = _directory_paths(records)
        directories, directory_moves = _reconcile_directories(
            conn, desired_dirs, old_files, records, full_scan, explicit, checked_at,
        )
        matches, removed, added = _match_files(
            old_files, records, directory_moves, explicit, full=full_scan, declared=declared,
        )
        validate_new_locations(
            records=records,
            old_files=old_files,
            matches=matches,
            existing_directories=existing_directories,
        )
        next_file_id = _next_file_id(conn)
        file_history_id = _next_id(conn, "verification_code_file_history", "file_history_id")
        location_history_id = _next_id(
            conn, "verification_code_file_location_history", "file_location_history_id",
        )
        changed, moved = 0, 0
        revision_change = bool(added or (removed if full_scan else []))
        for old in old_files:
            record = matches.get(old.file_id)
            if record is None:
                continue
            content_changed = old.sha256 != record.content_sha256
            location_changed = old.path != record.directory_path or old.filename != record.filename
            if content_changed:
                _archive_file(conn, old, "content", checked_at, file_history_id)
                file_history_id += 1
                invalidated_file_ids.add(old.file_id)
                changed += 1
                revision_change = True
            if location_changed:
                conn.execute(
                    "INSERT INTO verification_code_file_location_history "
                    "(file_location_history_id,former_file_id,change_kind,old_path,old_filename,"
                    "new_path,new_filename,changed_at) VALUES (?,?,?,?,?,?,?,?)",
                    (location_history_id, old.file_id, _location_kind(old, record, directory_moves),
                     old.path, old.filename, record.directory_path, record.filename, checked_at),
                )
                location_history_id += 1
                moved += 1
            conn.execute(
                "UPDATE verification_code_files SET directory_id=?,filename=?,filename_casefold=?,"
                + ",".join(f"{column}=?" for column in _FILE_METRIC_COLUMNS)
                + ",content_sha256=?,last_checked=? WHERE file_id=?",
                (directories[record.directory_path], record.filename, record.filename.casefold(),
                 record.total_line_count, record.comment_docstring_line_count, record.code_line_count,
                 record.blank_line_count, record.longest_line_characters, record.token_count,
                 record.content_sha256, checked_at, old.file_id),
            )
        for record in added:
            file_id, next_file_id = next_file_id, next_file_id + 1
            conn.execute(
                "INSERT INTO verification_code_files "
                "(file_id,directory_id,filename,filename_casefold,"
                + ",".join(_FILE_METRIC_COLUMNS)
                + ",content_sha256,last_checked) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                (file_id, directories[record.directory_path], record.filename, record.filename.casefold(),
                 record.total_line_count, record.comment_docstring_line_count, record.code_line_count,
                 record.blank_line_count, record.longest_line_characters, record.token_count,
                 record.content_sha256, checked_at),
            )
        deleted = removed if full_scan else []
        for old in deleted:
            _remove_file(conn, old, checked_at, file_history_id, invalidated_file_ids)
            file_history_id += 1
        state = conn.execute(
            "SELECT inventory_revision,highest_file_id "
            "FROM verification_code_inventory_state WHERE state_id=1"
        ).fetchone()
        revision = int(state[0]) + int(revision_change)
        # next_file_id - 1 is the highest id this transaction issued, or its seed when it issued none.
        highest_file_id = max(int(state[1]), next_file_id - 1)
        if revision_change or highest_file_id > int(state[1]):
            conn.execute(
                "UPDATE verification_code_inventory_state SET inventory_revision=?,"
                "highest_file_id=?,updated_at=? WHERE state_id=1",
                (revision, highest_file_id, checked_at),
            )
        # Whole-corpus, never scope-narrowed even on a targeted scan: the shard's profile rows carry a
        # whole-corpus expectation, so a subset count would report the corpus as short of vectors it
        # was never asked to hold. The eligibility test is the one the capacity projection already
        # runs (`code_vectors/capacity.py`), so the files the build walks and the expectation
        # maintenance writes cannot diverge.
        eligible_file_ids = {
            int(row[0]) for row in conn.execute(
                "SELECT file_id FROM verification_code_files WHERE total_line_count > blank_line_count"
            ).fetchall()
        }
        return {
            "rows": len(records),
            "added": len(added),
            "changed": changed,
            "moved": moved,
            "deleted": len(deleted),
            "inventory_revision": revision,
            "full_scan": full_scan,
            MAINTENANCE_EFFECTS: {
                "invalidated_file_ids": invalidated_file_ids,
                # The same fact that advanced the revision above: a build fenced to the old revision
                # is now building against an inventory that no longer exists.
                "interrupt": revision_change,
                "checked_at": checked_at,
                "eligible_file_ids": eligible_file_ids,
            },
        }

    return write_tx(operation)
