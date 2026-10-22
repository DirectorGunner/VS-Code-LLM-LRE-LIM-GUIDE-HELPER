"""Improve family: nouns, verbs, admitted arguments, and leaf metadata."""

from kaizen_components.savmi.surface import Command


IMPROVE = {
    "blocker_eval": {
        "identifier": "identifier.blocker_eval",
        "create": Command(("--input_json",)),
        "search": Command(("--id", "--limit"), identifier="identifier.blocker"),
        "return": Command(("--id",)),
    },
    "lab_case": {
        "identifier": "identifier.lab_case",
        "create": Command(("--input_json",)),
        "search": Command(("--query", "--status", "--limit")),
        "return": Command(("--id",)),
    },
    # Speculative by design: the process record in which hypotheses and potential proposed
    # changes are found and developed to figure something out. It may hold none, one, or
    # many of either, and nothing more is required of it. It opens nothing by itself, so
    # the goal the owner creates in Scope is what cites it.
    "retrospective": {
        "identifier": "identifier.retrospective",
        "search": Command(("--query", "--limit")),
        "return": Command(("--id",)),
        # The new record has no existing identifier; the payload is the whole create request.
        "create": Command(("--input_json",)),
        "revise": Command(("--input_json", "--id")),
        "purge": Command(("--input_json",)),
    },
    "annotation": {
        "identifier": "identifier.annotation",
        "search": Command(("--query", "--limit")),
        "return": Command(("--id",)),
        "add": Command(("--input_json",)),
        "revise": Command(("--input_json", "--id")),
    },
    "lab": {
        "identifier": "identifier.proposal",
        "search": Command(("--query", "--status", "--limit")),
        "return": Command(("--id",)),
        "propose": Command(("--input_json",)),
        "run": Command(("--input_json", "--limit")),
        "record": Command(("--input_json",)),
    },
    "anti_pattern": {
        "identifier": "identifier.default",
        "search": Command(()),
        "return": Command(()),
        "create": Command(()),
        "revise": Command(()),
        "retire": Command(()),
    },
    # In Real Life impact study, under development: the area help states the purpose and
    # every invocation answers the under-development denial.
    "irl": {
        "identifier": "identifier.default",
        "search": Command(()),
        "return": Command(()),
    },
}
