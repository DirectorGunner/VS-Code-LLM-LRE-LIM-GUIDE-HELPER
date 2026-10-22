"""The shared six-verb public rule and definition command shape."""

from kaizen_components.savmi.surface import Command

CONTEXT = ("--repository", "--scope")


def rule_commands(noun="rules"):
    return {
        "identifier": "identifier.authored_item",
        "search": Command(CONTEXT + ("--query", "--id", "--document_id", "--file", "--category", "--state",
                                    "--case_sensitive", "--similar_to", "--limit")),
        "return": Command(CONTEXT + ("--id", "--document_id", "--state")),
        "hash": Command(CONTEXT + ("--state", "--input_json", "--apply"), effect="effect.rules.hash", example="example.bare"),
        "create": Command(CONTEXT + ("--input_json", "--apply"), effect="effect.rules.create"),
        "edit": Command(CONTEXT + ("--input_json", "--apply"), effect="effect.rules.edit"),
        "sync": Command(CONTEXT + ("--input_json", "--apply"), effect="effect.rules.sync"),
    }
