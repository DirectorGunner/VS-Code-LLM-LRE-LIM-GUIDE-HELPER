"""File selection, status and chunk commits of code-vector generation: the sources in scope, their verification and the fenced batches."""

from __future__ import annotations

from kaizen_components import message_display as display
from .profiles import _audit_command, _rebuild_command, _build_denial

import hashlib
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, NoReturn

from .embedding import FILE_CONTEXT_LIMIT, source_path
from .capacity import SCOPED_ORDER, scope_clause
from .chunking import chunk_source
from .profiles import _guarded
from ..db import read_retry
from .. import vector_store, vector_store_maintenance


@dataclass(frozen=True)
class _FileSource:
    file_id: int
    path: str
    filename: str
    sha256: str

    @property
    def relative_file(self) -> str:
        return f"{self.path}/{self.filename}" if self.path else self.filename


def selected_file_ids(path_prefix: str | None, max_files: int | None) -> set[int] | None:
    """The first ``max_files`` eligible files in scope, or None when the run is uncapped.

    Mirrors the ordering and eligibility test the capacity projection counts, so the file pass,
    the chunk pass, and the approved projection all cover exactly the same files."""

    if max_files is None:
        return None
    clause, params = scope_clause(path_prefix)
    rows = read_retry(lambda conn: conn.execute(
        "SELECT f.file_id FROM verification_code_files f "
        "JOIN verification_code_directories d ON d.directory_id=f.directory_id "
        f"WHERE f.total_line_count>f.blank_line_count{clause} {SCOPED_ORDER}",
        params,
    ).fetchall())
    return {int(row[0]) for row in rows[:max_files]}


def _files_in_scope(
    *, path_prefix: str | None = None, selected: set[int] | None = None
) -> list[_FileSource]:
    """Every in-scope file, in the order the capacity projection counted them."""

    clause, params = scope_clause(path_prefix)
    return [
        source for source in read_retry(lambda conn: [
            _FileSource(int(row[0]), str(row[1]), str(row[2]), str(row[3]))
            for row in conn.execute(
                "SELECT f.file_id,d.path,f.filename,f.content_sha256 FROM verification_code_files f "
                "JOIN verification_code_directories d ON d.directory_id=f.directory_id "
                f"WHERE 1=1{clause} {SCOPED_ORDER}",
                params,
            ).fetchall()
        ]) if selected is None or source.file_id in selected
    ]


def _vectored_ids(profile_key: int, scope: str) -> set[int]:
    """Every owner id the profile already holds a vector for.

    Paged, never one unbounded SELECT: a profile covering the repository holds more ids than one
    loopback frame can carry, and the transport REPLACES an oversized response with
    PAYLOAD_TOO_LARGE rather than truncating it, so the bare statement this replaces failed the
    whole pass. The set is still folded in memory because the membership test needs it, but these
    are integers while the rows they are diffed against carry paths and text; the frame, not the
    heap, was the bound that broke.
    """

    return {
        owner_id
        for page in vector_store.iter_shard_id_pages(
            "code-vectors", scope=scope, profile_key=profile_key)
        for owner_id in page
    }


def _ready_file_status(profile_key: int) -> dict[int, dict[str, Any]]:
    """Ready payload provenance for this profile; numeric file identity alone is not freshness."""

    return {
        int(row["file_id"]): row
        for page in vector_store.iter_file_status_pages(
            "code-vectors", profile_key=profile_key, states=("ready",))
        for row in page
    }


def _verify_corpus_sources(workspace: Path, file_key: int, chunk_key: int) -> None:
    """Prove complete payload membership against current inventory, source bytes, and chunk hashes."""

    ready = _ready_file_status(file_key)
    files = _vectored_ids(file_key, "file")
    chunks = _vectored_ids(chunk_key, "chunk")
    expected_files: set[int] = set()
    expected_chunks: set[int] = set()

    def deny(path: str, reason: str | display.Message) -> NoReturn:
        raise _build_denial(
            "DENIED_CODE_VECTOR_SOURCE_COVERAGE",
            {"path": path, "reason": reason,
             "required_action": display.text('core.manage.vector_build.coverage.action',
                                    audit=display.capture(_audit_command()),
                                    rebuild=display.capture(_rebuild_command()))},
            exit_code=2,
        )

    for source in _files_in_scope():
        try:
            raw = source_path(workspace, source.relative_file).read_bytes()
            text = raw.decode("utf-8").replace("\r\n", "\n").replace("\r", "\n")
        except (OSError, UnicodeError):
            deny(source.relative_file, display.text('core.manage.vector_build.coverage.unreadable'))
        if hashlib.sha256(raw).hexdigest() != source.sha256:
            deny(source.relative_file, display.text('core.manage.vector_build.coverage.changed'))
        status = ready.get(source.file_id)
        if text.strip():
            expected_files.add(source.file_id)
            if (source.file_id not in files or status is None
                    or status["source_sha256"] != source.sha256):
                deny(source.relative_file, display.text('core.manage.vector_build.coverage.provenance'))
        expected = {(block.start_line, block.end_line, block.sha256)
                    for block in chunk_source(text, Path(source.filename).suffix)}
        registered = vector_store.chunks_for_file("code-vectors", source.file_id)
        observed = {(int(row["start_line"]), int(row["end_line"]), str(row["chunk_sha256"]))
                    for row in registered}
        ids = {int(row["chunk_id"]) for row in registered}
        if observed != expected or len(registered) != len(expected) or not ids <= chunks:
            deny(source.relative_file, display.text('core.manage.vector_build.coverage.chunks'))
        expected_chunks.update(ids)
    if files != expected_files or chunks != expected_chunks:
        deny("", display.text('core.manage.vector_build.coverage.membership'))


def _upsert_file_status(
    profile_key: int,
    source: _FileSource,
    *,
    token_count: int,
    state: str,
    reason: str | None,
    checked_at: str,
) -> None:
    vector_store_maintenance.file_status_write(
        "code-vectors",
        profile_key=profile_key,
        file_id=source.file_id,
        source_sha256=source.sha256,
        token_count=token_count,
        context_limit=FILE_CONTEXT_LIMIT,
        state=state,
        reason_code=reason,
        checked_at=checked_at,
    )


def _commit_file_vector(
    *,
    profile_key: int,
    source: _FileSource,
    vector: list[float],
    token_count: int,
    revision: int,
    lease_token: str,
    checked_at: str,
) -> int:
    """Commit one searchable file vector and its ready status behind both inventory fences."""

    current = read_retry(lambda conn: (
        conn.execute(
            "SELECT inventory_revision FROM verification_code_inventory_state WHERE state_id=1"
        ).fetchone(),
        conn.execute(
            "SELECT content_sha256 FROM verification_code_files WHERE file_id=?",
            (source.file_id,),
        ).fetchone(),
    ))

    current_revision = None if current[0] is None else int(current[0][0])
    current_sha = None if current[1] is None else str(current[1][0])
    if current_revision != revision or current_sha != source.sha256:
        raise _build_denial(
            "DENIED_CODE_VECTOR_COMMIT_FENCE",
            {"file_id": source.file_id, "required_action": display.text('core.manage.vector_build.commit.action',
                                                               audit=display.capture(_audit_command()),
                                                               rebuild=display.capture(_rebuild_command()))},
            exit_code=2,
        )
    # The shard half of the fence is a typed FIELD of the commit, tested by the funnel as the
    # leading statement of the same transaction, so the build-control state cannot move between the
    # check and the write it authorizes.
    return _guarded(
        lambda: vector_store.build_commit(
            "code-vectors",
            scope="file",
            profile_key=profile_key,
            revision=revision,
            lease_token=lease_token,
            checked_at=checked_at,
            lease_expires_at=(datetime.now(timezone.utc) + timedelta(hours=24)).isoformat(),
            rows=[{"id": source.file_id, "vector": list(vector)}],
            file_status={"source_sha256": source.sha256, "token_count": token_count,
                         "context_limit": FILE_CONTEXT_LIMIT},
        ),
        code="DENIED_CODE_VECTOR_COMMIT_FENCE",
        details={"file_id": source.file_id, "required_action": display.text('core.manage.vector_build.commit.action',
                                                                   audit=display.capture(_audit_command()),
                                                                   rebuild=display.capture(_rebuild_command()))},
    )


def _register_chunks(source: _FileSource, text: str, registered_at: str) -> list[dict[str, Any]]:
    """Parse one file into its blocks, make them the shard's chunk set for that file, and pair each
    block with the id the shard now holds it under.

    Chunk identity lives in the shard because the control inventory records files and not the blocks
    inside them. The parse is what makes the set: the shard is told what this file holds now, and it
    answers with the ids, keeping one for every block whose span and text both survived the edit.
    """

    blocks = chunk_source(text, Path(source.filename).suffix)
    previous = {
        (int(row["chunk_id"]), int(row["start_line"]), int(row["end_line"]),
         str(row["chunk_sha256"]))
        for row in vector_store.chunks_for_file("code-vectors", source.file_id)
    }
    registered = vector_store_maintenance.chunk_register(
        "code-vectors",
        file_id=source.file_id,
        registered_at=registered_at,
        chunks=[{"start_line": block.start_line, "end_line": block.end_line,
                 "chunk_sha256": block.sha256} for block in blocks],
    )
    return [
        {"chunk_id": chunk_id, "start_line": block.start_line, "end_line": block.end_line,
         "text": block.text,
         "retained": (chunk_id, block.start_line, block.end_line, block.sha256) in previous}
        for chunk_id, block in zip(registered["chunk_ids"], blocks, strict=True)
    ]


def _commit_chunk_batch(
    *,
    profile_key: int,
    rows: list[tuple[int, int, int, str, list[float]]],
    revision: int,
    lease_token: str,
    checked_at: str,
) -> int:
    """Commit one bounded batch of searchable chunk vectors.

    ``rows`` carry the chunk id, its first and last line, the workspace-relative path and the vector.
    The control-side fence is the inventory revision alone: a chunk's text was verified against the
    file hash the inventory holds when this pass read the file, and the shard's own chunk row is
    what the id came from, so there is no third place for it to disagree with.
    """

    def check_revision(conn: Any) -> None:
        current_revision = conn.execute(
            "SELECT inventory_revision FROM verification_code_inventory_state WHERE state_id=1"
        ).fetchone()
        if current_revision is None or int(current_revision[0]) != revision:
            raise _build_denial(
                "DENIED_CODE_VECTOR_INVENTORY_FENCE_CHANGED",
                {
                    "captured_revision": revision,
                    "current_revision": None if current_revision is None else int(current_revision[0]),
                    "required_action": display.text('core.manage.vector_build.inventory.action',
                                           audit=display.capture(_audit_command()),
                                           rebuild=display.capture(_rebuild_command())),
                },
                exit_code=2,
            )
    read_retry(check_revision)

    return _guarded(
        lambda: vector_store.build_commit(
            "code-vectors",
            scope="chunk",
            profile_key=profile_key,
            revision=revision,
            lease_token=lease_token,
            checked_at=checked_at,
            lease_expires_at=(datetime.now(timezone.utc) + timedelta(hours=24)).isoformat(),
            rows=[{"id": chunk_id, "vector": list(vector)}
                  for chunk_id, _start, _end, _path, vector in rows],
        ),
        code="DENIED_CODE_VECTOR_COMMIT_FENCE",
        details={"required_action": display.text('core.manage.vector_build.commit.action',
                                        audit=display.capture(_audit_command()),
                                        rebuild=display.capture(_rebuild_command()))},
    )


def _scope_prefix(workspace: Path, raw: str | None) -> str | None:
    """Normalize a user target to the workspace-relative form the inventory stores.

    Accepts an absolute path inside the workspace or a workspace-relative one; the workspace itself
    selects the whole corpus."""

    value = str(raw or "").strip().replace("\\", "/")
    if not value.strip("/"):
        return None
    candidate = Path(value).expanduser()
    # Rootedness is decided on the unstripped value. Every POSIX absolute path opens with the
    # separator ``strip("/")`` removes, so stripping first answered False here and re-based an
    # out-of-tree target under the workspace, admitting it as an in-workspace prefix instead of
    # denying it. A leading separator is rooted on every host, including Windows, where it names
    # the current drive rather than a workspace-relative subtree.
    if not (candidate.is_absolute() or value.startswith("/")):
        candidate = workspace / value.strip("/")
    try:
        relative = candidate.resolve(strict=False).relative_to(workspace.resolve()).as_posix()
    except (OSError, ValueError):
        raise _build_denial(
            "DENIED_CODE_VECTOR_SCOPE_PATH",
            {"path": raw,
             "required_action": display.text('core.manage.vector_build.scope.path',
                                    input_json=display.capture(display.text('flag.input_json')))},
            exit_code=2,
        ) from None
    return None if relative == "." else relative
