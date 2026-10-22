"""MANAGE family services: preservation, retrieval, reconciliation, observation,
and infrastructure lifecycle bound to the existing operator surfaces.

Protected flows keep their own confirm contracts (database restore and purge,
skills-store apply, vector rebuilds); user-in-the-loop operations stay bound but
their gates ride the services, not this adapter. Areas whose backing subsystem
does not exist yet answer with a typed denial naming the owning plan:
workflow and script registries.
Rules and definitions use individual drafts and exact approved publication.
"""
from __future__ import annotations

from kaizen_components.language_text import flag, word

from types import SimpleNamespace
from typing import Any
from kaizen_components.denials import KaizenDenied
from kaizen_components.manage.configuration_service import _configuration
from kaizen_components.savmi.contract import UNDER_DEVELOPMENT_NOUNS
from kaizen_components.manage.report_service import _report
from kaizen_components.manage.engine_service import _engine
from kaizen_components.manage.gui_service import _gui
from kaizen_components.manage.fleet_service import _fleet
from kaizen_components.manage.workflow_service import _workflow
from kaizen_components.savmi.request import _identifier
from kaizen_components.savmi.request import _limit
from kaizen_components.savmi.request import _payload
from kaizen_components.savmi.request import _reject_extra
from kaizen_components.savmi.search_filters import fetch_limit, read_filters
from kaizen_components.savmi.service_errors import _no_records


def _flag_payload(options: dict, names: tuple[str, ...]) -> dict[str, Any]:
    """Build a service payload from named flags, omitting the ones the caller did not pass.

    A leaf whose whole input is a handful of scalars names its fields as flags, so `--help` lists
    them, rather than hiding them behind a payload key in a file. A boolean flag arrives as True
    and is passed through as True; everything else arrives as its string value.
    """
    payload: dict[str, Any] = {}
    for name in names:
        value = options.get(f"--{name}")
        if value is None or value is False:
            continue
        payload[name] = value
    return payload


def _session_search(options: dict, search, check, scope: dict[str, Any]) -> dict[str, Any]:
    """One shape for both session planes: with --query, the text search over what the plane
    holds; without it, the most recent sessions. --status narrows either to one session state."""
    limit = _limit(options)
    status = options.get("--status")
    query = options.get("--query")
    if query:
        payload = {**scope, "search_text": query}
        if limit is not None:
            payload["limit"] = limit
        if status is not None:
            payload["state"] = status
        return search(payload)
    listing = {**scope, "list_recent": limit or 50}
    if status is not None:
        listing["in_state"] = status
    return check(listing)


def _database(leaf, verb: str, options: dict) -> dict[str, Any]:
    if verb == "schema":
        from kaizen_components.manage.reference_service import execute

        return execute(leaf, options)
    from kaizen_components import db

    if verb == "prune":
        if options.get("--abandoned_work"):
            from kaizen_components.manage.work_allocation_prune import prune_abandoned_work

            return prune_abandoned_work()
        from kaizen_components.savmi.help_text import render_leaf

        return {"status": "OK", "message": render_leaf(leaf.family, leaf.area, leaf.verb)}
    if verb == "reconcile":
        from kaizen_components.paths import ensure_data_dirs, stored_path

        payload = _payload(options)
        _reject_extra(payload, ("repair_empty_planning",))
        repair = payload.get("repair_empty_planning", False)
        if type(repair) is not bool:
            raise KaizenDenied("DENIED_USAGE", {"required_action": word('runtime.manage.database.empty_planning_boolean')}, exit_code=2)

        # The project check has confirmed the data root and its required folders (kaizen_components.project_check).
        # Reconcile makes whichever of its record, work, generation and user folders are still missing, and the
        # payload names the ones it made.
        created = ensure_data_dirs()
        result = db.initialize(repair_empty_planning=True) if repair else db.initialize()
        from kaizen_components.plan_state import reconcile_states

        return {"status": "OK", "message": word('runtime.manage.database.initialized'),
                "schema": result, "states": reconcile_states(),
                "created": [stored_path(path) for path in created]}
    if verb == "backup":
        return {"status": "OK", **db.backup_db()}
    if verb == "restore":
        from kaizen_components.db_recovery.apply import apply_restore
        from kaizen_components.db_recovery.planning import RestoreTargets, plan_restore

        payload = _payload(options)
        _reject_extra(payload, ("action", "backup_dir", "confirm_plan",
                                "accept_missing_rescue", "reason"))
        action = str(payload.get("action") or "plan").strip().lower()
        targets = RestoreTargets.current()
        if action == "plan":
            return {"status": "OK",
                    **plan_restore(payload.get("backup_dir"), targets=targets)}
        if action == "apply":
            confirmed = apply_restore(
                payload.get("backup_dir"), targets=targets,
                confirm_plan=payload.get("confirm_plan"),
                accept_missing_rescue=bool(payload.get("accept_missing_rescue")),
            )
            return {"status": "OK", **confirmed}
        raise KaizenDenied(
            "DENIED_USAGE",
            {"message": word('runtime.manage.database.restore_action'),
             "required_action": word('runtime.manage.database.restore_sequence')},
            exit_code=2,
        )
    if verb == "purge":
        from kaizen_components.manage.record_purge import record_purge

        # The domain owner validates the complete canonical payload, including saved-plan identity.
        payload = _payload(options)
        namespace = SimpleNamespace(
            action=payload.get("action"), confirm_plan=payload.get("confirm_plan"), id=payload.get("id"),
            kind=payload.get("kind"),
            payload_json_file=options.get("--input_json"),
        )
        return record_purge(namespace, prepared_payload=payload)
    raise _no_records(leaf)


def _intake(leaf, verb: str, options: dict) -> dict[str, Any]:
    from kaizen_components.manage.content_store_records import list_content_stores
    from kaizen_components.manage.content_store_records import read_content_store
    from kaizen_components.manage.content_store_records import register_content_store
    from kaizen_components.manage.intake_records import admit_object
    from kaizen_components.manage.intake_records import reconcile_intake
    from kaizen_components.manage.intake_records import stage_object

    if verb == "register":
        return register_content_store(_payload(options))
    if verb == "stage":
        return stage_object(_payload(options))
    if verb == "admit":
        return admit_object(_payload(options))
    if verb == "reconcile":
        return reconcile_intake(_payload(options))
    if verb == "search":
        status = options.get("--status")
        listed = list_content_stores({"state": status} if status is not None else {})
        return read_filters(listed, options, status=False)
    return read_content_store(_identifier(leaf, options))


def _provider_session(leaf, verb: str, options: dict) -> dict[str, Any]:
    """Observed third-party transcripts. `register` records one transcript and imports what it
    holds, `reconcile` imports appended bytes, and `group` associates transcripts with one campaign
    including restarts. Reads expose logical sessions and their source records. Every leaf is task-free;
    register and reconcile retain their `import_attempt` audit rows."""
    from kaizen_components.session_import.imports import reconcile_sessions, register_session
    from kaizen_components.session_import.session_reads import (
        check_provider_sessions,
        search_provider_sessions,
    )

    if verb == "register":
        return register_session(_payload(options))
    if verb == "group":
        from kaizen_components.session_import.campaign_groups import group_sessions

        return group_sessions(_payload(options))
    if verb == "separate":
        from kaizen_components.session_import.campaign_migration import separate_campaign_storage

        return separate_campaign_storage(_payload(options))
    if verb == "reconcile":
        return reconcile_sessions(_payload(options))
    if verb == "search":
        return _session_search(options, search_provider_sessions, check_provider_sessions,
                               _flag_payload(options, ("provider", "by_session_id")))
    return check_provider_sessions(_flag_payload(options, (
        "by_session_id", "list_recent", "provider", "drift", "total", "in_state", "timeline")))


def _kaizen_session(leaf, verb: str, options: dict) -> dict[str, Any]:
    """The Kaizen-driven conversation chain. `check` reads status, listings, and one-session
    detail, `search` reads message text or, without --query, the most recent sessions, both
    narrowed to one harness by --id, and `mutate` sets the two owner-settable columns. No
    `reconcile`: the chain is written by Kaizen's own lifecycle, so link integrity is already
    `verify database check --integrity`."""
    from kaizen_components.session_record_store.session_reads import (
        check_kaizen_sessions,
        mutate_kaizen_session,
        search_kaizen_sessions,
    )

    if verb == "mutate":
        return mutate_kaizen_session(_payload(options))
    if verb == "search":
        scope = _flag_payload(options, ("by_session_id",))
        if options.get("--id"):
            scope["harness_id"] = options["--id"]
        return _session_search(options, search_kaizen_sessions, check_kaizen_sessions, scope)
    return check_kaizen_sessions(_flag_payload(options, (
        "by_session_id", "by_task_id", "list_recent", "total", "in_state", "timeline")))


# The fields that name a remote endpoint. A `register` payload carrying any of them registers an
# endpoint, and one carrying none relinks a local model in the workspace catalog.
_ENDPOINT_FIELDS = ("base_url", "lanes", "model", "priority", "node_id", "summary")


def _model(leaf, verb: str, options: dict) -> dict[str, Any]:
    """Local models in the workspace catalog, and the registry of remote model endpoints.

    `search`, `return`, and `purge` act on endpoints. `probe` probes the anchored endpoint, or with
    no anchor every configured local backend and every enabled endpoint.
    """
    from kaizen_components import backend_registry

    if verb == "search":
        rows = backend_registry.list_endpoints(limit=fetch_limit(options, 100, filtered=("--query",)))
        return read_filters({"status": "OK", "count": len(rows), "records": rows}, options, status=False)
    if verb == "return":
        return backend_registry.endpoint_record(_identifier(leaf, options))
    payload = _payload(options)
    if verb == "purge":
        _reject_extra(payload, ())
        return backend_registry.remove_endpoint(_identifier(leaf, options))
    if verb == "probe":
        _reject_extra(payload, ())
        if options.get("--id"):
            return backend_registry.probe_endpoints(options["--id"])
        from kaizen_components.model_monitor import model_monitor

        snapshot = model_monitor(SimpleNamespace(watch=False, interval=None, probe=True, hold=0, model=None,
                                                human=not bool(options.get("--output_json"))))
        return {**snapshot, "endpoints": backend_registry.probe_endpoints()}
    if verb == "register" and any(name in payload for name in _ENDPOINT_FIELDS):
        _reject_extra(payload, _ENDPOINT_FIELDS)
        return backend_registry.add_endpoint(payload)
    _reject_extra(payload, ("workspace_root", "action", "target_id", "model_id", "path"))
    action = payload.get("action") or ("relink" if verb == "register" else "check")
    from kaizen_components.model_catalog_reconcile import reconcile_catalog
    from kaizen_components.paths import declared_path_value

    return reconcile_catalog({
        "workspace_root": declared_path_value(payload.get("workspace_root"), field="workspace_root"),
        "action": action,
        "target_id": payload.get("target_id"), "model_id": payload.get("model_id"),
        "path": declared_path_value(payload.get("path"), field="path", model_asset=True),
    })


def _runtime(leaf, verb: str, options: dict) -> dict[str, Any]:
    from kaizen_components.comfy_runtime import comfy_runtime

    if verb in ("start", "stop", "reconcile"):
        payload = _payload(options) if options.get("--input_json") else {}
        _reject_extra(payload, ("endpoint", "timeout", "reason"))
        action = {"start": "start", "stop": "stop", "reconcile": "status"}[verb]
        return comfy_runtime({
            "action": action, "endpoint": payload.get("endpoint"),
            "timeout": payload.get("timeout"),
        })
    raise _no_records(leaf)


def _skill(leaf, verb: str, options: dict) -> dict[str, Any]:
    """Skill links, indexes and validation through the skill-management facade, and the validated
    skill-context snapshot, which `reconcile` plans, or applies once the plan hash is confirmed. The
    snapshot covers every skill in the store, so `reconcile` takes no skill field.
    """
    from kaizen_components.manage.skill_dispatch import _require_skill_plan_confirmation
    from kaizen_components.manage.skill_dispatch import _skill_management_dispatch

    if verb not in ("search", "register", "rebuild", "reconcile"):
        raise _no_records(leaf)
    payload = _payload(options) if options.get("--input_json") else {}
    _reject_extra(payload, ("action", "store_root", "host", "confirm_plan") + (() if verb == "reconcile" else ("skill",)))
    from kaizen_components.paths import declared_path_value

    namespace = SimpleNamespace(
        action=payload.get("action") or ("status" if verb == "search" else "plan"),
        skill=payload.get("skill"),
        store_root=declared_path_value(payload.get("store_root"), field="store_root"),
        host=payload.get("host"), confirm_plan=payload.get("confirm_plan"),
    )
    if verb == "reconcile":
        from kaizen_components.skill_context import context_sync

        if str(namespace.action).strip().lower() == "apply":
            _require_skill_plan_confirmation(namespace)
        return context_sync(namespace)
    result = _skill_management_dispatch(verb, namespace)
    return read_filters(result, options, status=False) if verb == "search" else result


def _vector(leaf, verb: str, options: dict) -> dict[str, Any]:
    # Load the code-vector command only after the control database has finished importing.
    from kaizen_components.manage.vector_commands import code_vectors

    payload = _payload(options) if options.get("--input_json") else {}
    action = {
        "rebuild": "vector-update", "activate": "reranker-activate",
        "reconcile": "maintenance", "search": "status", "prune": "profile-prune",
    }.get(verb)
    if action is None:
        raise _no_records(leaf)
    if verb == "rebuild" and _limit(options) is not None:
        # --limit is the file cap of one pass; the payload field of the same meaning may not
        # also be given, so the cap has exactly one source.
        if payload.get("max_files") is not None:
            raise KaizenDenied(
                "DENIED_ARGUMENT_CONFLICT",
                {"required_action": word('runtime.manage.vector.limit_conflict', flag_limit=flag('--limit'))},
                exit_code=2,
            )
        payload["max_files"] = _limit(options)
    from kaizen_components.paths import declared_path_value

    namespace = SimpleNamespace(action=action, **{
        key.replace("-", "_"): (
            declared_path_value(payload.get(key), field=key,
                                model_asset=key in ("embedding_model_path", "reranker_model_path"))
            if key in ("workspace_root", "dev_root", "embedding_model_path", "reranker_model_path", "path")
            else payload.get(key))
        for key in ("workspace_root", "dev_root", "limit", "model_revision",
                    "embedding_model_path", "reranker_revision",
                    "reranker_model_path", "confirm_projection", "lease_token",
                    "confirm_promotion", "batch_size", "path", "max_files", "profile_id")
    })
    from kaizen_components.vector_presentation import human_scope

    with human_scope(not options.get('--output_json')):
        result = code_vectors(namespace)
    return read_filters(result, options, status=False) if verb == "search" else result




def _graph(leaf, verb: str, options: dict) -> dict[str, Any]:
    """The harness graph entry: the active project is the source root the harness serves, passed to every verb."""
    from kaizen_components.manage.graph_service import execute
    from kaizen_components.paths import SOURCE_ROOT

    return execute(leaf, verb, options, SOURCE_ROOT)


def _profile(leaf, verb: str, options: dict) -> dict[str, Any]:
    from kaizen_components.session_record_store.mode_profiles import mode_profile

    if verb == "return":
        return mode_profile(SimpleNamespace(name=_identifier(leaf, options), action="show"))
    payload = _payload(options) if options.get("--input_json") else {}
    result = mode_profile(SimpleNamespace(
        name=payload.get("name"), payload_json=None,
        payload_json_file=options.get("--input_json"),
        action=payload.get("action"),
    ), prepared_payload=payload)
    return read_filters(result, options, status=False) if verb == "search" else result


def _annotation_area(leaf, verb: str, options: dict) -> dict[str, Any]:
    """Notes of one family, pinned to that family's layer.

    `add` and `revise` record something the family noticed while doing its own work.
    `own_layer_payload` denies a payload naming a different layer instead of correcting it,
    because a caller writing another family's layer is asserting work it did not do.
    """

    from kaizen_components.annotation_records import list_annotations
    from kaizen_components.manage.annotation_records import purge_annotations
    from kaizen_components.annotation_records import read_annotation
    from kaizen_components.annotation_records import search_annotations
    from kaizen_components.annotation_records import write_annotation
    from kaizen_components.savmi.annotation_support import own_layer_payload

    if verb == "add":
        return write_annotation(own_layer_payload(leaf, _payload(options)))
    if verb == "revise":
        payload = _payload(options)
        payload.setdefault("replaces_annotation_id", _identifier(leaf, options))
        return write_annotation(own_layer_payload(leaf, payload))
    if verb == "purge":
        # Deletion by id on the owner's instruction; the only path that removes a note.
        return purge_annotations(_payload(options))
    if verb == "search":
        query = options.get("--query")
        limit = _limit(options) or 100
        if query:
            return search_annotations({"query": query}, limit)
        return list_annotations({}, limit)
    return read_annotation(_identifier(leaf, options))


_GOTCHA_CREATE_FIELDS = ("learned_id", "title", "summary", "body", "fix_plan_id")
_GOTCHA_REVISE_FIELDS = ("status", "summary", "body", "fix_plan_id")


def _gotcha(leaf, verb: str, options: dict) -> dict[str, Any]:
    """The last rung of the lesson pipeline, written only here. `create` and `revise` pass the
    owner's permission gate after the writer admits their payload and before its transaction
    opens, so a payload that cannot be written is refused without asking."""
    from kaizen_components.task_records import inspect_record
    import kaizen_components.manage.gotcha_records as manage_gotcha_records
    from kaizen_components.savmi.lifecycle_reads import _lifecycle_search
    from kaizen_components.savmi.request import _namespace

    if verb == "create":
        from kaizen_components.manage.gotcha_records import promote_learned_to_gotcha
        from kaizen_components.manage.gotcha_permission import confirm_owner_permission

        namespace = _namespace(
            _payload(options), _GOTCHA_CREATE_FIELDS,
            title_file=None, summary_file=None, body_file=None, operation="manage gotcha create",
        )
        return promote_learned_to_gotcha(namespace, admitted=lambda: confirm_owner_permission("create"))
    if verb == "revise":
        from kaizen_components.manage.gotcha_permission import confirm_owner_permission

        namespace = _namespace(
            _payload(options), _GOTCHA_REVISE_FIELDS,
            id=_identifier(leaf, options), summary_file=None, body_file=None,
            operation="manage gotcha revise",
        )
        return manage_gotcha_records.revise_gotcha(namespace, admitted=lambda: confirm_owner_permission("revise"))
    if verb == "purge":
        from kaizen_components.manage.gotcha_purge import purge_gotchas

        return purge_gotchas(_payload(options))
    if verb == "search":
        return _lifecycle_search("gotcha", options)
    return inspect_record("gotcha", SimpleNamespace(id=_identifier(leaf, options), kind=None))


def _harness(leaf, verb: str, options: dict) -> dict[str, Any]:
    """The durable harness registry: which control surfaces exist, what is installed, and
    what is controlling sessions right now. `reconcile` probes and records; reads serve the
    registry with zero engine, daemon, or runtime starts."""
    from kaizen_components.manage.harness_registry import list_harnesses
    from kaizen_components.manage.harness_registry import read_harness
    from kaizen_components.manage.harness_registry import reconcile_harnesses

    if verb == "reconcile":
        return reconcile_harnesses()
    if verb == "status":
        # The harness status: doctrine drift and the waiting work. It computes from rows
        # and stores nothing, so it needs no task gate.
        from kaizen_components.manage.harness_status import SECTION_NAMES
        from kaizen_components.manage.harness_status import harness_status

        return harness_status(tuple(name for name in SECTION_NAMES if options.get(f"--{name}")))
    if verb == "search":
        return list_harnesses(options.get("--query"), _limit(options) or 50)
    return read_harness(_identifier(leaf, options))


def _projects(leaf, verb: str, options: dict) -> dict[str, Any]:
    """Each project's Kaizen folder: `initialize` makes, repairs, or rebinds the selected project's."""
    from kaizen_components.manage.project_initialize import initialize

    return initialize()


def _bootstrap(leaf, verb: str, options: dict) -> dict[str, Any]:
    """The instruction-file projection. `sync` records docs/BOOTSTRAP.md as one generation of
    template sections: a plan by default, applied on the reported confirm_plan hash or on an
    owner Scope answer. `render` writes the outputs and `check` compares them with disk; both
    take everything from the newest sync and the served doctrine generation, so neither
    carries a payload. `search` and `return` read the sync generations."""
    from kaizen_components.doctrine import bootstrap_sync
    from kaizen_components.doctrine import bootstrap_maintenance as bootstrap

    if verb in ("render", "check"):
        return bootstrap.bootstrap_operation(check=(verb == "check"))
    if verb == "search":
        return bootstrap_sync.search_syncs(namespace_id=bootstrap.configuration().namespace_id,
                                               query=options.get("--query"), limit=_limit(options) or 50)
    if verb == "return":
        return bootstrap_sync.return_sync(namespace_id=bootstrap.configuration().namespace_id,
                                              identifier=options.get("--id"))
    namespace_id = bootstrap.configuration().namespace_id
    confirm_plan = options.get("--confirm_plan")
    if not options.get("--apply"):
        if confirm_plan is not None or "--input_json" in options:
            raise KaizenDenied(
                "DENIED_BOOTSTRAP_SYNC",
                {"reason": word('runtime.manage.bootstrap.plan_inputs'),
                 "required_action": word('runtime.manage.bootstrap.apply_inputs', flag_input_json=flag('--input_json'), flag_confirm_plan=flag('--confirm_plan'), flag_apply=flag('--apply'))},
                exit_code=2,
            )
        return bootstrap_sync.plan_sync(root=bootstrap.DATA_ROOT, namespace_id=namespace_id)
    authorization = None
    if "--input_json" in options:
        payload = _payload(options)
        _reject_extra(payload, ("authorization",))
        authorization = payload.get("authorization")
    return bootstrap_sync.apply_sync(
        root=bootstrap.DATA_ROOT, namespace_id=namespace_id, confirm_plan=confirm_plan, authorization=authorization,
        refresh=lambda: bootstrap.bootstrap_operation(check=False))


def _cli(leaf, verb: str, options: dict) -> dict[str, Any]:
    """Render aggregate help or regenerate its command reference."""
    if verb == "commands":
        from kaizen_components.manage.reference_service import execute

        return execute(leaf, options)

    from kaizen_components.savmi.help_text import render_all

    return {"status": "OK", "message": render_all()}


def _languages(leaf, verb, options):
    from kaizen_components.manage.languages_service import execute
    return execute(leaf, verb, options)


def _evidence(leaf, verb, options):
    from kaizen_components.manage.evidence_history import read_evidence
    from kaizen_components.manage.evidence_history import search_evidence

    if verb == "return":
        return read_evidence(_identifier(leaf, options))
    return search_evidence(options.get("--query"), options.get("--kind"), _limit(options) or 50)


def _rules(leaf, verb, options):
    from kaizen_components.manage.rules_service import execute

    return execute(leaf, verb, options)


AREA_HANDLERS = {
    "languages": _languages,
    "rules": _rules,
    "definitions": _rules,
    "evidence": _evidence,
    "annotation": _annotation_area,
    "gotcha": _gotcha,
    "bootstrap": _bootstrap,
    "cli": _cli,
    "database": _database,
    "harness": _harness,
    "projects": _projects,
    "intake": _intake,
    "provider_session": _provider_session,
    "kaizen_session": _kaizen_session,
    "model": _model,
    "runtime": _runtime,
    "workflow": _workflow,
    "skills": _skill,
    "vector": _vector,
    "graph": _graph,
    "report": _report,
    "configuration": _configuration,
    "profile": _profile,
    "fleet": _fleet,
    "gui": _gui,
    "engines": _engine,
}


def execute(leaf, options: dict) -> dict[str, Any]:
    if (leaf.family, leaf.area) in UNDER_DEVELOPMENT_NOUNS:
        raise KaizenDenied(
            "DENIED_UNDER_DEVELOPMENT",
            {"leaf": f"{leaf.family} {leaf.area} {leaf.verb}",
             "required_action": word('runtime.manage.area.unavailable')},
            exit_code=2,
        )
    from kaizen_components.savmi.request import prepare_options

    options = prepare_options(leaf, options)
    handler = AREA_HANDLERS[leaf.area]
    return handler(leaf, leaf.verb, options)

