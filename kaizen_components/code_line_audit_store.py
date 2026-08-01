"""Transactional Q11 normalized inventory and change-only history reconciliation."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from difflib import SequenceMatcher
from pathlib import PurePosixPath
from typing import Any, Iterable

from .code_line_audit_paths import validate_new_locations
from .code_line_audit_scan import AuditedFile, AuditError, CodeLine
from .db import write_tx

# Key carrying the Q12 shard-maintenance effects out of `reconcile_inventory`'s return dict, alongside
# the published counts rather than instead of them. Private because the caller MUST pop it before the
# payload is serialized: `output.py` emits with no `default=` handler, so a set here is a TypeError,
# and `eligible_file_ids` is every eligible file in the database, not only this scan's churn. Named
# once so the producer, the consumer, and their tests cannot drift apart on a bare string.
MAINTENANCE_EFFECTS = "_maintenance_effects"


@dataclass(frozen=True)
class _ExistingFile:
    file_id: int
    directory_id: int
    path: str
    filename: str
    total: int
    comments: int
    code: int
    sha256: str
    metrics_version: int
    last_checked: str

    @property
    def full_path(self) -> str:
        return f"{self.path}/{self.filename}" if self.path else self.filename


def _next_id(conn: Any, table: str, column: str) -> int:
    return int(conn.execute(f"SELECT COALESCE(MAX({column}), 0) + 1 FROM {table}").fetchone()[0])


def _next_watermarked_id(conn: Any, column: str, table: str, id_column: str) -> int:
    """Allocate above the durable watermark: these rows hard-delete, so MAX falls and reissues freed
    ids to unrelated content. The live maximum still counts, because a database written before the
    watermark column existed carries a zero watermark above populated rows."""
    stored = conn.execute(
        f"SELECT {column} FROM verification_code_inventory_state WHERE state_id=1"
    ).fetchone()
    return max(int(stored[0]) + 1, _next_id(conn, table, id_column))


def _next_line_id(conn: Any) -> int:
    return _next_watermarked_id(conn, "line_id_watermark", "verification_code_lines", "line_id")


def _next_file_id(conn: Any) -> int:
    """A retired file id must not return either. Its exposure is not the vector plane -- a stale
    ``code_vector_file_status`` row is caught by ``source_sha256`` against the control content hash
    (``code_vectors/maintenance.py:261``) -- but the append-only archive, whose ``former_file_id``
    is a file's durable identity and which nothing deletes from, so a reissued id merges two unrelated
    files' histories under one key permanently and no sweep can unpick it."""
    return _next_watermarked_id(conn, "file_id_watermark", "verification_code_files", "file_id")


def _parts(path: str) -> tuple[str, ...]:
    return tuple(part for part in path.split("/") if part)


def _directory_paths(records: Iterable[AuditedFile]) -> set[str]:
    paths = {""}
    for record in records:
        parts = _parts(record.directory_path)
        paths.update("/".join(parts[:index]) for index in range(1, len(parts) + 1))
    return paths


def _file_rows(conn: Any, workspace_prefix: str, *, full: bool) -> list[_ExistingFile]:
    where = ""
    params: tuple[object, ...] = ()
    if full:
        where = "WHERE d.path = ? OR d.path LIKE ?"
        params = (workspace_prefix, workspace_prefix + "/%")
    rows = conn.execute(
        "SELECT f.file_id,f.directory_id,d.path,f.filename,f.total_line_count,"
        "f.comment_docstring_line_count,f.code_line_count,f.content_sha256,f.metrics_version,f.last_checked "
        "FROM verification_code_files f JOIN verification_code_directories d ON d.directory_id=f.directory_id "
        f"{where} ORDER BY f.file_id",
        params,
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
    unmatched_new = new_paths - old_paths - set(moves.values())
    old_signatures = _directory_signatures(
        unmatched_old,
        ((row.full_path, row.sha256) for row in old_files),
    )
    new_signatures = _directory_signatures(
        unmatched_new,
        ((row.devroot_relative_file, row.content_sha256) for row in records),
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
        raise AuditError("directory relocation mappings are not one-to-one")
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
    workspace_prefix: str,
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
    scoped_old = {
        path for path in existing
        if path == workspace_prefix or path.startswith(workspace_prefix + "/")
    }
    moves = _infer_directory_moves(scoped_old, desired_paths, old_files, records, explicit) if full else {}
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
                (assigned[path], 1, f"__q11_new__/{assigned[path]}", f"__q11_new__/{assigned[path]}",
                 f"__q11_new__{assigned[path]}", f"__q11_new__{assigned[path]}", checked_at),
            )
    if full:
        for path in sorted(scoped_old, key=lambda value: (-len(_parts(value)), value)):
            directory_id = existing[path]
            conn.execute(
                "UPDATE verification_code_directories SET parent_directory_id=1,path=?,path_casefold=?,"
                "name=?,name_casefold=?,updated_at=? WHERE directory_id=?",
                (f"__q11_old__/{directory_id}", f"__q11_old__/{directory_id}",
                 f"__q11_old__{directory_id}", f"__q11_old__{directory_id}", checked_at, directory_id),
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
        retained_source_paths = set(reverse_moves.values()) | (scoped_old & desired_paths)
        for old_path in sorted(scoped_old - retained_source_paths, key=lambda value: (-len(_parts(value)), value)):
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
) -> tuple[dict[int, AuditedFile], list[_ExistingFile], list[AuditedFile]]:
    old_by_path = {row.full_path.casefold(): row for row in old_files}
    new_by_path = {row.devroot_relative_file.casefold(): row for row in records}
    matches: dict[int, AuditedFile] = {}
    used_new: set[str] = set()
    for old in old_files:
        destination = explicit.get(old.full_path, _mapped_location(old.full_path, directory_moves))
        record = new_by_path.get(destination.casefold())
        if record is not None:
            matches[old.file_id] = record
            used_new.add(record.devroot_relative_file.casefold())
    if full:
        old_hashes: dict[str, list[_ExistingFile]] = defaultdict(list)
        new_hashes: dict[str, list[AuditedFile]] = defaultdict(list)
        for old in old_files:
            if old.file_id not in matches:
                old_hashes[old.sha256].append(old)
        for record in records:
            if record.devroot_relative_file.casefold() not in used_new:
                new_hashes[record.content_sha256].append(record)
        for sha256 in sorted(set(old_hashes) & set(new_hashes)):
            old_group, new_group = old_hashes[sha256], new_hashes[sha256]
            if len(old_group) != 1 or len(new_group) != 1:
                raise AuditError(
                    f"ambiguous content relocation for SHA-256 {sha256}; provide explicit old=new mappings"
                )
            matches[old_group[0].file_id] = new_group[0]
            used_new.add(new_group[0].devroot_relative_file.casefold())
    removed = [row for row in old_files if row.file_id not in matches]
    added = [row for row in records if row.devroot_relative_file.casefold() not in used_new]
    if full and removed and added:
        raise AuditError(
            "simultaneous unmatched deletions and additions could be moved-and-edited files; "
            "provide explicit old=new relocation mappings"
        )
    return matches, removed, added


def _archive_file(conn: Any, row: _ExistingFile, kind: str, archived_at: str, history_id: int) -> None:
    conn.execute(
        "INSERT INTO verification_code_file_history "
        "(file_history_id,former_file_id,change_kind,path,filename,total_line_count,"
        "comment_docstring_line_count,code_line_count,content_sha256,metrics_version,last_checked,archived_at) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
        (history_id, row.file_id, kind, row.path, row.filename, row.total, row.comments, row.code,
         row.sha256, row.metrics_version, row.last_checked, archived_at),
    )


def _reconcile_lines(conn: Any, file_id: int, lines: tuple[CodeLine, ...], next_line_id: int,
                     removed_line_sink: set[int]) -> int:
    old = conn.execute(
        "SELECT line_id,content_sha256 FROM verification_code_lines WHERE file_id=? ORDER BY line_number",
        (file_id,),
    ).fetchall()
    matcher = SequenceMatcher(None, [str(row[1]) for row in old], [line.sha256 for line in lines], autojunk=False)
    preserved: dict[int, int] = {}
    for block in matcher.get_matching_blocks():
        for offset in range(block.size):
            preserved[block.b + offset] = int(old[block.a + offset][0])
    removed_line_sink.update({int(row[0]) for row in old} - set(preserved.values()))
    conn.execute("DELETE FROM verification_code_lines WHERE file_id=?", (file_id,))
    for index, line in enumerate(lines):
        line_id = preserved.get(index)
        if line_id is None:
            line_id, next_line_id = next_line_id, next_line_id + 1
        conn.execute(
            "INSERT INTO verification_code_lines "
            "(line_id,file_id,line_number,content_sha256,character_count,is_blank,is_comment_docstring,is_code) "
            "VALUES (?,?,?,?,?,?,?,?)",
            (line_id, file_id, line.number, line.sha256, line.character_count, int(line.blank),
             int(line.comment_or_docstring), int(line.code)),
        )
    return next_line_id


def _remove_file(conn: Any, row: _ExistingFile, archived_at: str, history_id: int,
                 removed_line_sink: set[int], invalidated_file_sink: set[int]) -> None:
    _archive_file(conn, row, "deleted", archived_at, history_id)
    removed_line_sink.update(int(value[0]) for value in conn.execute(
        "SELECT line_id FROM verification_code_lines WHERE file_id=?", (row.file_id,),
    ).fetchall())
    invalidated_file_sink.add(row.file_id)
    conn.execute("DELETE FROM verification_code_lines WHERE file_id=?", (row.file_id,))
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
    workspace_prefix: str,
    full_scan: bool,
    checked_at: str,
    relocations: dict[str, str] | None = None,
) -> dict[str, object]:
    """Atomically reconcile one complete or targeted Q11 scan into current/history tables.

    Returns the published counts plus one `MAINTENANCE_EFFECTS` entry: the derived-plane consequences
    of this reconcile, which the transaction already knows and used to discard. Q12's shard maintenance
    reads exactly six keys -- the retired line ids, the invalidated file ids, whether a running build
    must be interrupted, this scan's timestamp, and the two whole-corpus counts its profile-count
    refresh expects -- and there is no second place that can recover them: the line rows are gone by
    the time this returns, so anything reading afterwards sees only the result, never the difference.
    """

    paths = [record.devroot_relative_file.casefold() for record in records]
    if len(paths) != len(set(paths)):
        raise AuditError("audit contains a cross-platform case-folded path collision")
    explicit = dict(relocations or {})

    def operation(conn: Any, _attempt: int) -> dict[str, object]:
        removed_line_ids: set[int] = set()
        invalidated_file_ids: set[int] = set()
        conn.execute(
            "INSERT OR IGNORE INTO verification_code_inventory_state "
            "(state_id,inventory_revision,updated_at) VALUES (1,0,?)",
            (checked_at,),
        )
        old_files = _file_rows(conn, workspace_prefix, full=full_scan)
        existing_directories = {
            str(row[0]).casefold()
            for row in conn.execute("SELECT path FROM verification_code_directories").fetchall()
        }
        desired_dirs = _directory_paths(records)
        directories, directory_moves = _reconcile_directories(
            conn, desired_dirs, old_files, records, workspace_prefix, full_scan, explicit, checked_at,
        )
        matches, removed, added = _match_files(
            old_files, records, directory_moves, explicit, full=full_scan,
        )
        validate_new_locations(
            conn,
            records=records,
            old_files=old_files,
            matches=matches,
            existing_directories=existing_directories,
        )
        next_file_id = _next_file_id(conn)
        next_line_id = _next_line_id(conn)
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
            metrics_changed = old.metrics_version != record.metrics_version
            location_changed = old.path != record.directory_path or old.filename != record.filename
            if content_changed or metrics_changed:
                kind = "content_and_metrics" if content_changed and metrics_changed else "content" if content_changed else "metrics"
                _archive_file(conn, old, kind, checked_at, file_history_id)
                file_history_id += 1
                next_line_id = _reconcile_lines(conn, old.file_id, record.lines, next_line_id, removed_line_ids)
                if content_changed:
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
                "total_line_count=?,comment_docstring_line_count=?,code_line_count=?,content_sha256=?,"
                "metrics_version=?,last_checked=? WHERE file_id=?",
                (directories[record.directory_path], record.filename, record.filename.casefold(),
                 record.total_line_count, record.comment_docstring_line_count, record.code_line_count,
                 record.content_sha256, record.metrics_version, checked_at, old.file_id),
            )
        for record in added:
            file_id, next_file_id = next_file_id, next_file_id + 1
            conn.execute(
                "INSERT INTO verification_code_files "
                "(file_id,directory_id,filename,filename_casefold,total_line_count,"
                "comment_docstring_line_count,code_line_count,content_sha256,metrics_version,last_checked) "
                "VALUES (?,?,?,?,?,?,?,?,?,?)",
                (file_id, directories[record.directory_path], record.filename, record.filename.casefold(),
                 record.total_line_count, record.comment_docstring_line_count, record.code_line_count,
                 record.content_sha256, record.metrics_version, checked_at),
            )
            next_line_id = _reconcile_lines(conn, file_id, record.lines, next_line_id, removed_line_ids)
        deleted = removed if full_scan else []
        for old in deleted:
            _remove_file(conn, old, checked_at, file_history_id, removed_line_ids, invalidated_file_ids)
            file_history_id += 1
        state = conn.execute(
            "SELECT inventory_revision,line_id_watermark,file_id_watermark "
            "FROM verification_code_inventory_state WHERE state_id=1"
        ).fetchone()
        revision = int(state[0]) + int(revision_change)
        # next_*_id - 1 is the highest id this transaction issued, or its seed when it issued none.
        line_watermark = max(int(state[1]), next_line_id - 1)
        file_watermark = max(int(state[2]), next_file_id - 1)
        if revision_change or line_watermark > int(state[1]) or file_watermark > int(state[2]):
            conn.execute(
                "UPDATE verification_code_inventory_state SET inventory_revision=?,"
                "line_id_watermark=?,file_id_watermark=?,updated_at=? WHERE state_id=1",
                (revision, line_watermark, file_watermark, checked_at),
            )
        # Whole-corpus, never scope-narrowed even on a targeted scan: the shard's profile rows carry a
        # whole-corpus expectation, so a subset count would report the corpus as short of vectors it
        # was never asked to hold. Both queries are the ones the capacity projection already runs
        # (`code_vectors/capacity.py`), so the eligibility test the build walks and the expectation
        # maintenance writes cannot diverge.
        eligible_file_ids = {
            int(row[0]) for row in conn.execute(
                "SELECT f.file_id FROM verification_code_files f WHERE EXISTS "
                "(SELECT 1 FROM verification_code_lines l WHERE l.file_id=f.file_id AND l.is_blank=0)"
            ).fetchall()
        }
        nonblank_line_count = int(conn.execute(
            "SELECT COUNT(*) FROM verification_code_lines WHERE is_blank=0"
        ).fetchone()[0])
        return {
            "rows": len(records),
            "added": len(added),
            "changed": changed,
            "moved": moved,
            "deleted": len(deleted),
            "inventory_revision": revision,
            "full_scan": full_scan,
            MAINTENANCE_EFFECTS: {
                "removed_line_ids": removed_line_ids,
                "invalidated_file_ids": invalidated_file_ids,
                # The same fact that advanced the revision above: a build fenced to the old revision
                # is now building against an inventory that no longer exists.
                "interrupt": revision_change,
                "checked_at": checked_at,
                "eligible_file_ids": eligible_file_ids,
                "nonblank_line_count": nonblank_line_count,
            },
        }

    return write_tx(operation)
