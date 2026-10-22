# kaizen-language-pack {"kind":"language_pack","language":"english","schema_version":1,"role":"messages"}
"""English verb purposes for kaizen_components/scope: what each verb does and when to use it."""

PACK: dict[str, str] = {
    'help.leaf.scope.annotation.add.purpose': (
        'Records an annotation: one observation, made while scoping, about a record such as a goal, plan, task or question, or about a code file or line range, that lies outside the plan being written, kept '
        'for later review. Use when something worth remembering turns up in passing and writing it into the current plan would widen its scope.'
    ),
    'help.leaf.scope.annotation.return.purpose': 'Returns one annotation by id with its target, note, owning layer and code lines. Use when a search row, a report or another record names an annotation and its full note is needed.',
    'help.leaf.scope.annotation.revise.purpose': (
        'Records a corrected note that replaces an earlier annotation on the same record or file, which stays archived. Use when a recorded scoping observation turns out wrong or incomplete; an observation '
        'about a different record or file is a new annotation.'
    ),
    'help.leaf.scope.annotation.search.purpose': (
        'Finds annotations by text, or returns the notes nearest a goal, plan or task id up the work hierarchy, or nearest a code position given as path or path:line. Use before scoping work on a record or a '
        'file, to see what was noticed there earlier.'
    ),
    'help.leaf.scope.answer.create.purpose': (
        'Saves the answer to one scope question, pinning the current revision of the goal, program, plan or research record it was asked of, with optional attribution to owner, model or joint, the session '
        'turn, and an evidence citation. Use when the user or the model answers a question raised during specification.'
    ),
    'help.leaf.scope.answer.return.purpose': (
        "Returns one answer by its question's id with its text, attribution, pinned record revision and evidence. Use when a decision recorded during specification must be read exactly, such as before "
        'building on it.'
    ),
    'help.leaf.scope.answer.revise.purpose': 'Replaces the recorded answer to one scope question, optionally guarded by the record revision and question content hash read. Use when the user changes a decision or an answer was recorded wrong.',
    'help.leaf.scope.answer.search.purpose': (
        'Lists the answered questions of one goal, program, plan or research record, or finds answers by text. Use when reviewing the decisions already recorded for a record before scoping or delegating its '
        'work.'
    ),
    'help.leaf.scope.answer.unanswered.purpose': (
        'Lists every open question across all goals, programs, plans and research records, newest asked first, a page at a time in a terminal, or saves the newest or oldest of them as a Markdown report under '
        'generation/reports. Use when looking for decisions still owed before work can proceed.'
    ),
    'help.leaf.scope.goal.create.purpose': (
        'Creates a goal: a durable statement of user intent, with optional scope, assumptions and acceptance criteria, listing the plans, programs and research records its work consists of. Use when the user '
        'states an outcome that spans one or more plans and should outlive any session.'
    ),
    'help.leaf.scope.goal.return.purpose': "Returns one goal by id with its statement, scope, assumptions, acceptance criteria, listed work and current revision id. Use when the goal's exact intent or its revision id is needed.",
    'help.leaf.scope.goal.revise.purpose': (
        "Revises a goal's text, scope, assumptions, acceptance criteria or listed work, guarded by its current revision id. Use when the user's intent changes or new plans, programs or research records join "
        'the goal.'
    ),
    'help.leaf.scope.goal.search.purpose': 'Finds goals by text, or lists every goal in order. Use when locating an existing goal before creating one or linking work to it.',
    'help.leaf.scope.plan.create.purpose': (
        'Creates a plan in two calls: --initialize allocates its work folder, then the PLAN_INITIALIZE.json and TASKLIST.json written there create the plan with its ordered tasks and the published rules and '
        'definitions it follows. Use when work agreed with the user is ready to become an executable task list.'
    ),
    'help.leaf.scope.plan.rehash.purpose': (
        "Restamps a plan's stored revision digests from its stored content, and those of every program pinning a restamped revision; approvals anchored at a restamped digest go stale. Use when a plan's "
        'content_hash_verified reads false while its content is right.'
    ),
    'help.leaf.scope.plan.return.purpose': (
        "Returns one plan by id with its body, tasks in order, current revision id and doctrine ids, shown as display ids or, with --permids, as permanent ids. Use when reading a plan's specification or its "
        'revision id before revising it or its tasks.'
    ),
    'help.leaf.scope.plan.revise.purpose': (
        "Revises a plan from a PLAN_REVISION file, or its whole task list from a TASKLIST_REVISION file, in its work folder, or replaces its doctrine ids with --doctrine_ids. Use when the plan's text, group, "
        'bindings, design specification, rules followed or task list must change.'
    ),
    'help.leaf.scope.plan.search.purpose': 'Finds plans by text, or lists every plan in order. Use when locating an existing plan before creating one or adding work to it.',
    'help.leaf.scope.plan.task_reorder.purpose': 'Moves ready tasks of a plan or research record after a named task or first, each task keeping its number. Use when tasks must run in a different order than they were created in.',
    'help.leaf.scope.program.create.purpose': (
        "Creates a program: the ordered execution manifest of a plan group's plan and research records, each pinned at an exact revision. Use when several plans or research records must run in a set order as "
        'one body of work.'
    ),
    'help.leaf.scope.program.rehash.purpose': (
        "Restamps a program's stored revision digests and member manifest digests from its stored content; approvals anchored at a restamped digest go stale. Use when a program's content_hash_verified reads "
        'false while its content is right.'
    ),
    'help.leaf.scope.program.reorder.purpose': "Sets a new run order for every member of a program, given each member plan id once, each keeping its pinned revision. Use when the program's plans must run in a different order.",
    'help.leaf.scope.program.return.purpose': "Returns one program by id with its text, members in run order with their pinned revisions, and current revision id. Use when reading the program's manifest or its revision id before revising it.",
    'help.leaf.scope.program.revise.purpose': "Revises a program's text or its member manifest, guarded by its current revision id. Use when the program's description changes or a member must be pinned to a newer plan revision.",
    'help.leaf.scope.program.search.purpose': 'Finds programs by text, or lists every program in order. Use when locating an existing program before creating one.',
    'help.leaf.scope.question.ask.purpose': (
        "Records a scope question asked of a goal, program, plan or research record, pinning that record's current revision. Use when specification work needs a decision from the user, so the question and "
        'later its answer stay attached to the record.'
    ),
    'help.leaf.scope.question.return.purpose': 'Returns one scope question by id with its text, state, content hash and the record revision it is pinned to. Use when answering, revising or superseding a question needs its exact current form.',
    'help.leaf.scope.question.revise.purpose': "Rewords a scope question, or supersedes it with a reason, guarded by the record revision and the question's content hash. Use when a question was asked badly or no longer applies.",
    'help.leaf.scope.question.search.purpose': 'Lists the questions asked of one goal, program, plan or research record, or finds questions by text or state. Use when reviewing what is still open on a record before scoping further.',
    'help.leaf.scope.research.create.purpose': (
        'Creates a research record in two calls: --initialize allocates its work folder, then the PLAN_INITIALIZE.json and TASKLIST.json written there create it with its ordered tasks, such as questions, '
        'source acquisition and assessment, and intake, and the published rules and definitions it follows. Use when part of a specification must be established before planning the work.'
    ),
    'help.leaf.scope.research.rehash.purpose': (
        "Restamps a research record's stored revision digests from its stored content, and those of every program pinning a restamped revision; approvals anchored at a restamped digest go stale. Use when its "
        'content_hash_verified reads false while its content is right.'
    ),
    'help.leaf.scope.research.return.purpose': (
        'Returns one research record by id with its body, tasks in order, current revision id and doctrine ids, shown as display ids or, with --permids, as permanent ids. Use when reading what the research '
        'establishes or its revision id before revising it.'
    ),
    'help.leaf.scope.research.revise.purpose': (
        'Revises a research record from a PLAN_REVISION file, or its whole task list from a TASKLIST_REVISION file, in its work folder, or replaces its doctrine ids with --doctrine_ids. Use when the '
        "research's text, group, bindings, design specification, rules followed or task list must change."
    ),
    'help.leaf.scope.research.search.purpose': 'Finds research records by text, or lists every one in order. Use when locating existing research before creating more.',
    'help.leaf.scope.skill.return.purpose': "Returns one skill selection bound into a plan's specification. Under development: every invocation answers DENIED_UNDER_DEVELOPMENT.",
    'help.leaf.scope.skill.search.purpose': "Finds skill selections bound into plans' specifications. Under development: every invocation answers DENIED_UNDER_DEVELOPMENT.",
    'help.leaf.scope.source.assess.purpose': (
        'Records an assessment of a source: where it lives, the version or commit assessed, its license, retrieval time and content hash, and why it is authoritative for the work, optionally superseding an '
        'earlier assessment. Use when research relies on an external source and its authority must be recorded.'
    ),
    'help.leaf.scope.source.return.purpose': 'Returns one source assessment by id with its location, version, license, hash and notes. Use when the work cites a source and its recorded assessment is needed.',
    'help.leaf.scope.source.search.purpose': 'Finds source assessments by text, or lists every one in order. Use before assessing a source, to see whether it or an earlier version is already recorded.',
    'help.leaf.scope.source.transcript.purpose': (
        "Pulls a YouTube video's English caption tracks into generation/transcriptor/YT_transcripts/<channel>/<title>_<video-id>/; `manage intake stage` then preserves their units. Use when research needs a "
        "video's spoken content as a source."
    ),
    'help.leaf.scope.task.create.purpose': (
        'Adds one task to the end of a plan or research record from a TASK_CREATE file in its work folder: title, summary, action, target, and destination for a move. Use when a plan needs work it does not '
        'yet list, before that work is done.'
    ),
    'help.leaf.scope.task.delete.purpose': (
        "Removes a task that is neither completed nor abandoned from its plan, guarded by the plan's current revision id. Use when a ready task was created in error; a task whose work is no longer needed is "
        'abandoned with `adapt task abandon` instead.'
    ),
    'help.leaf.scope.task.rehash.purpose': "Restamps a task's stored revision digests from its stored content; no plan or program changes. Use when a task's content_hash_verified reads false while its content is right.",
    'help.leaf.scope.task.return.purpose': 'Returns one task by id with its action, target, body, state and current revision id. Use when revising a task or checking what it records.',
    'help.leaf.scope.task.revise.purpose': (
        "Writes a task's next revision from a TASK_REVISION file in its plan's work folder and returns the task to ready, whatever its state; the plan then follows its tasks. Use when a task's text, action, "
        'target or destination must change, or completed work must be redone. With --batch it revises many tasks from one '
        "TASK_REVISION_<yyyyMMddHHmmss>.jsonl file directly in the work folder of the plan that holds every line's task, one "
        'request per line with its task_id, used once like a single request file.'
    ),
    'help.leaf.scope.task.search.purpose': 'Finds tasks by text, or lists the tasks of one plan or research record with --plan. Use when locating a task before revising, deleting or reordering it.',
}
