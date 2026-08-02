"""Q12 code-vector lifecycle and semantic-search command surface."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from .configuration import load_code_vector_configuration, validate_current_runtime
from .profiles import (
    DEFAULT_EMBEDDING_REVISION,
    DEFAULT_RERANKER_REVISION,
    profile_inspect,
)
from .promotion import promote_profiles
from .status import status_read
from ..denials import KaizenDenied, usage_denial
from ..paths import REPO_ROOT


_ACTIONS = frozenset({
    "help",
    "maintenance",
    "profile-inspect",
    "profile-promote",
    "reranker-activate",
    "search",
    "status",
    "vector-update",
})


def _workspace(args: Any) -> Path:
    raw = str(getattr(args, "workspace_root", "") or "").strip()
    workspace = Path(raw).expanduser() if raw else REPO_ROOT
    try:
        resolved = workspace.resolve(strict=True)
    except OSError as error:
        raise KaizenDenied(
            "DENIED_Q12_WORKSPACE",
            {"message": str(error), "required_action": "pass an existing workspace with --workspace-root"},
            exit_code=2,
        ) from error
    if not resolved.is_dir():
        raise KaizenDenied(
            "DENIED_Q12_WORKSPACE",
            {"path": str(resolved), "required_action": "pass a directory with --workspace-root"},
            exit_code=2,
        )
    return resolved


def _devroot(workspace: Path, args: Any) -> Path:
    raw = str(getattr(args, "dev_root", "") or os.environ.get("DEVROOT", "")).strip()
    candidate = Path(raw).expanduser() if raw else workspace.parent
    try:
        resolved = candidate.resolve(strict=True)
        workspace.relative_to(resolved)
    except (OSError, ValueError) as error:
        raise KaizenDenied(
            "DENIED_Q12_DEVROOT",
            {
                "workspace": str(workspace),
                "devroot": str(candidate),
                "required_action": "pass the workspace's physical DEVROOT parent with --dev-root",
            },
            exit_code=2,
        ) from error
    return resolved


def _selected_snapshot(args: Any, attribute: str) -> str | None:
    """An operator-supplied snapshot path, else None so the caller resolves the active profile revision.

    Search reads its revision from the active profile, and both resolvers refuse a snapshot
    directory not named by that revision, so a default-revision path here denies the search
    outright whenever the active revision differs.
    """

    value = str(getattr(args, attribute, "") or "").strip()
    return value or None


def _portable_directory(raw: str, workspace: Path, devroot: Path) -> str:
    value = raw.replace("\\", "/").strip("/")
    if not value or any(part in {"", ".", ".."} for part in value.split("/")):
        raise KaizenDenied(
            "DENIED_Q12_SEARCH_FILTER",
            {"directory": raw, "required_action": "pass a normalized workspace- or DEVROOT-relative directory"},
            exit_code=2,
        )
    workspace_prefix = workspace.relative_to(devroot).as_posix()
    if value == workspace_prefix or value.startswith(workspace_prefix + "/"):
        return value
    return f"{workspace_prefix}/{value}"


def _help() -> dict[str, object]:
    return {
        "status": "OK",
        "operation": "Q12",
        "alias": "code-vectors",
        "purpose": "Manage code vectors and semantic search over Q11 inventory.",
        "actions": {
            # Since task 7.2 this action reads the CONTROL PROJECTION, never the corpus funnel:
            # ARC-063 bars a status read from starting a stopped funnel or prolonging a running one.
            # The wording says so, because an operator reading "funnel" here would reasonably expect
            # the number to be live.
            "status": "Read the last recorded build, capacity, coverage, and Bell-warning state, with when it was observed; starts no funnel.",
            "profile-inspect": "Read embedding and reranker profiles without loading a model.",
            "vector-update": "Project or generate missing/stale file and line vectors after exact capacity confirmation.",
            "profile-promote": "Activate a fully covered validated file/line profile pair using its confirmation hash.",
            "reranker-activate": "Probe and activate one exact local Qwen3-Reranker-8B revision.",
            "search": "Run file/line semantic search with optional sequential ephemeral reranking.",
            "maintenance": "Converge the shard onto the Q11 inventory; a converged corpus does nothing.",
            "help": "Return this operation-specific contract.",
        },
        "corpus_id": "code-vectors",
        "exit_contract": "0 success; 1 runtime failure; 2 invalid input, denied authority, or unmet confirmation.",
    }


def code_vectors(args: Any) -> dict[str, object]:
    """Dispatch Q12 while vector implementation modules are migrated to Q12 ownership."""

    action = str(getattr(args, "action", None) or "status").strip().lower().replace("_", "-")
    if action not in _ACTIONS:
        raise usage_denial(
            f"Q12 action {action!r} is not implemented",
            required_action="run Q12 --action help for the bounded action contract",
        )
    if action == "help":
        return _help()
    if action == "status":
        return {**status_read(getattr(args, "limit", None) or 16), "operation": "Q12"}
    if action == "profile-inspect":
        workspace = _workspace(args)
        devroot = _devroot(workspace, args)
        configuration = load_code_vector_configuration(workspace, devroot)
        return {
            **profile_inspect(),
            "configuration": configuration.payload(),
            "operation": "Q12",
        }
    if action == "profile-promote":
        from .. import vector_store

        with vector_store.funnel_lifecycle("code-vectors") as lifecycle:
            record = promote_profiles(str(getattr(args, "confirm_promotion", "") or ""))
        return {**record, "funnel_lifecycle": lifecycle, "operation": "Q12"}
    if action == "maintenance":
        # An ACTION, deliberately not a new operation code: allocating one would need a row in the
        # I.6 Command surface table, which `tests/test_cli_wiring.py` asserts byte-for-byte against
        # a defining document, and that is owner-permission-only (it is what blocked task 1.12).
        #
        # No workspace, DEVROOT, or model configuration is resolved: convergence reads the control
        # inventory and the shard and touches no model plane. ARC-063 permits an explicit operator
        # command to start a funnel and attaches the duty to authenticate the shutdown and report
        # that lifecycle, which is what the wrap discharges; `_retire_owned_funnel` stops only a
        # funnel this block started, never one the operator already had running.
        from . import maintenance
        from .. import vector_store

        with vector_store.funnel_lifecycle("code-vectors") as lifecycle:
            record = maintenance.reconcile_derived()
        return {**record, "funnel_lifecycle": lifecycle, "operation": "Q12"}

    workspace = _workspace(args)
    devroot = _devroot(workspace, args)
    configuration = load_code_vector_configuration(workspace, devroot)
    if action == "vector-update":
        from .generation import vector_update
        from .. import vector_store

        revision = str(getattr(args, "model_revision", "") or DEFAULT_EMBEDDING_REVISION)
        configured_model = configuration.snapshot_path(devroot, "embedding", revision)
        with vector_store.funnel_lifecycle("code-vectors") as lifecycle:
            record = vector_update(
                devroot=devroot,
                workspace=workspace,
                revision=revision,
                confirmed_projection=getattr(args, "confirm_projection", None),
                lease_token=getattr(args, "lease_token", None),
                model_path=str(configured_model),
                runtime=configuration.embedding_runtime,
                batch_size=getattr(args, "batch_size", None) or 16,
                path_prefix=getattr(args, "path", None),
                max_files=getattr(args, "max_files", None),
            )
        return {
            **record,
            "configuration": configuration.payload(),
            "funnel_lifecycle": lifecycle,
            "operation": "Q12",
        }
    if action == "reranker-activate":
        from .reranker import activate_reranker

        revision = str(getattr(args, "reranker_revision", "") or DEFAULT_RERANKER_REVISION)
        validate_current_runtime(configuration.reranker_runtime, devroot, "reranker")
        return {
            **activate_reranker(
                devroot=devroot,
                revision=revision,
                model_path=str(configuration.snapshot_path(devroot, "reranker", revision)),
            ),
            "configuration": configuration.payload(),
            "operation": "Q12",
        }

    from .search import search

    validate_current_runtime(configuration.embedding_runtime, devroot, "embedding")
    if str(getattr(args, "search_mode", "") or "reranked") == "reranked":
        validate_current_runtime(configuration.reranker_runtime, devroot, "reranker")
    raw_directory = str(getattr(args, "directory", "") or "").strip()
    directory = _portable_directory(raw_directory, workspace, devroot) if raw_directory else None
    return {
        **search(
            devroot=devroot,
            query=str(getattr(args, "query", "") or ""),
            mode=str(getattr(args, "search_mode", "") or "reranked"),
            scope=str(getattr(args, "search_scope", "") or "line"),
            limit=getattr(args, "limit", None) or 20,
            candidate_limit=getattr(args, "candidate_limit", None) or 128,
            model_path=_selected_snapshot(args, "embedding_model_path"),
            reranker_path=_selected_snapshot(args, "reranker_model_path"),
            directory=directory,
            extension=getattr(args, "extension", None),
            line_kind=getattr(args, "line_kind", None),
        ),
        "configuration": configuration.payload(),
        "operation": "Q12",
    }


__all__ = ["code_vectors"]
