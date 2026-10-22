"""IMPROVE family services: retrospection and next-cycle proposals.

A retrospective is speculative by design: hypotheses and potential proposed changes are
found and developed there, and neither is required. The lab binds to the improvement-lab
proposal surface and anti-patterns to their typed store. IMPROVE consumes LEARNED and cannot
create it. Nothing here changes production behavior; `improve irl` remains under development.
"""

from __future__ import annotations

from kaizen_components.language_text import flag, word

from types import SimpleNamespace
from typing import Any

from kaizen_components.denials import KaizenDenied
from kaizen_components.savmi.contract import UNDER_DEVELOPMENT_NOUNS
from kaizen_components.savmi.service_errors import _no_records
from kaizen_components.savmi.request import _identifier
from kaizen_components.savmi.service_errors import _deferred
from kaizen_components.savmi.request import _limit
from kaizen_components.savmi.request import _payload
from kaizen_components.savmi.request import _reject_extra
from kaizen_components.savmi.search_filters import fetch_limit, read_filters

def _retrospective(leaf, verb: str, options: dict) -> dict[str, Any]:
    """The speculative process record: open one on an anchor, then revise it as it develops."""
    from kaizen_components.improve.retrospective_records import create_retrospective
    from kaizen_components.improve.retrospective_records import purge_retrospectives
    from kaizen_components.improve.retrospective_records import read_retrospective
    from kaizen_components.improve.retrospective_records import revise_retrospective
    from kaizen_components.improve.retrospective_records import search_retrospectives

    if verb == "create":
        return create_retrospective(_payload(options))
    if verb == "purge":
        return purge_retrospectives(_payload(options))
    if verb == "revise":
        payload = _payload(options)
        if "replaces_retrospective_id" in payload:
            raise KaizenDenied(
                "DENIED_ARGUMENT_CONFLICT",
                {"required_action": word('runtime.improve.retrospective.version_conflict', flag_id=flag('--id'))},
                exit_code=2,
            )
        payload["replaces_retrospective_id"] = _identifier(leaf, options)
        return revise_retrospective(payload)
    if verb == "search":
        return search_retrospectives(options.get("--query"), _limit(options) or 50)
    return read_retrospective(_identifier(leaf, options))


def _annotation(leaf, verb: str, options: dict) -> dict[str, Any]:
    from kaizen_components.annotation_records import (
        list_annotations,
        read_annotation,
        search_annotations,
        write_annotation,
    )

    from kaizen_components.savmi.annotation_support import own_layer_payload

    if verb == "add":
        return write_annotation(own_layer_payload(leaf, _payload(options)))
    if verb == "revise":
        payload = _payload(options)
        payload.setdefault("replaces_annotation_id", _identifier(leaf, options))
        return write_annotation(own_layer_payload(leaf, payload))
    if verb == "search":
        query = options.get("--query")
        limit = _limit(options) or 100
        if query:
            return search_annotations({"query": query}, limit)
        return list_annotations({}, limit)
    return read_annotation(_identifier(leaf, options))


def _lab(leaf, verb: str, options: dict) -> dict[str, Any]:
    from kaizen_components.improve.lab import add_proposal
    from kaizen_components.improve.lab import lab_evaluate
    from kaizen_components.improve.lab import list_proposals
    from kaizen_components.improve.lab import read_proposal
    from kaizen_components.improve.lab import record_verdict

    if verb == "propose":
        return add_proposal(_payload(options))
    if verb == "run":
        payload = _payload(options)
        if _limit(options) is not None:
            if payload.get("limit") is not None:
                raise KaizenDenied(
                    "DENIED_ARGUMENT_CONFLICT",
                    {"required_action": word('runtime.improve.lab.limit_conflict', flag_limit=flag('--limit'))},
                    exit_code=2,
                )
            payload["limit"] = _limit(options)
        return lab_evaluate(payload)
    if verb == "record":
        return record_verdict(_payload(options))
    if verb == "search":
        return read_filters(list_proposals(None, fetch_limit(options, 100)), options)
    return read_proposal(_identifier(leaf, options))


def _blocker_eval(leaf, verb, options):
    from kaizen_components.improve.blocker_evaluations import record_blocker_evaluation
    from kaizen_components.improve.blocker_evaluations import return_blocker_evaluation
    from kaizen_components.improve.blocker_evaluations import search_blocker_evaluations

    if verb == "create":
        return record_blocker_evaluation(_payload(options))
    if verb == "search":
        return search_blocker_evaluations(_identifier(leaf, options), _limit(options) or 50)
    return return_blocker_evaluation(_identifier(leaf, options))


def _lab_case(leaf, verb, options):
    from kaizen_components.improve.lab_cases import create_lab_case
    from kaizen_components.improve.lab_cases import return_lab_case
    from kaizen_components.improve.lab_cases import search_lab_cases

    if verb == "create":
        return create_lab_case(_payload(options))
    if verb == "search":
        return search_lab_cases(options)
    return return_lab_case(_identifier(leaf, options))


AREA_HANDLERS = {
    "blocker_eval": _blocker_eval,
    "lab_case": _lab_case,
    "retrospective": _retrospective,
    "annotation": _annotation,
    "lab": _lab,
}


def execute(leaf, options: dict) -> dict[str, Any]:
    if (leaf.family, leaf.area) in UNDER_DEVELOPMENT_NOUNS:
        raise KaizenDenied(
            "DENIED_UNDER_DEVELOPMENT",
            {"leaf": f"{leaf.family} {leaf.area} {leaf.verb}",
             "required_action": word('runtime.improve.area.unavailable')},
            exit_code=2,
        )
    from kaizen_components.savmi.request import prepare_options

    options = prepare_options(leaf, options)
    handler = AREA_HANDLERS[leaf.area]
    return handler(leaf, leaf.verb, options)
