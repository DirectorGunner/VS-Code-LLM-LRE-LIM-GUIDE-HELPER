"""ADAPT family services: execution lifecycle bound to the existing stores.

Program, plan, and task commands name their records explicitly and carry exact revision links.
Blockers, GOTCHAs, LEARNING, and annotations bind to their typed stores.
Every `adapt source` verb answers a typed denial while source intake is under
development; `scope source search` and `scope source return` serve the same source record reads.
Record handlers receive a namespace assembled from the validated strict-JSON input
file; every field still passes the owning service's own validation.
"""
from __future__ import annotations

from kaizen_components.language_text import command, flag, word

from types import SimpleNamespace
from typing import Any
from kaizen_components.denials import KaizenDenied
from kaizen_components.savmi.annotation_support import annotation_search
from kaizen_components.savmi.annotation_support import own_layer_payload
from kaizen_components.savmi.contract import UNDER_DEVELOPMENT_NOUNS
from kaizen_components.savmi.request import _identifier
from kaizen_components.savmi.request import _limit
from kaizen_components.savmi.request import _payload
from kaizen_components.savmi.request import _reject_extra
from kaizen_components.savmi.search_filters import fetch_limit, read_filters
from kaizen_components.savmi.lifecycle_reads import _lifecycle_search
from kaizen_components.savmi.request import _namespace


def _situation(leaf, verb: str, options: dict) -> dict[str, Any]:
    """The current state of the ADAPT cycle around one goal, program, plan, or research record,
    computed from record states in one read. `report` walks the hierarchy from the id given;
    `search` lists the records the report accepts, most recently touched first."""
    from kaizen_components.adapt.situation_report import search_situations
    from kaizen_components.adapt.situation_report import situation_report

    if verb == "search":
        return read_filters(search_situations(fetch_limit(options, 20)), options)
    return situation_report(_identifier(leaf, options))


def _goal(leaf, verb: str, options: dict) -> dict[str, Any]:
    from kaizen_components import goal_records
    import kaizen_components.adapt.goal_lifecycle as adapt_goal_lifecycle

    if verb in ("implement", "complete", "abandon"):
        return adapt_goal_lifecycle.transition_goal(_identifier(leaf, options), _payload(options), action=verb)
    if verb == "search":
        query = options.get("--query")
        limit = _limit(options) or 100
        if query:
            return goal_records.search_goals({"query": query}, limit)
        return goal_records.list_goals(limit, None)
    return goal_records.inspect_goal(_identifier(leaf, options))


def _program(leaf, verb: str, options: dict) -> dict[str, Any]:
    from kaizen_components.adapt.program_resume import append_program_checkpoint
    from kaizen_components.adapt.program_resume import discover_plan_group
    from kaizen_components.adapt.program_resume import resume_program

    if verb == "resume":
        return resume_program(_identifier(leaf, options))
    if verb == "checkpoint":
        return append_program_checkpoint(_identifier(leaf, options), _payload(options))
    if verb == "discover":
        return discover_plan_group(_payload(options) if options.get("--input_json") else {})
    if verb in ("complete", "abandon"):
        import kaizen_components.adapt.program_lifecycle as adapt_program_lifecycle

        return adapt_program_lifecycle.transition_program(_identifier(leaf, options), _payload(options), verb)
    from kaizen_components.program_records import inspect_program, list_programs

    if verb == "search":
        return read_filters(list_programs(fetch_limit(options, 100), None), options)
    return inspect_program(_identifier(leaf, options))


def _task(leaf, verb: str, options: dict) -> dict[str, Any]:
    from kaizen_components.plan_owned_task_records import inspect_task
    from kaizen_components.plan_owned_task_records import list_tasks
    import kaizen_components.adapt.task_lifecycle as adapt_task_lifecycle

    if verb in ("complete", "abandon") and options.get("--batch"):
        from kaizen_components.savmi.batch import run_batch

        return run_batch(leaf, options,
                         lambda task_id, payload: adapt_task_lifecycle.transition_task(task_id, payload, verb))
    if verb in ("complete", "abandon"):
        return adapt_task_lifecycle.transition_task(_identifier(leaf, options), _payload(options), verb)
    if verb == "search":
        plan_id = options.get("--plan")
        if not plan_id:
            raise KaizenDenied(
                "DENIED_PLAN_REQUIRED",
                {"leaf": "adapt task search",
                 "required_action": word('runtime.adapt.task.plan_required', flag_plan=flag('--plan'))},
                exit_code=2,
            )
        # The store applies --status, so the limit counts tasks of that state, however large the plan.
        return read_filters(list_tasks(plan_id, fetch_limit(options, 100, filtered=("--query",)), None,
                                       state=options.get("--status")), options, status=False)
    return inspect_task(_identifier(leaf, options))


def _typed_plan(leaf, verb: str, options: dict, plan_type: str) -> dict[str, Any]:
    """The `plan` and `research` areas share one store; each admits only records of its own type."""
    from kaizen_components.plan_aggregate_records import inspect_plan
    from kaizen_components.plan_aggregate_records import list_plans
    import kaizen_components.adapt.plan_lifecycle as adapt_plan_lifecycle

    if verb == "resume":
        from kaizen_components.adapt.plan_resume import resume_standalone_plan

        return resume_standalone_plan(_identifier(leaf, options), plan_type)
    if verb in ("complete", "abandon"):
        return adapt_plan_lifecycle.transition_plan(_identifier(leaf, options), _payload(options), verb, plan_type)
    if verb == "search":
        return read_filters(list_plans(fetch_limit(options, 100), None, plan_type), options)
    return inspect_plan(_identifier(leaf, options), plan_type, permids=bool(options.get("--permids")))


def _plan(leaf, verb: str, options: dict) -> dict[str, Any]:
    return _typed_plan(leaf, verb, options, "plan")


def _research(leaf, verb: str, options: dict) -> dict[str, Any]:
    return _typed_plan(leaf, verb, options, "research")


def _delegation(leaf, verb: str, options: dict) -> dict[str, Any]:
    from kaizen_components.delegation_reads import read_packet, search_packets
    from kaizen_components.adapt.delegation_records import accept_packet
    from kaizen_components.adapt.delegation_records import prepare_packet

    if verb == "search":
        return search_packets(query=options.get("--query"), status=options.get("--status"),
                              anchor=options.get("--id"), limit=_limit(options))
    anchor = _identifier(leaf, options)
    if verb == "return":
        return read_packet(anchor)
    writer = prepare_packet if verb == "prepare" else accept_packet
    return writer(anchor, _payload(options))


def _blocker(leaf, verb: str, options: dict) -> dict[str, Any]:
    from kaizen_components.adapt.blocker_records import read_blocker, resolve_blocker, reopen_blocker, supersede_blocker
    from kaizen_components.adapt.blocker_records import list_blockers
    from kaizen_components.adapt.blocker_records import open_blocker

    if verb == "create":
        return open_blocker(_payload(options))
    if verb == "search":
        status = options.get("--status")
        listed = list_blockers({"state": status} if status is not None else {},
                               fetch_limit(options, 100, filtered=("--query",)))
        return read_filters(listed, options, status=False)
    blocker_id = _identifier(leaf, options)
    payload = _payload(options)
    if not isinstance(blocker_id, str) or not blocker_id.strip():
        raise KaizenDenied("DENIED_ID_REQUIRED", {"required_action": word('runtime.adapt.blocker.id_required', flag_id=flag('--id'))}, exit_code=2)
    blocker_id = blocker_id.strip()
    if verb == "return":
        _reject_extra(payload, ())
        return read_blocker(blocker_id)
    return {"resolve": resolve_blocker, "reopen": reopen_blocker,
            "supersede": supersede_blocker}[verb](blocker_id, payload)


_LEARNING_CREATE_FIELDS = ("title", "summary", "body", "category", "priority", "surfaced_by_command", "exit_code",
                           "error_excerpt", "repro", "evidence_paths")
_LEARNING_REVISE_FIELDS = ("status", "summary", "body", "category", "priority")


def _gotcha(leaf, verb: str, options: dict) -> dict[str, Any]:
    """GOTCHA reads where the work happens; every GOTCHA write is a `manage gotcha` verb."""
    from kaizen_components.task_records import inspect_record

    if verb == "search":
        return _lifecycle_search("gotcha", options)
    return inspect_record(
        "gotcha", SimpleNamespace(id=_identifier(leaf, options), kind=None)
    )


def _learning(leaf, verb: str, options: dict) -> dict[str, Any]:
    """The first rung of the lesson pipeline: `create` records an observed problem with its
    write-once evidence, and `revise` changes its text, category, priority, and status."""
    from kaizen_components.task_records import inspect_record
    import kaizen_components.adapt.learning_records as adapt_learning_records

    if verb == "create":
        namespace = _namespace(
            _payload(options), _LEARNING_CREATE_FIELDS,
            title_file=None, summary_file=None, body_file=None, error_excerpt_file=None, repro_file=None,
            operation="adapt learning create",
        )
        return adapt_learning_records.create_learning(namespace)
    if verb == "revise":
        namespace = _namespace(
            _payload(options), _LEARNING_REVISE_FIELDS,
            id=_identifier(leaf, options), summary_file=None, body_file=None,
            operation="adapt learning revise",
        )
        return adapt_learning_records.revise_learning(namespace)
    if verb == "search":
        return _lifecycle_search("learning", options)
    return inspect_record(
        "learning", SimpleNamespace(id=_identifier(leaf, options), kind=None)
    )


def _source(leaf, verb: str, options: dict) -> dict[str, Any]:
    if verb == "conform":
        from kaizen_components.adapt.source_records import conform_read

        return conform_read(_payload(options))
    if verb == "submit":
        from kaizen_components.adapt.source_records import submit_candidate

        return submit_candidate(_payload(options))
    from kaizen_components.source_records import source_inspect
    from kaizen_components.source_records import source_query

    if verb == "search":
        return source_query(SimpleNamespace(
            query=options.get("--query"), limit=_limit(options), id=None,
        ))
    return source_inspect(SimpleNamespace(id=_identifier(leaf, options)))


def _annotation(leaf, verb: str, options: dict) -> dict[str, Any]:
    from kaizen_components.annotation_records import read_annotation, write_annotation

    if verb == "add":
        return write_annotation(own_layer_payload(leaf, _payload(options)))
    if verb == "revise":
        payload = _payload(options)
        payload.setdefault("replaces_annotation_id", _identifier(leaf, options))
        return write_annotation(own_layer_payload(leaf, payload))
    if verb == "search":
        return annotation_search(options)
    return read_annotation(_identifier(leaf, options))


AREA_HANDLERS = {
    "situation": _situation,
    "goal": _goal,
    "program": _program,
    "plan": _plan,
    "research": _research,
    "task": _task,
    "delegation": _delegation,
    "blocker": _blocker,
    "gotcha": _gotcha,
    "learning": _learning,
    "source": _source,
    "annotation": _annotation,
}


# A gated read that scope still serves names that route in its denial.
_READ_ROUTES = {("source", "search"): "scope source search", ("source", "return"): "scope source return"}


def execute(leaf, options: dict) -> dict[str, Any]:
    if (leaf.family, leaf.area) in UNDER_DEVELOPMENT_NOUNS:
        action = word('runtime.adapt.area.unavailable')
        route = _READ_ROUTES.get((leaf.area, leaf.verb))
        if route:
            action += word('runtime.adapt.area.source_route', route=command(*route.split()))
        raise KaizenDenied(
            "DENIED_UNDER_DEVELOPMENT",
            {"leaf": f"{leaf.family} {leaf.area} {leaf.verb}", "required_action": action},
            exit_code=2,
        )
    from kaizen_components.savmi.request import prepare_options

    options = prepare_options(leaf, options)
    handler = AREA_HANDLERS[leaf.area]
    return handler(leaf, leaf.verb, options)

