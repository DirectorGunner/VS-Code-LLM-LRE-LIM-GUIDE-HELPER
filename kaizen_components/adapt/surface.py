"""Adapt family: nouns, verbs, admitted arguments, and leaf metadata."""

from kaizen_components.savmi.surface import Command


ADAPT = {
    # The current state of the ADAPT cycle around one record: `report` walks the hierarchy
    # from the id given, derives position from record states, and stores nothing. `search`
    # lists the records the report accepts, for a caller that no longer holds the id.
    "situation": {
        "identifier": "identifier.situation",
        "search": Command(("--query", "--status", "--limit")),
        # A computed read over one record's subtree: the identifier is the whole input.
        "report": Command(("--id",), effect="effect.none"),
    },
    "goal": {
        "identifier": "identifier.goal",
        "search": Command(("--query", "--limit")),
        "return": Command(("--id",)),
        "implement": Command(("--input_json", "--id")),
        "complete": Command(("--input_json", "--id")),
        "abandon": Command(("--input_json", "--id")),
    },
    "program": {
        "identifier": "identifier.program",
        "search": Command(("--query", "--status", "--limit")),
        "return": Command(("--id",)),
        "resume": Command(("--id",), effect="effect.none", identifier="identifier.resume.program"),
        # checkpoint and discover record a program's resume position; without them that
        # recording has no surface.
        "checkpoint": Command(("--input_json", "--id")),
        "discover": Command(("--input_json",)),
        "complete": Command(("--input_json", "--id", "--set")),
        "abandon": Command(("--input_json", "--id", "--set"), effect="effect.program.abandon"),
    },
    "plan": {
        "identifier": "identifier.plan",
        "search": Command(("--query", "--status", "--limit")),
        "return": Command(("--id", "--permids")),
        "resume": Command(("--id",), effect="effect.none", identifier="identifier.resume.plan"),
        "complete": Command(("--input_json", "--id", "--set")),
        "abandon": Command(("--input_json", "--id", "--set"), effect="effect.plan.abandon"),
    },
    "research": {
        "identifier": "identifier.research",
        "search": Command(("--query", "--status", "--limit")),
        "return": Command(("--id", "--permids")),
        "resume": Command(("--id",), effect="effect.none", identifier="identifier.resume.research"),
        "complete": Command(("--input_json", "--id", "--set")),
        "abandon": Command(("--input_json", "--id", "--set"), effect="effect.research.abandon"),
    },
    "task": {
        "identifier": "identifier.task",
        "search": Command(("--query", "--plan", "--status", "--limit")),
        "return": Command(("--id",)),
        # --batch takes many requests in one call, one per line of a file.
        "complete": Command(("--input_json", "--id", "--set", "--batch")),
        "abandon": Command(("--input_json", "--id", "--set", "--batch")),
    },
    "delegation": {
        "identifier": "identifier.packet",
        "search": Command(("--query", "--status", "--id", "--limit"), identifier="identifier.delegation_target"),
        "return": Command(("--id",)),
        "prepare": Command(("--input_json", "--id"), identifier="identifier.delegation_target"),
        "accept": Command(("--input_json", "--id"), identifier="identifier.delegation_request"),
    },
    "blocker": {
        "identifier": "identifier.blocker",
        "search": Command(("--query", "--status", "--limit")),
        "return": Command(("--id",)),
        "create": Command(("--input_json", "--set")),
        "resolve": Command(("--input_json", "--id", "--set")),
        "reopen": Command(("--input_json", "--id", "--set")),
        "supersede": Command(("--input_json", "--id", "--set")),
    },
    # The last rung of the lesson pipeline, read where the work happens. Every GOTCHA write
    # is a `manage gotcha` verb.
    "gotcha": {
        "identifier": "identifier.gotcha",
        "search": Command(("--query", "--status", "--limit")),
        "return": Command(("--id",)),
    },
    # The first rung of the lesson pipeline: `create` records an observed problem with its
    # write-once evidence, and `revise` changes the text, category, priority, and status.
    "learning": {
        "identifier": "identifier.learning",
        "search": Command(("--query", "--status", "--limit")),
        "return": Command(("--id",)),
        "create": Command(("--input_json",)),
        "revise": Command(("--input_json", "--id")),
    },
    "source": {
        "identifier": "identifier.source",
        "search": Command(("--query", "--limit")),
        "return": Command(("--id",)),
        "conform": Command(("--input_json",)),
        "submit": Command(("--input_json",)),
    },
    "annotation": {
        "identifier": "identifier.annotation",
        # --id selects work-axis proximity from a task/plan/goal position;
        # --match selects code-axis locality from a path[:line] position.
        "search": Command(("--query", "--limit", "--id", "--match")),
        "return": Command(("--id",)),
        "add": Command(("--input_json",)),
        "revise": Command(("--input_json", "--id")),
    },
}
