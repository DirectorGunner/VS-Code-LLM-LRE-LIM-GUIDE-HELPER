# kaizen-language-pack {"kind":"language_pack","language":"english","schema_version":1,"role":"messages"}
"""English words of the improve family's areas: the surface form, purpose and short description of each area."""

from __future__ import annotations

# Families, areas, verbs, and the purposes shown above their listings.
PACK: dict[str, str] = {
    "area.anti_pattern": "anti_pattern",
    "area.irl": "irl",
    "area.lab": "lab",
    "area.retrospective": "retrospective",
    "area.improve.annotation.short": "record an observation outside the current review work for later review",
    "area.improve.anti_pattern.short": "record patterns that harm maintainability; under development",
    "area.improve.irl.short": "study in real life impact; under development",
    "area.improve.lab.short": "run improvement-lab experiments",
    "area.improve.retrospective.short": "write the speculative process record",
    "area.improve.annotation.purpose": "An observation made while reviewing that is outside the current work: noticed in passing, not part of the retrospective in hand, and recorded for later review.",
    "area.improve.irl.purpose": "In Real Life impact study is work in progress, mandated by some governments for AI work. Until the feature is designed, every invocation answers DENIED_UNDER_DEVELOPMENT.",
    "area.improve.anti_pattern.purpose": "Records of a pattern that harms maintainability. This area is being developed. Until the feature is designed, every invocation answers DENIED_UNDER_DEVELOPMENT.",
    "area.improve.lab.purpose": "Improvement-lab experiments: propose, run inside a declared write surface, record.",
    "area.improve.retrospective.purpose": "The speculative process record: `create` opens one on the record it is about and `revise` appends the next version, leaving one current row. A retrospective is written to figure something out rather than to report, and it may hold none, one, or many hypotheses and proposed changes. Reporting what was done and observed belongs to `manage report`, and it opens nothing by itself: the goal the owner creates in Scope is what cites it.",
    'area.blocker_eval': 'blocker_eval',
    'area.improve.blocker_eval.purpose': 'Investigate a codebase blocker with immutable observations, evidence, '
                                      'findings and limitations. Search requires a blocker ID. Recording '
                                      'findings never resolves the blocker.',
    'area.improve.blocker_eval.short': 'Investigate a codebase blocker with immutable observations, evidence, '
                                    'findings and limitations. Search requires a blocker ID. Recording '
                                    'findings never resolves the blocker.',
    'area.improve.lab_case.purpose': 'Cases owned by the improvement lab. Create a case, inspect it, or search '
                                  'its rubric; proposal judging remains on improve lab run.',
    'area.improve.lab_case.short': 'Cases owned by the improvement lab. Create a case, inspect it, or search its '
                                'rubric; proposal judging remains on improve lab run.',
    'area.lab_case': 'lab_case',
}
