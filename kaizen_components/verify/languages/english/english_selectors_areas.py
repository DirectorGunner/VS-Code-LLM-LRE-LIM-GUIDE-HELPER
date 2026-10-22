# kaizen-language-pack {"kind":"language_pack","language":"english","schema_version":1,"role":"messages"}
"""English words of the verify family's areas: the surface form, purpose and short description of each area."""

from __future__ import annotations

# Families, areas, verbs, and the purposes shown above their listings.
PACK: dict[str, str] = {
    "area.audit": "audit",
    "area.learned": "learned",
    "area.test": "test",
    "area.verify.annotation.short": "record an observation outside the current verification work for later review",
    "area.verify.audit.short": "check code bounds, prose, and PII",
    "area.verify.configuration.short": "check the recorded configuration against configuration.toml",
    "area.verify.database.short": "check control-database integrity",
    "area.verify.delegation.short": "check a result against its assignment and review evidence",
    "area.verify.learned.short": "record LEARNED lessons and trace their chains",
    "area.verify.skill.short": "check skills against the registered store",
    "area.verify.source.short": "check a staged source candidate",
    "area.verify.test.short": "run a registered test target",
    "area.verify.annotation.purpose": "An observation made while verifying that is outside the current work: noticed in passing, not part of the claim being checked, and recorded for later review.",
    "area.verify.audit.purpose": "`lint` checks code files against the declared bounds, `contract_lint` checks prose for filler, hedging, and repetition, and `pii_scan` scans text for secrets and personal data and records the scan. Each answers with its findings and counts by severity. Past `cli.audit_report_finding_threshold` findings, or on `--report`, the answer goes to a report file under work/ and the counts and path come back. `return` reads a recorded `lint` run by run id.",
    "area.verify.configuration.purpose": "Check the newest recorded configuration generation against `configuration.toml`, key by key. Writes nothing.",
    "area.verify.database.purpose": "Check control-database schema status and optionally scan integrity.",
    "area.verify.delegation.purpose": "Check whether a delegation result has intact sources, matching evidence, completed checks, and recorded parent review. The verdict is advisory; task completion remains separate.",
    "area.verify.learned.purpose": "LEARNED records: created from a LEARNING whose root cause sufficient research established, carrying that root cause, the explanation the evidence rules out, and the files that tell the two apart, each read and hashed at promotion. A LEARNED is written for the owner's review and becomes a GOTCHA only on their word. `trace` walks a lesson's recorded chain.",
    "area.verify.skill.purpose": "Skill checks against the registered store. `check` reports snapshot freshness and each skill's serving state.",
    "area.verify.source.purpose": "Check a staged source candidate. A candidate whose source hash has drifted is refused. This area is being developed. Until the feature is designed, every invocation answers DENIED_UNDER_DEVELOPMENT.",
    "area.verify.test.purpose": "Run a registered test target. A test module is fast or verbose by the seconds "
                                "its last recorded run took, `last_seconds`, against "
                                "`tests.verbose_threshold_seconds` in configuration.toml, and a module with no "
                                "recorded run is fast. A lane target runs the lane's fast modules, the target "
                                "`verbose` runs every verbose module of both lanes, and a module named directly "
                                "runs whatever its class. Every run records each module's seconds, so a module "
                                "that runs faster after a refactor is fast again on its next run.",
    'area.verify.research.purpose': 'Record evidence owned by an exact research-plan revision. Non-research '
                                 'revisions are refused; retrieve receipts through manage evidence.',
    'area.verify.research.short': 'Record evidence owned by an exact research-plan revision. Non-research '
                               'revisions are refused; retrieve receipts through manage evidence.',
}
