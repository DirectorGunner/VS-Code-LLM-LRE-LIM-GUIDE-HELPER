# kaizen-language-pack {"kind":"language_pack","language":"english","schema_version":1,"role":"messages"}
"""English words of the scope family's areas: the surface form, purpose and short description of each area."""

from __future__ import annotations

# Families, areas, verbs, and the purposes shown above their listings.
PACK: dict[str, str] = {
    "area.answer": "answer",
    "area.question": "question",
    # One line per area, shown beside its name on the family page.
    "area.scope.annotation.short": "record an observation outside the current scoping work for later review",
    "area.scope.answer.short": "develop answers to scope questions",
    "area.scope.goal.short": "Define the highest hierarchical plan type, goals. Goals are simple statements of specification intent and acceptance criteria that may cover development of all programs, plans, research, and tasks beneath it.",
    "area.scope.plan.short": "Define the baseline organization plan type, plans. Plans specify their domain of work and include an ordered list of tasks.",
    "area.scope.program.short": "Define the multiple plan orchestration record, programs. Programs specify the domain of work and hold an ordered execution manifest of the plan and research records of one plan group.",
    "area.scope.question.short": "Develop questions for the scope cycle",
    "area.scope.research.short": "Define the plan type that develops part of a specification, research. Research records contain tasks that develop and answer questions, sources and intake, and may carry limited code edits for tests and trials.",
    "area.scope.skill.short": "bind skills into a plan; under development",
    "area.scope.source.short": "scope the needed sources to acquire, assess, and bind for the specified research work.",
    "area.scope.task.short": "Define the smallest executable unit of a plan, a task.",
    "area.scope.annotation.purpose": "An observation made while scoping that is outside the current work: noticed in passing, not part of the plan being written, and recorded for later review.",
    "area.scope.answer.purpose": "Answers to scope questions: create against the question's ID, and revise. An answer pins the current revision of the goal, program, plan or research record the question was asked of, and records answered_by as owner, model, or joint, plus the session turn when known. `search` lists the answered questions of one record.",
    "area.scope.goal.purpose": "A durable, scoped statement of user intent and acceptance criteria whose record enumerates the research, plans, and programs its work consists of, independently of any session. `create` and `revise` take work_ids, the ids of those records, each of which must exist; a goal's state follows them, and nothing below a goal knows the goal.",
    "area.scope.plan.purpose": (
        "Scoped work of the plan type that owns an ordered set of tasks and can execute alone or participate in orchestration of multiple plans. `create` authors a plan; a research record is authored by `scope research create`. Its tasks run in the order "
        "they are created, each keeps the number it was created with, and `task_reorder` moves ready tasks after a named task or first, for a plan or for a research record. `create` requires doctrine_ids, the display ids of at least one published rule or definition the work follows, and `revise` replaces the list."
    ),
    "area.scope.research.purpose": (
        "Research is the plan type that defines part of a specification. A research record owns an ordered set of tasks, which include developing and answering questions, acquiring and assessing sources, and intake, and it may carry limited code edits for tests and trials. It executes alone or as a member of a program.\n\n"
        "`create` authors a research record and `revise` writes its next revision; `scope plan task_reorder` moves its ready tasks after a named task or first. Its states are those of a plan: "
        "`adapt research resume` reads its current work, the record's state follows its tasks, `complete` follows implemented, on the owner's recorded approval when the research switch is true, and `abandon` abandons the record and every ready task with one reason. "
        "`create` requires doctrine_ids, the display ids of at least one published rule or definition the work follows, and `revise` replaces the list."),
    "area.scope.program.purpose": "A record of its own whose content is the ordered execution manifest of the exact plan and research records of one plan group, kept per revision. Every member is an exact pinned plan revision, and members are an ordered array: a member's execution_order is its position in the list written, never an input, and `reorder` moves the members.",
    "area.scope.question.purpose": "Scope questions raised during specification, asked of a goal, a program, a plan or a research record: ask and revise. `ask` names the record as record_id and pins its current revision; `search` lists the questions asked of one record. Answers are their own records under the `answer` area.",
    "area.scope.skill.purpose": "Skill selection bound into the specification a plan carries. This area is being developed. Until the feature is designed, every invocation answers DENIED_UNDER_DEVELOPMENT.",
    "area.scope.source.purpose": "Acquire and assess sources. `transcript` pulls a video's English caption tracks into generation/transcriptor/YT_transcripts. `manage intake stage` preserves their structured units and asset references.",
    "area.scope.task.purpose": (
        "The smallest independently executable and verifiable unit that produces one bounded outcome for exactly one owning plan. It can contain inseparable atomic actions. A plan runs its tasks in the order they are created, and `scope plan task_reorder` "
        "changes that order. `scope task revise` revises a task from a TASK_REVISION_<yyyyMMddHHmmss>.json file in its plan's work folder, `scope task delete` removes a task that is neither completed nor abandoned from its plan, and `adapt task abandon` "
        "closes one with a reason."
    ),
}
