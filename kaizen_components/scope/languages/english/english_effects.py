# kaizen-language-pack {"kind":"language_pack","language":"english","schema_version":1,"role":"messages"}
"""English effect sentences of the scope family that override the default store effect."""

from __future__ import annotations

# Effect overrides.
PACK: dict[str, str] = {
    "effect.answer.unanswered": "read open questions and optionally save the requested Markdown report",
    "effect.source.transcript": "fetch the video's English caption tracks beneath generation/transcriptor/YT_transcripts; no record is written",
    "effect.plan.task_reorder": "move the named ready tasks as one block, in the order given, after the named task or first; every other task keeps its order, every task keeps its number and its task revision, and no plan revision is written; a move that changes no place changes nothing",
    "effect.program.reorder": "write a program revision whose members run in the order given, each keeping its pinned plan revision and taking its list position as execution_order; an order equal to the current one writes no revision",
    "effect.task.create": "add the task after the last task of its plan, with no plan revision",
    "effect.task.delete": "remove the task with its revisions and renumber the tasks after it, each keeping its task revision, with no plan revision. Delete is for a task that is neither completed nor abandoned and that no blocker, blocker evaluation or session attachment names; `adapt task abandon` closes one with work",
    "effect.program.rehash": "restamp the program's stored revision digests and member manifest digests where they differ from their recomputation, and its head's digest; no revision, state or question changes, and a question anchored at a restamped digest is listed as stale",
    "effect.plan.rehash": "restamp the plan's stored revision digests where they differ from their recomputation, and its head's digest, then those of every program pinning a restamped revision; no revision, state or question changes, and a question anchored at a restamped digest is listed as stale",
    "effect.research.rehash": "restamp the research record's stored revision digests where they differ from their recomputation, and its head's digest, then those of every program pinning a restamped revision; no revision, state or question changes, and a question anchored at a restamped digest is listed as stale",
    "effect.task.rehash": "restamp the task's stored revision digests where they differ from their recomputation, and its head's digest; no plan, program, revision or state changes",
}
