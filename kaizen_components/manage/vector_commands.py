"""Code-vector lifecycle and semantic-search command surface."""

from __future__ import annotations

from kaizen_components.language_text import word, command, flag as language_flag

import os
from pathlib import Path
from typing import Any

from kaizen_components.code_vectors.configuration import load_code_vector_configuration, validate_current_runtime
from kaizen_components.code_vectors.model_runtime import model_revision
from kaizen_components.code_vectors.profiles import profile_inspect
from kaizen_components.code_vectors.promotion import promote_profiles
from kaizen_components.code_vectors.status import status_read
from kaizen_components.denials import KaizenDenied, usage_denial
from kaizen_components.paths import SOURCE_ROOT, path_in_root, shown_path


_ACTIONS = frozenset({
    "maintenance",
    "profile-inspect",
    "profile-promote",
    "profile-prune",
    "reranker-activate",
    "search",
    "status",
    "vector-update",
})


def _workspace() -> Path:
    """The source root. Code vectors index the tree under development, so no argument selects another."""

    try:
        resolved = SOURCE_ROOT.resolve(strict=True)
    except OSError as error:
        raise KaizenDenied(
            "DENIED_CODE_VECTOR_WORKSPACE",
            {"message": error.strerror or type(error).__name__,
             "required_action": word('runtime.manage.adapters.vector.workspace_missing')},
            exit_code=2,
        ) from error
    if not resolved.is_dir():
        raise KaizenDenied(
            "DENIED_CODE_VECTOR_WORKSPACE",
            {"path": shown_path(resolved),
             "required_action": word('runtime.manage.adapters.vector.workspace_directory')},
            exit_code=2,
        )
    return resolved


def _devroot(args: Any) -> Path:
    """The folder holding the shared Python environment: dev_root, which must lie inside DEVROOT, else DEVROOT. With
    DEVROOT undeclared no folder stands in for it, and a dev_root alone authorizes nothing."""

    declared = str(os.environ.get("DEVROOT", "")).strip()
    if not declared:
        raise KaizenDenied(
            "DENIED_CODE_VECTOR_DEVROOT",
            {"required_action": word('runtime.manage.adapters.vector.devroot_required')},
            exit_code=2,
        )
    devroot = Path(declared).expanduser()
    raw = str(getattr(args, "dev_root", "") or "").strip()
    candidate = Path(raw).expanduser() if raw else devroot
    if raw and not path_in_root(devroot, candidate):
        raise KaizenDenied(
            "DENIED_CODE_VECTOR_DEVROOT",
            {"field": "dev_root", "roots": ["DEVROOT"],
             "required_action": word('runtime.manage.adapters.vector.devroot_bound', field_dev_root=word('field.dev_root'))},
            exit_code=2,
        )
    try:
        return candidate.resolve(strict=True)
    except OSError as error:
        raise KaizenDenied(
            "DENIED_CODE_VECTOR_DEVROOT",
            {
                "devroot": shown_path(candidate),
                "required_action": word('runtime.manage.adapters.vector.devroot_payload', flag_input_json=language_flag('--input_json'), field_dev_root=word('field.dev_root')),
            },
            exit_code=2,
        ) from error


def _selected_snapshot(args: Any, attribute: str) -> str | None:
    """An operator-supplied snapshot path, else None so the caller resolves the active profile revision.

    Search reads its revision from the active profile, and both resolvers refuse a snapshot
    directory not named by that revision, so a default-revision path here denies the search
    outright whenever the active revision differs.
    """

    value = str(getattr(args, attribute, "") or "").strip()
    return value or None


def _portable_directory(raw: str) -> str:
    value = raw.replace("\\", "/").strip("/")
    if not value or any(part in {"", ".", ".."} for part in value.split("/")):
        raise KaizenDenied(
            "DENIED_CODE_VECTOR_SEARCH_FILTER",
            {"directory": raw, "required_action": word('runtime.manage.adapters.vector.directory')},
            exit_code=2,
        )
    return value


def code_vectors(args: Any) -> dict[str, object]:
    """Dispatch one code-vector action."""

    action = str(getattr(args, "action", None) or "status").strip().lower().replace("_", "-")
    if action not in _ACTIONS:
        raise usage_denial(
            word('runtime.manage.adapters.vector.action', action=action),
            required_action=word('runtime.manage.adapters.vector.help', command_manage_vector=command('manage', 'vector'), flag_help=language_flag('--help')),
        )
    if action == "status":
        return status_read(getattr(args, "limit", None) or 16)
    if action == "profile-inspect":
        workspace = _workspace()
        devroot = _devroot(args)
        configuration = load_code_vector_configuration()
        return {
            **profile_inspect(),
            "configuration": configuration.payload(),
        }
    if action == "profile-promote":
        from kaizen_components import vector_store

        with vector_store.funnel_lifecycle("code-vectors") as lifecycle:
            record = promote_profiles(str(getattr(args, "confirm_promotion", "") or ""))
        return {**record, "funnel_lifecycle": lifecycle}
    if action == "profile-prune":
        from kaizen_components.code_vectors import maintenance
        from kaizen_components import vector_store

        with vector_store.funnel_lifecycle("code-vectors") as lifecycle:
            record = maintenance.prune_profile(str(getattr(args, "profile_id", "") or ""))
        return {**record, "funnel_lifecycle": lifecycle}
    if action == "maintenance":
        # No workspace, DEVROOT, or model configuration is resolved: convergence reads the control
        # inventory and the shard and touches no model plane. EXT-243 permits an explicit operator
        # command to start a funnel and attaches the duty to authenticate the shutdown and report
        # that lifecycle, which is what the wrap discharges; `_retire_owned_funnel` stops only a
        # funnel this block started, never one the operator already had running.
        from kaizen_components.code_vectors import maintenance
        from kaizen_components import vector_store

        with vector_store.funnel_lifecycle("code-vectors") as lifecycle:
            record = maintenance.reconcile_derived()
        return {**record, "funnel_lifecycle": lifecycle}

    workspace = _workspace()
    devroot = _devroot(args)
    configuration = load_code_vector_configuration()
    if action == "vector-update":
        from kaizen_components.code_vectors.generation import vector_update
        from kaizen_components import vector_store

        revision = str(getattr(args, "model_revision", "") or model_revision("embedding"))
        configured_model = configuration.snapshot_path("embedding", revision)
        with vector_store.funnel_lifecycle("code-vectors") as lifecycle:
            record = vector_update(
                devroot=devroot,
                workspace=workspace,
                revision=revision,
                confirmed_projection=getattr(args, "confirm_projection", None),
                lease_token=getattr(args, "lease_token", None),
                model_path=str(configured_model),
                runtime=configuration.embedding_runtime,
                batch_size=16 if getattr(args, "batch_size", None) is None else args.batch_size,
                path_prefix=getattr(args, "path", None),
                max_files=getattr(args, "max_files", None),
            )
        return {
            **record,
            "configuration": configuration.payload(),
            "funnel_lifecycle": lifecycle,
        }
    if action == "reranker-activate":
        from kaizen_components.code_vectors.reranker import activate_reranker

        revision = str(getattr(args, "reranker_revision", "") or model_revision("reranker"))
        validate_current_runtime(configuration.reranker_runtime, devroot, "reranker")
        return {
            **activate_reranker(
                revision=revision,
                model_path=str(configuration.snapshot_path("reranker", revision)),
            ),
            "configuration": configuration.payload(),
        }

    from kaizen_components.code_vectors.search import search

    validate_current_runtime(configuration.embedding_runtime, devroot, "embedding")
    if str(getattr(args, "search_mode", "") or "reranked") == "reranked":
        validate_current_runtime(configuration.reranker_runtime, devroot, "reranker")
    raw_directory = str(getattr(args, "directory", "") or "").strip()
    directory = _portable_directory(raw_directory) if raw_directory else None
    return {
        **search(
            workspace=workspace,
            query=str(getattr(args, "query", "") or ""),
            mode=str(getattr(args, "search_mode", "") or "reranked"),
            scope=str(getattr(args, "search_scope", "") or "chunk"),
            limit=getattr(args, "limit", None) or 20,
            candidate_limit=getattr(args, "candidate_limit", None) or 128,
            model_path=_selected_snapshot(args, "embedding_model_path"),
            reranker_path=_selected_snapshot(args, "reranker_model_path"),
            directory=directory,
            extension=getattr(args, "extension", None),
        ),
        "configuration": configuration.payload(),
    }


__all__ = ["code_vectors"]
