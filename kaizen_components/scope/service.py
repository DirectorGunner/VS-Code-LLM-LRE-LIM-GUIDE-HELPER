"""SCOPE family services: SAVMI leaves bound to the existing planning stores.

Each leaf translates its declared flags onto the exact domain-service contract
that already guards the store (goal_records, plan/task aggregates, plan_qa,
source locks). The strict JSON --input_json passes through to
the same bounded loader the services already use, so payload validation
and provenance stay single-sourced. `scope source transcript`
fetches a video's caption tracks beneath generation/transcriptor/YT_transcripts and writes no record.
"""
from __future__ import annotations

from kaizen_components.denial_display import attach_denial

from kaizen_components.language_text import flag, word

import argparse
from types import SimpleNamespace
from typing import Any
from kaizen_components.denials import KaizenDenied
from kaizen_components.paths import shown_error
from kaizen_components.savmi.contract import UNDER_DEVELOPMENT_NOUNS
from kaizen_components.savmi.search_filters import fetch_limit, read_filters
from kaizen_components.savmi.request import _identifier
from kaizen_components.savmi.request import _limit
from kaizen_components.savmi.request import _payload
from kaizen_components.savmi.request import _reject_extra
from kaizen_components.savmi.request import _required_field
from kaizen_components.savmi.annotation_support import annotation_search
from kaizen_components.savmi.annotation_support import own_layer_payload


def _program(leaf, verb: str, options: dict) -> dict[str, Any]:
    """Author the program record: its text and its member manifest, and the order of its members.

    SCOPE defines; ADAPT executes. These verbs never write a checkpoint, and `reorder` moves the members as
    `scope plan task_reorder` moves the tasks of a plan.
    """

    from kaizen_components.scope.program_authoring import create_program
    from kaizen_components.program_records import inspect_program
    from kaizen_components.program_records import list_programs
    from kaizen_components.scope.program_authoring import reorder_members
    from kaizen_components.scope.rehash import rehash_program
    import kaizen_components.scope.program_authoring as scope_program_authoring

    if verb == "create":
        return create_program(_payload(options))
    if verb == "revise":
        return scope_program_authoring.revise_program(_identifier(leaf, options), _payload(options))
    if verb == "reorder":
        return reorder_members(_identifier(leaf, options), _payload(options))
    if verb == "rehash":
        return rehash_program(_identifier(leaf, options))
    if verb == "search":
        return read_filters(list_programs(fetch_limit(options, 100), None), options)
    return inspect_program(_identifier(leaf, options))


def _goal(leaf, verb: str, options: dict) -> dict[str, Any]:
    from kaizen_components import goal_records
    import kaizen_components.scope.goal_authoring as scope_goal_authoring

    if verb == "create":
        return scope_goal_authoring.create_goal(_payload(options))
    if verb == "revise":
        return scope_goal_authoring.revise_goal(_identifier(leaf, options), _payload(options))
    if verb == "search":
        query = options.get("--query")
        limit = _limit(options) or 100
        if query:
            return goal_records.search_goals({"query": query}, limit)
        return goal_records.list_goals(limit, None)
    return goal_records.inspect_goal(_identifier(leaf, options))


def _typed_plan(leaf, verb: str, options: dict, plan_type: str) -> dict[str, Any]:
    """The `plan` and `research` areas share one store; each admits only records of its own type."""
    from kaizen_components.plan_aggregate_records import inspect_plan
    from kaizen_components.plan_aggregate_records import list_plans
    from kaizen_components.scope.rehash import rehash_plan
    import kaizen_components.scope.plan_authoring as scope_plan_authoring

    if options.get("--initialize") is not None:
        if options.get("--input_json"):
            raise KaizenDenied(
                "DENIED_FLAG_CONFLICT",
                {"fields": ["--initialize", "--input_json"],
                 "required_action": word('runtime.scope.initialize.conflict', flag_initialize=flag('--initialize'),
                                         flag_input_json=flag('--input_json'))},
                exit_code=2,
            )
        from kaizen_components.scope.work_initialization import initialize_work

        return initialize_work(options["--initialize"], plan_type)
    permids = bool(options.get("--permids"))
    if verb == "create":
        from kaizen_components.scope.plan_request_routes import create_from_files

        return create_from_files(options.get("--input_json"), leaf, plan_type, permids=permids)
    if verb == "revise":
        if options.get("--doctrine_ids") is not None:
            # The flag form names the list alone and revises the record's current revision.
            from kaizen_components.plan_doctrine_ids import flag_ids

            payload = flag_ids(options["--doctrine_ids"], has_file=bool(options.get("--input_json")))
            return scope_plan_authoring.revise_plan(
                _identifier(leaf, options), payload, plan_type, permids=permids, at_head=True)
        from kaizen_components.scope.plan_request_routes import revise_from_file

        plan_id = _identifier(leaf, options)
        if not options.get("--input_json"):
            from kaizen_components.db import read_retry
            from kaizen_components.plan_task_support import _plan_row

            work_path = read_retry(lambda conn: _plan_row(conn, plan_id, plan_type))["work_path"]
            raise KaizenDenied(
                "DENIED_REQUEST_FILE_REQUIRED",
                {"id": plan_id, "required_name": "PLAN_REVISION_<yyyyMMddHHmmss>.json", "work_path": work_path,
                 "required_action": word('runtime.scope.request.revision_file_required',
                                         form="PLAN_REVISION_<yyyyMMddHHmmss>.json", work_path=work_path,
                                         flag_input_json=flag('--input_json'))},
                exit_code=2,
            )
        return revise_from_file(plan_id, options["--input_json"], leaf, plan_type, permids=permids)
    if verb == "rehash":
        return rehash_plan(_identifier(leaf, options), plan_type)
    if verb == "search":
        return read_filters(list_plans(fetch_limit(options, 100), None, plan_type), options)
    return inspect_plan(_identifier(leaf, options), plan_type, permids=permids)


def _plan(leaf, verb: str, options: dict) -> dict[str, Any]:
    if verb == "task_reorder":
        from kaizen_components.scope.task_order_records import reorder_tasks

        # Orders the tasks of a plan or of a research record: the task store is one.
        return reorder_tasks(_identifier(leaf, options), _payload(options))
    if verb.startswith("draft_"):
        return _draft(leaf, verb.removeprefix("draft_"), options)
    return _typed_plan(leaf, verb, options, "plan")


def _research(leaf, verb: str, options: dict) -> dict[str, Any]:
    return _typed_plan(leaf, verb, options, "research")


def _task(leaf, verb: str, options: dict) -> dict[str, Any]:
    from kaizen_components.plan_owned_task_records import inspect_task
    from kaizen_components.plan_owned_task_records import list_tasks
    from kaizen_components.scope.rehash import rehash_task

    if verb == "create":
        from kaizen_components.scope.plan_request_routes import create_task_from_file

        return create_task_from_file(options.get("--input_json"), leaf)
    if verb == "revise" and options.get("--batch"):
        from kaizen_components.scope.plan_request_routes import revise_tasks_from_batch

        return revise_tasks_from_batch(options, leaf)
    if verb == "revise":
        from kaizen_components.scope.plan_request_routes import revise_task_from_file

        return revise_task_from_file(_identifier(leaf, options), options.get("--input_json"), leaf)
    if verb == "rehash":
        return rehash_task(_identifier(leaf, options))
    if verb == "delete":
        from kaizen_components.scope.task_order_records import delete_task

        return delete_task(_identifier(leaf, options), _payload(options))
    if verb == "search":
        plan_id = options.get("--plan")
        if not plan_id:
            raise KaizenDenied(
                "DENIED_PLAN_REQUIRED",
                {"leaf": "scope task search",
                 "required_action": word('runtime.scope.task.plan_required', flag_plan=flag('--plan'))},
                exit_code=2,
            )
        return read_filters(list_tasks(plan_id, fetch_limit(options, 100), None), options,
                            status=False)
    return inspect_task(_identifier(leaf, options))


def _draft(leaf, verb: str, options: dict) -> dict[str, Any]:
    """The plan area's draft_ verbs, named here without their prefix, work on DRAFT.jsonl in the folder --id names; only
    promote writes records."""
    from kaizen_components.scope import draft_verbs

    record_id = _identifier(leaf, options)
    if verb in ("check", "show", "fix"):
        return {"check": draft_verbs.check_draft, "show": draft_verbs.show, "fix": draft_verbs.fix}[verb](record_id)
    payload = _payload(options)
    if verb == "promote":
        from kaizen_components.scope.draft_promote import promote

        return promote(record_id, payload)
    if verb in ("add", "insert"):
        return draft_verbs.add(record_id, payload, insert=verb == "insert")
    return {"revise": draft_verbs.revise, "remove": draft_verbs.remove, "move": draft_verbs.move}[verb](
        record_id, payload)


def _question_args(action: str, record_id: str | None, *, body: str | None = None,
                   summary: str | None = None,
                   evidence_ref: str | None = None, **fields) -> SimpleNamespace:
    return SimpleNamespace(
        action=action, id=record_id, limit=None, body=body, body_file=None, summary=summary, summary_file=None,
        # The transcript citation behind an owner answer. Optional: an answer given at a terminal
        # has no transcript to cite, while one transcribed from an observed session does.
        evidence_ref=evidence_ref, **fields,
    )


def _question(leaf, verb: str, options: dict) -> dict[str, Any]:
    from kaizen_components.scope.plan_qa_records import plan_qa

    guards = ("expected_content_hash", "expected_record_revision_id")
    if verb == "ask":
        payload = _payload(options)
        _reject_extra(payload, ("record_id", "question", "expected_record_revision_id"))
        record_id = _required_field(payload, "record_id", leaf)
        question = _required_field(payload, "question", leaf)
        return plan_qa(_question_args("add", record_id, body=question,
                                     **{key: payload.get(key) for key in guards}))
    if verb == "revise":
        anchor = _identifier(leaf, options)
        payload = _payload(options)
        _reject_extra(payload, ("question", "supersede_reason", *guards))
        if "supersede_reason" in payload and "question" in payload:
            raise KaizenDenied(
                "DENIED_FIELD_CONFLICT",
                {"fields": ["question", "supersede_reason"],
                 "required_action": word('runtime.scope.question.revision_conflict')},
                exit_code=2,
            )
        if "supersede_reason" in payload:
            reason = _required_field(payload, "supersede_reason", leaf)
            return plan_qa(_question_args("supersede", anchor, summary=reason,
                                         **{key: payload.get(key) for key in guards}))
        question = _required_field(payload, "question", leaf)
        return plan_qa(_question_args("revise-question", anchor, body=question,
                                     **{key: payload.get(key) for key in guards}))
    if verb == "search":
        return read_filters(plan_qa(_question_args("list", _identifier(leaf, options))), options)
    return plan_qa(_question_args("inspect", _identifier(leaf, options)))


_ANSWERED_BY = ("owner", "model", "joint")


def _answer(leaf, verb: str, options: dict) -> dict[str, Any]:
    """Answers live on their question's row, so every answer write anchors on the question id, and the search
    on the goal, program, plan or research record the questions were asked of."""
    from kaizen_components.scope.plan_qa_records import plan_qa

    if verb == "unanswered":
        from kaizen_components.scope.unanswered_questions import execute as unanswered

        return unanswered(options)

    guards = ("expected_content_hash", "expected_record_revision_id")
    if verb in ("create", "revise"):
        anchor = _identifier(leaf, options)
        payload = _payload(options)
        _reject_extra(payload, ("answer", "answered_by", "decision", "evidence_ref", "turn_id", *guards))
        answer = _required_field(payload, "answer", leaf)
        if "answered_by" in payload and payload["answered_by"] not in _ANSWERED_BY:
            raise KaizenDenied(
                "DENIED_FIELD_VALUE",
                {"field": "answered_by", "value": payload["answered_by"], "allowed": list(_ANSWERED_BY),
                 "required_action": word('runtime.scope.answer.attribution')},
                exit_code=2,
            )
        return plan_qa(_question_args(
            "answer" if verb == "create" else "replace-answer", anchor, body=answer,
            decision=payload.get("decision"),
            evidence_ref=payload.get("evidence_ref"), turn_id=payload.get("turn_id"),
            **{key: payload[key] for key in (*guards, "answered_by") if key in payload}))
    if verb == "search":
        listed = plan_qa(_question_args("list", _identifier(leaf, options)))
        answered = [record for record in listed["records"] if record["answer"] is not None]
        cap = _limit(options)
        if cap is not None:
            answered = answered[:cap]
        return {**listed, "records": answered, "count": len(answered)}
    return plan_qa(_question_args("inspect", _identifier(leaf, options)))


def _source_transcript(leaf, options: dict) -> dict[str, Any]:
    """Fetch one video's English caption tracks beneath generation/transcriptor/YT_transcripts. Writes no record."""
    origin = options.get("-yt")
    if not origin:
        raise KaizenDenied(
            "DENIED_TRANSCRIPT_ORIGIN_REQUIRED",
            {
                "leaf": f"{leaf.family} {leaf.area} {leaf.verb}",
                "required_action": word('runtime.scope.transcript.origin', flag_yt=flag('-yt')),
            },
            exit_code=2,
        )
    from pathlib import Path

    from kaizen_components.transcriptor.yt_transcript_paths import TranscriptError
    from kaizen_components.transcriptor.yt_transcript import fetch_video_transcripts
    from kaizen_components.paths import DATA_ROOT

    try:
        fetched = fetch_video_transcripts(str(origin))
    except TranscriptError as error:
        raise attach_denial(KaizenDenied(
            "DENIED_TRANSCRIPT_UNAVAILABLE",
            {
                "origin": str(origin),
                "message": shown_error(error),
                "required_action": (
                    word('runtime.scope.transcript.unavailable')
                ),
            },
            exit_code=1,
        ), message=getattr(error, '_kaizen_message', None)) from error
    # The fetcher answers absolute paths for its own command. The verb shows each relative to the project data root,
    # which holds the library, and the intake parser reads a transcript path in that form.
    def data_relative(value: str) -> str:
        return Path(value).resolve().relative_to(DATA_ROOT.resolve()).as_posix()

    return {
        "status": "OK",
        "video_id": fetched["video_id"],
        "video_url": fetched["video_url"],
        "title": fetched["title"],
        "channel": fetched["channel"],
        "transcript_root": data_relative(fetched["transcript_root"]),
        "directory": data_relative(fetched["directory"]),
        "artifacts": [{**artifact, "path": data_relative(artifact["path"])} for artifact in fetched["artifacts"]],
    }


def _source(leaf, verb: str, options: dict) -> dict[str, Any]:
    if verb == "transcript":
        return _source_transcript(leaf, options)
    from kaizen_components.scope.source_records import source_add
    from kaizen_components.source_records import source_inspect
    from kaizen_components.source_records import source_query

    if verb == "assess":
        payload = _payload(options)
        from kaizen_components.planning_support import reject_unknown

        reject_unknown(payload, (
            "source_id", "authority_tier", "url_or_repository", "version_or_commit",
            "retrieved_at", "content_hash", "license", "supersedes", "summary", "body",
        ))
        namespace = argparse.Namespace(
            source_id=payload.get("source_id"),
            authority_tier=payload.get("authority_tier"),
            url_or_repository=payload.get("url_or_repository"),
            version_or_commit=payload.get("version_or_commit"),
            retrieved_at=payload.get("retrieved_at"),
            content_hash=payload.get("content_hash"),
            license=payload.get("license"),
            supersedes=payload.get("supersedes"),
            summary=payload.get("summary"),
            body=payload.get("body"),
            body_file=None,
        )
        return source_add(namespace)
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
    "annotation": _annotation,
    "goal": _goal,
    "plan": _plan,
    "research": _research,
    "program": _program,
    "task": _task,
    "question": _question,
    "answer": _answer,
    "source": _source,
}


def execute(leaf, options: dict) -> dict[str, Any]:
    if (leaf.family, leaf.area) in UNDER_DEVELOPMENT_NOUNS:
        raise KaizenDenied(
            "DENIED_UNDER_DEVELOPMENT",
            {"leaf": f"{leaf.family} {leaf.area} {leaf.verb}",
             "required_action": word('runtime.scope.area.unavailable')},
            exit_code=2,
        )
    from kaizen_components.savmi.request import prepare_options

    options = prepare_options(leaf, options)
    handler = AREA_HANDLERS[leaf.area]
    return handler(leaf, leaf.verb, options)

