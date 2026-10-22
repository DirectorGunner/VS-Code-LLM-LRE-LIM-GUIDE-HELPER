"""Verify family: nouns, verbs, admitted arguments, and leaf metadata."""

from kaizen_components.savmi.surface import Command


VERIFY = {
    "research": {
        "identifier": "identifier.default",
        "record": Command(("--input_json",), effect="effect.evidence.receipt"),
    },
    "delegation": {
        "identifier": "identifier.delegation_result",
        "check": Command(("--id", "--input_json"), effect="effect.none", example="example.return"),
        "record": Command(("--input_json",), effect="effect.evidence.receipt"),
    },
    "annotation": {
        "identifier": "identifier.annotation",
        "search": Command(("--query", "--limit")),
        "return": Command(("--id",)),
        "add": Command(("--input_json",)),
        "revise": Command(("--input_json", "--id")),
    },
    "test": {
        "identifier": "identifier.test_identity",
        "search": Command(("--query", "--limit")),
        "return": Command(("--id",)),
        # --limit caps runner output retained in the answer.
        "run": Command(("--input_json", "--limit")),
    },
    # One verb per check: a verb is discoverable in help and declares only its own fields,
    # which a check named inside a payload field is neither. The enforced redaction gate is a
    # separate thing and no verb here reaches it.
    "audit": {
        "identifier": "identifier.audit_run",
        "search": Command(("--query", "--limit")),
        "return": Command(("--id",)),
        # Every audit check returns a list; --report writes it to a file whatever its length.
        # Only lint's --tokens needs the fixed tokenizer, which a checkout need not carry,
        # so the other bounds remain reachable without it.
        "lint": Command(("--input_json", "--tokens", "--report"), effect="effect.audit.lint"),
        "contract_lint": Command(("--input_json", "--report"), effect="effect.audit.contract_lint"),
        "pii_scan": Command(("--input_json", "--report"), effect="effect.audit.pii_scan"),
    },
    # Verification owns no source row to search or return; `check` tests the submitted candidate.
    "source": {
        "identifier": "identifier.source",
        "check": Command(("--input_json",)),
        "record": Command(("--input_json",), effect="effect.evidence.receipt"),
    },
    # A project consumes a skill through its folder link; `check` is its only read
    # until the skill rework, so this noun declares neither `search` nor `return`.
    "skill": {
        "identifier": "identifier.skill",
        "check": Command(()),
    },
    # Verification owns no database row to search or return; `check` performs the requested check.
    "database": {
        "identifier": "identifier.default",
        "check": Command(("--input_json",)),
    },
    # The configuration counterpart: whether the newest recorded generation still matches the
    # file, and the per-key state of what was recorded against what is declared.
    # Verification owns no configuration row to search or return; `check` answers the read.
    "configuration": {
        "identifier": "identifier.default",
        "check": Command(()),
    },
    "learned": {
        "identifier": "identifier.learned",
        "search": Command(("--query", "--status", "--limit")),
        "return": Command(("--id",)),
        "create": Command(("--input_json",)),
        # `trace` walks a lesson's source chain. `return` resolves one record, so a traversal
        # that returns an ordered chain is a verb rather than a depth flag on that read.
        "trace": Command(("--id",), effect="effect.none"),
    },
}
