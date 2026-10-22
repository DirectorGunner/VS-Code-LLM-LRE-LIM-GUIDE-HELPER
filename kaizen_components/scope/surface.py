"""Scope family: nouns, verbs, admitted arguments, and leaf metadata."""

from kaizen_components.savmi.surface import Command


# Effects with a payload use strict JSON; expected-revision fields stay in that payload for
# service validation. Record-targeting effects add --id. Reads declare only filters
# their stores support.
SCOPE = {
    "annotation": {
        "identifier": "identifier.annotation",
        # --id selects work-axis proximity from a task/plan/goal position;
        # --match selects code-axis locality from a path[:line] position.
        "search": Command(("--query", "--limit", "--id", "--match")),
        "return": Command(("--id",)),
        "add": Command(("--input_json",)),
        "revise": Command(("--input_json", "--id")),
    },
    "goal": {
        "identifier": "identifier.goal",
        "search": Command(("--query", "--limit")),
        "return": Command(("--id",)),
        "create": Command(("--input_json",)),
        "revise": Command(("--input_json", "--id")),
    },
    "plan": {
        "identifier": "identifier.plan",
        # `create` authors a plan; a research record is authored by `scope research create` and a
        # program by `scope program create`.
        "search": Command(("--query", "--status", "--limit")),
        "return": Command(("--id", "--permids")),
        "create": Command(("--input_json", "--permids", "--initialize")),
        "revise": Command(("--input_json", "--id", "--doctrine_ids", "--permids")),
        "task_reorder": Command(("--input_json", "--id"), effect="effect.plan.task_reorder"),
        # The draft verbs work on DRAFT.jsonl in the work folder --id names: an allocation for a new plan, or a plan for
        # insertion. They write that file and no record, except draft_promote, which creates the plan or its new tasks.
        "draft_add": Command(("--id", "--set", "--input_json"), effect="effect.plan.draft_add",
                             identifier="identifier.draft"),
        "draft_insert": Command(("--id", "--set", "--input_json"), effect="effect.plan.draft_insert",
                                identifier="identifier.draft"),
        "draft_revise": Command(("--id", "--set", "--input_json"), effect="effect.plan.draft_revise",
                                identifier="identifier.draft"),
        "draft_remove": Command(("--id", "--set", "--input_json"), effect="effect.plan.draft_remove",
                                identifier="identifier.draft"),
        "draft_move": Command(("--id", "--set", "--input_json"), effect="effect.plan.draft_move",
                              identifier="identifier.draft"),
        "draft_check": Command(("--id",), effect="effect.none", identifier="identifier.draft"),
        "draft_show": Command(("--id",), effect="effect.plan.draft_show", identifier="identifier.draft"),
        "draft_fix": Command(("--id",), effect="effect.plan.draft_fix", identifier="identifier.draft"),
        "draft_promote": Command(("--id", "--set", "--input_json"), effect="effect.plan.draft_promote",
                                 identifier="identifier.draft"),
        "rehash": Command(("--id",), effect="effect.plan.rehash"),
    },
    # Research is the plan type that defines part of a specification; the area shares the plan
    # store and admits only records of its own type.
    "research": {
        "identifier": "identifier.research",
        "search": Command(("--query", "--status", "--limit")),
        "return": Command(("--id", "--permids")),
        "create": Command(("--input_json", "--permids", "--initialize")),
        "revise": Command(("--input_json", "--id", "--doctrine_ids", "--permids")),
        "rehash": Command(("--id",), effect="effect.research.rehash"),
    },
    "task": {
        "identifier": "identifier.task",
        "search": Command(("--query", "--plan", "--limit")),
        "return": Command(("--id",)),
        "create": Command(("--input_json",), effect="effect.task.create"),
        "revise": Command(("--input_json", "--id", "--batch")),
        "delete": Command(("--input_json", "--id"), effect="effect.task.delete"),
        "rehash": Command(("--id",), effect="effect.task.rehash"),
    },
    # SCOPE specifies a program: its text and the member manifest of each revision. A plan group
    # admits a program on its own when its second plan or research record is created; this is
    # the authoring surface for the rest.
    "program": {
        "identifier": "identifier.program",
        "search": Command(("--query", "--status", "--limit")),
        "return": Command(("--id",)),
        "create": Command(("--input_json",)),
        "revise": Command(("--input_json", "--id")),
        "reorder": Command(("--input_json", "--id"), effect="effect.program.reorder"),
        "rehash": Command(("--id",), effect="effect.program.rehash"),
    },
    "question": {
        "identifier": "identifier.question",
        # Search is bounded by one goal, program, plan, or research record; its example
        # shows that record's identifier rather than a query.
        "search": Command(
            ("--query", "--status", "--id", "--limit"),
            example="example.return",
            identifier="identifier.record",
        ),
        "return": Command(("--id",)),
        "ask": Command(("--input_json",)),
        "revise": Command(("--input_json", "--id")),
    },
    # An answer lives on its question's row: writes and return use the question id;
    # search is bounded by the record the questions were asked of.
    "answer": {
        "identifier": "identifier.answer",
        "unanswered": Command(("--outputfile",),
                              effect="effect.answer.unanswered", example="example.answer.unanswered"),
        # Search returns answered questions under one record, so its example shows that identifier.
        "search": Command(("--id", "--limit"), identifier="identifier.record"),
        "return": Command(("--id",)),
        "create": Command(("--input_json", "--id")),
        "revise": Command(("--input_json", "--id")),
    },
    # `transcript` acquires outside material as a source: a video's English caption tracks,
    # written beneath generation/transcriptor/YT_transcripts. Other video and audio origins arrive as further
    # origin flags on the same verb; only `-yt` is wired.
    "source": {
        "identifier": "identifier.source",
        "search": Command(("--query", "--limit")),
        "return": Command(("--id",)),
        # The origin flag is the whole request; this effect takes no payload file.
        "transcript": Command(("-yt",), effect="effect.source.transcript", example="example.transcript"),
        "assess": Command(("--input_json",)),
    },
    # The designed scope sweep exhaustively examines the eligible corpus and crystallizes
    # findings into durable plan/task bindings; that effect cannot live behind a read verb.
    # The designed scope-side read reports existing sweep bindings without re-sweeping.
    # Its arguments remain declared while the under-development gate hides them from callers.
    "skill": {
        "identifier": "identifier.skill",
        "search": Command(("--query", "--plan", "--limit")),
        "return": Command(("--id",)),
    },
}
