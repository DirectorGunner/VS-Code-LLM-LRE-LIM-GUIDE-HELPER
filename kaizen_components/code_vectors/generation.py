"""Q12 local Qwen Float32 vector generation with fenced, idempotent Turso batches."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from .embedding import (
    FILE_CONTEXT_LIMIT,
    QwenEmbeddingRuntime,
    resolve_embedding_model_path,
    source_path,
)
from .configuration import validate_current_runtime
from .capacity import DEFAULT_LAYOUT, SCOPED_ORDER, scope_clause
from ..paths import REPO_ROOT
from .model_artifacts import installed_model_artifacts
from .profiles import (
    DEFAULT_EMBEDDING_MODEL,
    DEFAULT_EMBEDDING_REVISION,
    _guarded,
    complete_active_update,
    mark_build_failed,
    mark_build_interrupted,
    prepare_vector_build,
    validate_built_profiles,
)
from . import status_projection
from ..db import read_retry, write_tx
from .. import vector_store
from ..denials import KaizenDenied
from ..paths import DB_PATH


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
    the line pass, and the approved projection all cover exactly the same files."""

    if max_files is None:
        return None
    clause, params = scope_clause(path_prefix)
    rows = read_retry(lambda conn: conn.execute(
        "SELECT f.file_id FROM verification_code_files f "
        "JOIN verification_code_directories d ON d.directory_id=f.directory_id "
        "WHERE EXISTS (SELECT 1 FROM verification_code_lines l WHERE l.file_id=f.file_id "
        f"AND l.is_blank=0){clause} {SCOPED_ORDER}",
        params,
    ).fetchall())
    return {int(row[0]) for row in rows[:max_files]}


def _files_for_profile(
    profile_key: int, *, path_prefix: str | None = None, selected: set[int] | None = None
) -> list[_FileSource]:
    clause, params = scope_clause(path_prefix)
    # Paged (task 3.6's enumeration), never one unbounded SELECT: a profile covering the repository
    # holds more file ids than one loopback frame can carry, and the transport REPLACES an oversized
    # response with PAYLOAD_TOO_LARGE rather than truncating it, so the bare statement this replaces
    # failed the whole pass. The set is still folded in memory because the membership test below
    # needs it, but the ids are integers while the control-side rows it is diffed against are already
    # materialised with their paths — the frame, not the heap, was the bound that broke.
    vectored = {
        file_id
        for page in vector_store.iter_shard_id_pages(
            "code-vectors", scope="file", profile_key=profile_key)
        for file_id in page
    }
    return [
        source for source in read_retry(lambda conn: [
            _FileSource(int(row[0]), str(row[1]), str(row[2]), str(row[3]))
            for row in conn.execute(
                "SELECT f.file_id,d.path,f.filename,f.content_sha256 FROM verification_code_files f "
                "JOIN verification_code_directories d ON d.directory_id=f.directory_id "
                f"WHERE 1=1{clause} {SCOPED_ORDER}",
                params,
            ).fetchall()
        ]) if source.file_id not in vectored and (selected is None or source.file_id in selected)
    ]


def _upsert_file_status(
    profile_key: int,
    source: _FileSource,
    *,
    token_count: int,
    state: str,
    reason: str | None,
    checked_at: str,
) -> None:
    vector_store.file_status_write(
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
) -> None:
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
        raise KaizenDenied(
            "DENIED_Q12_VECTOR_COMMIT_FENCE",
            {"file_id": source.file_id, "required_action": "rerun Q11 audit and resume vector-update"},
            exit_code=2,
        )
    # The shard half of the fence is a typed FIELD of the commit, tested by the funnel as the
    # leading statement of the same transaction, so the build-control state cannot move between the
    # check and the four writes it authorizes; the committed count is re-derived by the same
    # statement that stores it, so it can never disagree with the payload it describes
    # (``integrity.py``'s ``committed_count`` leg).
    _guarded(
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
        code="DENIED_Q12_VECTOR_COMMIT_FENCE",
        details={"file_id": source.file_id, "required_action": "rerun Q11 audit and resume vector-update"},
    )
    after_revision = int(read_retry(lambda conn: conn.execute(
        "SELECT inventory_revision FROM verification_code_inventory_state WHERE state_id=1"
    ).fetchone())[0])
    if after_revision != revision:
        vector_store.build_rollback(
            "code-vectors",
            scope="file",
            profile_key=profile_key,
            ids=[source.file_id],
            checked_at=checked_at,
            error_code="INVENTORY_CHANGED",
            drop_file_status=True,
        )
        raise KaizenDenied(
            "DENIED_Q12_INVENTORY_FENCE_CHANGED",
            {
                "captured_revision": revision,
                "current_revision": after_revision,
                "required_action": "rerun Q11, then resume Q12 vector-update",
            },
            exit_code=2,
        )


def _missing_lines(
    profile_key: int, *, path_prefix: str | None = None, selected: set[int] | None = None
) -> list[tuple[int, int, str, str, str, str]]:
    clause, params = scope_clause(path_prefix)
    # Paged for the same reason as ``_files_for_profile``, and more urgently: the line scope is the
    # one that reaches corpus scale first.
    vectored = {
        line_id
        for page in vector_store.iter_shard_id_pages(
            "code-vectors", scope="line", profile_key=profile_key)
        for line_id in page
    }
    return read_retry(lambda conn: [
        (int(row[0]), int(row[1]), str(row[2]), str(row[3]), str(row[4]), str(row[5]))
        for row in conn.execute(
            "SELECT l.line_id,l.line_number,l.content_sha256,d.path,f.filename,f.content_sha256,"
            "l.file_id FROM verification_code_lines l "
            "JOIN verification_code_files f ON f.file_id=l.file_id "
            "JOIN verification_code_directories d ON d.directory_id=f.directory_id "
            f"WHERE l.is_blank=0{clause} "
            "ORDER BY d.path COLLATE BINARY,f.filename COLLATE BINARY,l.line_number,l.line_id",
            params,
        ).fetchall()
        if int(row[0]) not in vectored and (selected is None or int(row[6]) in selected)
    ])


def _commit_line_batch(
    *,
    profile_key: int,
    rows: list[tuple[int, str, list[float]]],
    revision: int,
    lease_token: str,
    checked_at: str,
) -> None:
    encoded = [(line_id, sha256, list(vector)) for line_id, sha256, vector in rows]

    def check_lines(conn: Any) -> None:
        current_revision = conn.execute(
            "SELECT inventory_revision FROM verification_code_inventory_state WHERE state_id=1"
        ).fetchone()
        if current_revision is None or int(current_revision[0]) != revision:
            raise KaizenDenied(
                "DENIED_Q12_INVENTORY_FENCE_CHANGED",
                {
                    "captured_revision": revision,
                    "current_revision": None if current_revision is None else int(current_revision[0]),
                    "required_action": "rerun Q11, then resume Q12 vector-update",
                },
                exit_code=2,
            )
        for line_id, sha256, _vector in encoded:
            current = conn.execute(
                "SELECT content_sha256,is_blank FROM verification_code_lines WHERE line_id=?", (line_id,)
            ).fetchone()
            if not current or current[0] != sha256 or int(current[1]) != 0:
                raise KaizenDenied(
                    "DENIED_Q12_VECTOR_COMMIT_FENCE",
                    {"line_id": line_id, "required_action": "rerun Q11 audit and resume vector-update"},
                    exit_code=2,
                )
    read_retry(check_lines)

    _guarded(
        lambda: vector_store.build_commit(
            "code-vectors",
            scope="line",
            profile_key=profile_key,
            revision=revision,
            lease_token=lease_token,
            checked_at=checked_at,
            lease_expires_at=(datetime.now(timezone.utc) + timedelta(hours=24)).isoformat(),
            rows=[{"id": line_id, "vector": vector} for line_id, _sha256, vector in encoded],
        ),
        code="DENIED_Q12_VECTOR_COMMIT_FENCE",
        details={"required_action": "rerun Q11 audit and resume vector-update"},
    )
    after_revision = int(read_retry(lambda conn: conn.execute(
        "SELECT inventory_revision FROM verification_code_inventory_state WHERE state_id=1"
    ).fetchone())[0])
    if after_revision != revision:
        # One typed delete over the whole bounded id set. The per-id DELETE loop this replaces
        # existed only to stay inside D-02's constant-template rule for client SQL; the funnel now
        # owns the statement and builds its placeholder run from the validated list's LENGTH.
        vector_store.build_rollback(
            "code-vectors",
            scope="line",
            profile_key=profile_key,
            ids=[line_id for line_id, _sha256, _vector in encoded],
            checked_at=checked_at,
            error_code="INVENTORY_CHANGED",
        )
        raise KaizenDenied(
            "DENIED_Q12_INVENTORY_FENCE_CHANGED",
            {
                "captured_revision": revision,
                "current_revision": after_revision,
                "required_action": "rerun Q11, then resume Q12 vector-update",
            },
            exit_code=2,
        )


def _allocated_page_bytes() -> int:
    return (
        int(vector_store.shard_pragma("code-vectors", "page_count"))
        - int(vector_store.shard_pragma("code-vectors", "freelist_count"))
    ) * int(vector_store.shard_pragma("code-vectors", "page_size"))


def _set_expected_counts(file_key: int, line_key: int, checked_at: str) -> None:
    line_count = int(read_retry(lambda conn: conn.execute(
        "SELECT COUNT(*) FROM verification_code_lines WHERE is_blank=0"
    ).fetchone()[0]))

    vector_store.build_expectations(
        "code-vectors",
        file_profile_key=file_key,
        line_profile_key=line_key,
        line_expected_vector_count=line_count,
        checked_at=checked_at,
    )


def _record_local_calibration(vector_count: int, allocated_growth: int, checked_at: str) -> None:
    if vector_count <= 0:
        return

    vector_store.calibration_sample(
        "code-vectors",
        storage_layout_id=DEFAULT_LAYOUT,
        vector_count=vector_count,
        allocated_growth=max(0, allocated_growth),
        checked_at=checked_at,
    )


def _scope_prefix(workspace: Path, devroot: Path, raw: str | None) -> str | None:
    """Normalize a user target to the DEVROOT-relative form the inventory stores.

    Accepts an absolute path, a workspace-relative path, or an already DEVROOT-relative one."""

    value = str(raw or "").strip().replace("\\", "/")
    if not value.strip("/"):
        return None
    candidate = Path(value).expanduser()
    # Rootedness is decided on the unstripped value. Every POSIX absolute path opens with the
    # separator ``strip("/")`` removes, so stripping first answered False here and re-based an
    # out-of-tree target under the workspace -- admitting it as an in-DEVROOT prefix instead of
    # denying it. A leading separator is rooted on every host, including Windows, where it names
    # the current drive rather than a workspace-relative subtree.
    if not (candidate.is_absolute() or value.startswith("/")):
        relative = value.strip("/")
        base = devroot if relative.split("/")[0] == workspace.name else workspace
        candidate = base / relative
    try:
        return candidate.resolve(strict=False).relative_to(devroot.resolve()).as_posix()
    except (OSError, ValueError):
        raise KaizenDenied(
            "DENIED_Q12_SCOPE_PATH",
            {"path": raw, "dev_root": str(devroot),
             "required_action": "pass --path inside the audited DEVROOT tree"},
            exit_code=2,
        ) from None


def vector_update(
    *,
    devroot: Path,
    workspace: Path | None = None,
    revision: str = DEFAULT_EMBEDDING_REVISION,
    confirmed_projection: str | None = None,
    lease_token: str | None = None,
    model_path: str | None = None,
    runtime: str | None = None,
    batch_size: int = 16,
    path_prefix: str | None = None,
    max_files: int | None = None,
) -> dict[str, object]:
    """Generate only missing/stale file and line vectors for the exact selected default profile.

    ``path_prefix`` and ``max_files`` bound one run to part of the corpus; the capacity projection
    and its approval hash cover exactly that bounded work."""

    if not 1 <= batch_size <= 64:
        raise KaizenDenied(
            "DENIED_Q12_BATCH_SIZE",
            {"required_action": "pass --batch-size between 1 and 64"},
            exit_code=2,
        )
    if max_files is not None and max_files < 1:
        raise KaizenDenied(
            "DENIED_Q12_MAX_FILES",
            {"required_action": "pass --max-files as a positive file count"},
            exit_code=2,
        )
    path_prefix = _scope_prefix(workspace or REPO_ROOT, devroot, path_prefix)
    selected = selected_file_ids(path_prefix, max_files)
    prepared = prepare_vector_build(
        revision=revision,
        confirmed_projection=confirmed_projection,
        existing_lease_token=lease_token,
        path_prefix=path_prefix,
        max_files=max_files,
    )
    capacity = {
        **prepared["capacity"],
        "installed_model_artifacts": installed_model_artifacts(devroot, revision, model_path),
    }
    if path_prefix and not int(capacity["audited_file_count"]):
        raise KaizenDenied(
            "DENIED_Q12_SCOPE_EMPTY",
            {"path": path_prefix,
             "required_action": "pass --path matching an audited directory or file, or rerun Q11 audit first"},
            exit_code=2,
        )
    if capacity["state"] == "insufficient_space":
        mark_build_interrupted("INSUFFICIENT_SPACE")
        raise KaizenDenied(
            "DENIED_Q12_CAPACITY_INSUFFICIENT",
            {**capacity, "required_action": "free sufficient DEVROOT volume space, then resume with the returned projection and lease"},
            exit_code=2,
        )
    if capacity["state"] == "approval_required":
        raise KaizenDenied(
            "DENIED_Q12_CAPACITY_APPROVAL_REQUIRED",
            {
                "capacity": capacity,
                "lease_token": prepared["lease_token"],
                "required_action": "review the exact projection, then rerun vector-update with --confirm-projection and --lease-token",
            },
            exit_code=2,
        )
    if runtime is None:
        raise KaizenDenied(
            "DENIED_Q12_CONFIGURATION",
            {"required_action": "configure the Q12 embedding runtime"},
            exit_code=2,
        )
    validate_current_runtime(runtime, devroot, "embedding")
    file_profile = prepared["file_profile"]
    line_profile = prepared["line_profile"]
    file_key, line_key = int(file_profile["profile_key"]), int(line_profile["profile_key"])
    inventory_revision = int(prepared["fenced_inventory_revision"])
    active_update = file_profile["state"] == "active" and line_profile["state"] == "active"
    resolved_model = resolve_embedding_model_path(devroot, revision, model_path)
    before_pages = _allocated_page_bytes()
    before_vectors = int(capacity["committed_target_vector_count"])
    runtime: QwenEmbeddingRuntime | None = None
    file_context_violations: list[dict[str, object]] = []
    fatal_violations: list[dict[str, object]] = []
    generated_files = 0
    generated_lines = 0
    checked_at = datetime.now(timezone.utc).isoformat()
    try:
        runtime = QwenEmbeddingRuntime(resolved_model)
        for source in _files_for_profile(file_key, path_prefix=path_prefix, selected=selected):
            path = source_path(devroot, source.relative_file)
            raw = path.read_bytes()
            if hashlib.sha256(raw).hexdigest() != source.sha256:
                raise KaizenDenied(
                    "DENIED_Q12_SOURCE_CHANGED",
                    {"path": source.relative_file, "required_action": "rerun Q11 audit before vector generation"},
                    exit_code=2,
                )
            try:
                text = raw.decode("utf-8").replace("\r\n", "\n").replace("\r", "\n")
            except UnicodeDecodeError:
                _upsert_file_status(
                    file_key, source, token_count=0, state="failed", reason="INVALID_UTF8", checked_at=checked_at,
                )
                fatal_violations.append({"file_id": source.file_id, "path": source.relative_file, "reason_code": "INVALID_UTF8"})
                continue
            if not text.strip():
                _upsert_file_status(
                    file_key, source, token_count=0, state="ineligible_empty", reason=None, checked_at=checked_at,
                )
                continue
            tokens = runtime.token_count(text)
            if tokens > FILE_CONTEXT_LIMIT:
                _upsert_file_status(
                    file_key, source, token_count=tokens, state="blocked_context",
                    reason="FILE_CONTEXT_LIMIT_EXCEEDED", checked_at=checked_at,
                )
                file_context_violations.append({
                    "file_id": source.file_id,
                    "path": source.relative_file,
                    "token_count": tokens,
                    "context_limit": FILE_CONTEXT_LIMIT,
                    "reason_code": "FILE_CONTEXT_LIMIT_EXCEEDED",
                })
                continue
            vector = runtime.embed([text], batch_size=1)[0]
            _commit_file_vector(
                profile_key=file_key,
                source=source,
                vector=vector,
                token_count=tokens,
                revision=inventory_revision,
                lease_token=str(prepared["lease_token"]),
                checked_at=checked_at,
            )
            generated_files += 1

        pending = _missing_lines(line_key, path_prefix=path_prefix, selected=selected)
        cache: dict[str, tuple[bytes, tuple[bytes, ...]]] = {}
        batch_rows: list[tuple[int, str, str]] = []
        for line_id, line_number, line_sha, directory, filename, file_sha in pending:
            relative = f"{directory}/{filename}" if directory else filename
            if relative not in cache:
                raw = source_path(devroot, relative).read_bytes()
                if hashlib.sha256(raw).hexdigest() != file_sha:
                    raise KaizenDenied(
                        "DENIED_Q12_SOURCE_CHANGED",
                        {"path": relative, "required_action": "rerun Q11 audit before vector generation"},
                        exit_code=2,
                    )
                cache[relative] = (raw, tuple(raw.splitlines()))
            raw_line = cache[relative][1][line_number - 1]
            if hashlib.sha256(raw_line).hexdigest() != line_sha:
                raise KaizenDenied(
                    "DENIED_Q12_SOURCE_CHANGED",
                    {"path": relative, "line_number": line_number, "required_action": "rerun Q11 audit"},
                    exit_code=2,
                )
            try:
                text = raw_line.decode("utf-8")
            except UnicodeDecodeError:
                fatal_violations.append({"path": relative, "line_number": line_number, "reason_code": "INVALID_UTF8"})
                continue
            batch_rows.append((line_id, line_sha, text))
            if len(batch_rows) == batch_size:
                vectors = runtime.embed([row[2] for row in batch_rows], batch_size=batch_size)
                _commit_line_batch(
                    profile_key=line_key,
                    rows=[(row[0], row[1], vector) for row, vector in zip(batch_rows, vectors)],
                    revision=inventory_revision,
                    lease_token=str(prepared["lease_token"]),
                    checked_at=checked_at,
                )
                generated_lines += len(batch_rows)
                batch_rows = []
        if batch_rows:
            vectors = runtime.embed([row[2] for row in batch_rows], batch_size=len(batch_rows))
            _commit_line_batch(
                profile_key=line_key,
                rows=[(row[0], row[1], vector) for row, vector in zip(batch_rows, vectors)],
                revision=inventory_revision,
                lease_token=str(prepared["lease_token"]),
                checked_at=checked_at,
            )
            generated_lines += len(batch_rows)
    except KeyboardInterrupt:
        mark_build_interrupted()
        raise
    except KaizenDenied as error:
        if error.code == "DENIED_Q12_EMBEDDING_RESOURCE":
            mark_build_failed(error.code)
        else:
            mark_build_interrupted(error.code)
        raise
    except Exception as error:
        mark_build_interrupted("VECTOR_UPDATE_FAILED")
        raise KaizenDenied(
            "DENIED_Q12_VECTOR_UPDATE_FAILED",
            {"reason": str(error), "required_action": "inspect the local source/model state, rerun Q11 audit, and resume"},
            exit_code=2,
        ) from error
    finally:
        if runtime is not None:
            runtime.close()

    after_pages = _allocated_page_bytes()
    _record_local_calibration(
        generated_files + generated_lines,
        max(0, after_pages - before_pages),
        checked_at,
    )
    bounded = bool(path_prefix) or max_files is not None
    if not bounded:
        # A bounded run built only part of the corpus, so restamping expectations from what it
        # produced would lower the promotion completeness bar to the size of the bounded slice.
        _set_expected_counts(file_key, line_key, checked_at)
    if fatal_violations:
        mark_build_failed("VECTOR_ELIGIBILITY_BLOCKED")
        raise KaizenDenied(
            "DENIED_Q12_VECTOR_ELIGIBILITY_BLOCKED",
            {
                "blocked_count": len(fatal_violations),
                "sample": fatal_violations[:16],
                "generated_file_vectors": generated_files,
                "generated_line_vectors": generated_lines,
                "required_action": "refactor or re-encode the blocked source, rerun Q11 audit, then resume vector-update",
            },
            exit_code=2,
        )
    if bounded:
        # Deliberately partial: leave the build resumable rather than failing it against the
        # whole-corpus completeness bar the user did not ask this run to meet.
        mark_build_interrupted("BOUNDED_RUN_INCOMPLETE")
        completion = {
            "state": "partial",
            "required_action": "rerun without --path/--max-files to finish the corpus before promotion",
        }
    else:
        completion = (
            complete_active_update(file_key, line_key, inventory_revision)
            if active_update
            else validate_built_profiles(file_key, line_key, inventory_revision)
        )
    # Every shard transaction this lane performs has now returned, so the projection records a
    # committed state (task 7.1). Placed before the file-context raise so the denial leg projects
    # too: a build blocked on an oversized file is exactly a state a no-start read must show.
    status_projection.project(source="build", observed_at=checked_at)
    if file_context_violations:
        raise KaizenDenied(
            "DENIED_Q12_FILE_CONTEXT_VIOLATION",
            {
                "blocked_count": len(file_context_violations),
                "sample": file_context_violations[:16],
                "generated_file_vectors": generated_files,
                "generated_line_vectors": generated_lines,
                "completion": completion,
                "required_action": "refactor each file below the selected 32,768-token context ceiling, rerun Q11 audit, then update vectors",
            },
            exit_code=2,
        )
    return {
        "status": "OK",
        "action": "vector-update",
        "model": DEFAULT_EMBEDDING_MODEL,
        "revision": revision,
        "generated_file_vectors": generated_files,
        "generated_line_vectors": generated_lines,
        "existing_vector_count": before_vectors,
        "scope": {"path": path_prefix or None, "max_files": max_files},
        "completion": completion,
    }
