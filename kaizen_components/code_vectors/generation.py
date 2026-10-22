"""Local Qwen Float32 code-vector generation with fenced, idempotent Turso batches."""

from __future__ import annotations

from kaizen_components.language_text import word
from kaizen_components import message_display as display
from .profiles import _audit_command, _rebuild_command, _build_denial

import hashlib
from datetime import datetime, timezone
from pathlib import Path

from .embedding import (
    FILE_CONTEXT_LIMIT,
    QwenEmbeddingRuntime,
    resolve_embedding_model_path,
    source_path,
)
from . import generation_files as files
from .configuration import validate_current_runtime
from .model_runtime import model_id, model_revision
from ..paths import SOURCE_ROOT, shown_error
from .model_artifacts import installed_model_artifacts
from .profiles import (
    mark_build_failed,
    mark_build_interrupted,
    finish_vector_build,
    prepare_vector_build,
)
from ..denials import KaizenDenied


def vector_update(
    *,
    devroot: Path,
    workspace: Path | None = None,
    revision: str | None = None,
    confirmed_projection: str | None = None,
    lease_token: str | None = None,
    model_path: str | None = None,
    runtime: str | None = None,
    batch_size: int = 16,
    path_prefix: str | None = None,
    max_files: int | None = None,
) -> dict[str, object]:
    """Generate searchable whole-file and syntax-chunk vectors for the selected inventory.

    ``path_prefix`` and ``max_files`` are optional selection limits. Resource batches remain bounded;
    profile coverage covers the whole corpus, and a partial pass cannot authorize promotion.
    """

    if type(batch_size) is not int or not 1 <= batch_size <= 64:
        raise _build_denial(
            "DENIED_CODE_VECTOR_BATCH_SIZE",
            {"required_action": display.text('core.manage.vector_build.batch.size',
                                    input_json=display.capture(display.text('flag.input_json')),
                                    batch_size=display.capture(display.text('field.batch_size')))},
            exit_code=2,
        )
    if max_files is not None and (type(max_files) is not int or max_files < 1):
        raise _build_denial(
            "DENIED_CODE_VECTOR_MAX_FILES",
            {"required_action": display.text('core.manage.vector_build.files.limit',
                                    limit=display.capture(display.text('flag.limit')),
                                    max_files=display.capture(display.text('field.max_files')))},
            exit_code=2,
        )
    workspace = workspace or SOURCE_ROOT
    path_prefix = files._scope_prefix(workspace, path_prefix)
    selected = files.selected_file_ids(path_prefix, max_files)
    revision = revision or model_revision("embedding")
    prepared = prepare_vector_build(
        workspace=workspace,
        revision=revision,
        confirmed_projection=confirmed_projection,
        existing_lease_token=lease_token,
        path_prefix=path_prefix,
        max_files=max_files,
    )
    capacity = {
        **prepared["capacity"],
        "installed_model_artifacts": installed_model_artifacts(revision, model_path),
    }
    if path_prefix and not int(capacity["audited_file_count"]):
        raise _build_denial(
            "DENIED_CODE_VECTOR_SCOPE_EMPTY",
            {"path": path_prefix,
             "required_action": display.text('core.manage.vector_build.scope.empty',
                                    audit=display.capture(_audit_command()))},
            exit_code=2,
        )
    if capacity["state"] == "insufficient_space":
        mark_build_interrupted("INSUFFICIENT_SPACE")
        raise _build_denial(
            "DENIED_CODE_VECTOR_CAPACITY_INSUFFICIENT",
            {**capacity, "required_action": display.text('core.manage.vector_build.capacity.space')},
            exit_code=2,
        )
    if capacity["state"] == "approval_required":
        raise _build_denial(
            "DENIED_CODE_VECTOR_CAPACITY_APPROVAL_REQUIRED",
            {
                "capacity": capacity,
                "lease_token": prepared["lease_token"],
                "required_action": display.text('core.manage.vector_build.capacity.approval',
                                       rebuild=display.capture(_rebuild_command()),
                                       input_json=display.capture(display.text('flag.input_json')),
                                       confirm_projection=display.capture(display.text('field.confirm_projection')),
                                       lease_token=display.capture(display.text('field.lease_token'))),
            },
            exit_code=2,
        )
    if runtime is None:
        raise KaizenDenied(
            "DENIED_CODE_VECTOR_CONFIGURATION",
            {"required_action": word('runtime.code_vectors.required_action.configure_manage_vector_embedding')},
            exit_code=2,
        )
    validate_current_runtime(runtime, devroot, "embedding")
    file_profile = prepared["file_profile"]
    chunk_profile = prepared["chunk_profile"]
    file_key, chunk_key = int(file_profile["profile_key"]), int(chunk_profile["profile_key"])
    inventory_revision = int(prepared["fenced_inventory_revision"])
    resolved_model = resolve_embedding_model_path(revision, model_path)
    before_vectors = int(capacity["committed_target_vector_count"])
    embedder: QwenEmbeddingRuntime | None = None
    file_context_violations: list[dict[str, object]] = []
    fatal_violations: list[dict[str, object]] = []
    generated_files = 0
    generated_chunks = 0
    checked_at = datetime.now(timezone.utc).isoformat()
    try:
        embedder = QwenEmbeddingRuntime(resolved_model)
        # One pass, one read of each file, both scopes. The bytes are verified once against the hash
        # the inventory holds, and everything either scope embeds comes out of that one decoded text:
        # a second pass would re-read every file and could read a different one.
        vectored_files = files._vectored_ids(file_key, "file")
        vectored_chunks = files._vectored_ids(chunk_key, "chunk")
        ready_files = files._ready_file_status(file_key)
        batch_rows: list[tuple[int, int, int, str, str]] = []
        for source in files._files_in_scope(path_prefix=path_prefix, selected=selected):
            path = source_path(workspace, source.relative_file)
            raw = path.read_bytes()
            if hashlib.sha256(raw).hexdigest() != source.sha256:
                raise _build_denial(
                    "DENIED_CODE_VECTOR_SOURCE_CHANGED",
                    {"path": source.relative_file, "required_action": display.text('core.manage.vector_build.source.changed',
                                                                          audit=display.capture(_audit_command()))},
                    exit_code=2,
                )
            try:
                text = raw.decode("utf-8").replace("\r\n", "\n").replace("\r", "\n")
            except UnicodeDecodeError:
                files._upsert_file_status(
                    file_key, source, token_count=0, state="failed", reason="INVALID_UTF8", checked_at=checked_at,
                )
                fatal_violations.append({"file_id": source.file_id, "path": source.relative_file, "reason_code": "INVALID_UTF8"})
                continue
            if not text.strip():
                files._upsert_file_status(
                    file_key, source, token_count=0, state="ineligible_empty", reason=None, checked_at=checked_at,
                )
                continue
            tokens = embedder.token_count(text)
            file_status = ready_files.get(source.file_id)
            reusable_file = (source.file_id in vectored_files and file_status is not None
                             and file_status["source_sha256"] == source.sha256)
            if not reusable_file:
                if tokens > FILE_CONTEXT_LIMIT:
                    # Too long to embed whole, and its blocks are not: the chunk pass below is what
                    # keeps such a file reachable, so this records the file-scope outcome and falls
                    # through rather than skipping the file.
                    files._upsert_file_status(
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
                else:
                    vector = embedder.embed([text], batch_size=1)[0]
                    files._commit_file_vector(
                        profile_key=file_key,
                        source=source,
                        vector=vector,
                        token_count=tokens,
                        revision=inventory_revision,
                        lease_token=str(prepared["lease_token"]),
                        checked_at=checked_at,
                    )
                    generated_files += 1

            for chunk in files._register_chunks(source, text, checked_at):
                if chunk["retained"] and chunk["chunk_id"] in vectored_chunks:
                    continue
                chunk_tokens = embedder.token_count(chunk["text"])
                if chunk_tokens > FILE_CONTEXT_LIMIT:
                    raise _build_denial(
                        "DENIED_CODE_VECTOR_CHUNK_CONTEXT_VIOLATION",
                        {"path": source.relative_file, "start_line": chunk["start_line"],
                         "end_line": chunk["end_line"], "token_count": chunk_tokens,
                         "context_limit": FILE_CONTEXT_LIMIT,
                         "required_action": display.text('core.manage.vector_build.chunk.context',
                                                audit=display.capture(_audit_command()),
                                                rebuild=display.capture(_rebuild_command()))},
                        exit_code=2,
                    )
                batch_rows.append((chunk["chunk_id"], chunk["start_line"], chunk["end_line"],
                                   source.relative_file, chunk["text"]))
                if len(batch_rows) == batch_size:
                    vectors = embedder.embed([row[4] for row in batch_rows], batch_size=batch_size)
                    files._commit_chunk_batch(
                        profile_key=chunk_key,
                        rows=[(*row[:4], vector) for row, vector in zip(batch_rows, vectors, strict=True)],
                        revision=inventory_revision,
                        lease_token=str(prepared["lease_token"]),
                        checked_at=checked_at,
                    )
                    generated_chunks += len(batch_rows)
                    batch_rows = []
        if batch_rows:
            vectors = embedder.embed([row[4] for row in batch_rows], batch_size=len(batch_rows))
            files._commit_chunk_batch(
                profile_key=chunk_key,
                rows=[(*row[:4], vector) for row, vector in zip(batch_rows, vectors, strict=True)],
                revision=inventory_revision,
                lease_token=str(prepared["lease_token"]),
                checked_at=checked_at,
            )
            generated_chunks += len(batch_rows)
    except KeyboardInterrupt:
        mark_build_interrupted()
        raise
    except KaizenDenied as error:
        if error.code == "DENIED_CODE_VECTOR_EMBEDDING_RESOURCE":
            mark_build_failed(error.code)
        else:
            mark_build_interrupted(error.code)
        raise
    except Exception as error:
        mark_build_interrupted("VECTOR_UPDATE_FAILED")
        raise _build_denial(
            "DENIED_CODE_VECTOR_UPDATE_FAILED",
            {"reason": shown_error(error), "required_action": display.text('core.manage.vector_build.update.failed',
                                                          audit=display.capture(_audit_command()))},
            exit_code=2, reason=getattr(error, '_kaizen_message', None),
        ) from error
    finally:
        if embedder is not None:
            embedder.close()

    if fatal_violations:
        mark_build_failed("VECTOR_ELIGIBILITY_BLOCKED")
        raise _build_denial(
            "DENIED_CODE_VECTOR_ELIGIBILITY_BLOCKED",
            {
                "blocked_count": len(fatal_violations),
                "sample": fatal_violations[:16],
                "generated_file_vectors": generated_files,
                "generated_chunk_vectors": generated_chunks,
                "required_action": display.text('core.manage.vector_build.source.blocked',
                                       audit=display.capture(_audit_command()),
                                       rebuild=display.capture(_rebuild_command())),
            },
            exit_code=2,
        )
    if file_context_violations:
        mark_build_interrupted("FILE_CONTEXT_LIMIT_EXCEEDED")
        raise _build_denial(
            "DENIED_CODE_VECTOR_FILE_CONTEXT_VIOLATION",
            {
                "blocked_count": len(file_context_violations),
                "sample": file_context_violations[:16],
                "generated_file_vectors": generated_files,
                "generated_chunk_vectors": generated_chunks,
                "required_action": display.text('core.manage.vector_build.file.context',
                                       audit=display.capture(_audit_command())),
            },
            exit_code=2,
        )
    try:
        completion = finish_vector_build(
            file_key, chunk_key, inventory_revision,
            allow_partial=bool(path_prefix) or max_files is not None,
            verify_sources=lambda: files._verify_corpus_sources(workspace, file_key, chunk_key),
        )
    except KaizenDenied as error:
        mark_build_interrupted(error.code)
        raise
    return {
        "status": "OK",
        "action": "vector-update",
        "model": model_id("embedding"),
        "revision": revision,
        "generated_file_vectors": generated_files,
        "generated_chunk_vectors": generated_chunks,
        "existing_vector_count": before_vectors,
        "scope": {"path": path_prefix or None, "max_files": max_files},
        "completion": completion,
    }
