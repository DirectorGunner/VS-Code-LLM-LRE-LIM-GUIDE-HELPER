# kaizen-language-pack {"kind":"language_pack","language":"english","schema_version":1,"role":"messages"}
"""English verb purposes for kaizen_components/adapt: what each verb does and when to use it."""

PACK: dict[str, str] = {
    'help.leaf.adapt.annotation.add.purpose': (
        'Records an annotation: one observation, made during execution, about a record such as a goal, plan, task or blocker, or about a code file or line range, that lies outside the work in hand, kept for '
        "later review. Use when something worth remembering turns up in passing and acting on it now would leave the current task's scope."
    ),
    'help.leaf.adapt.annotation.return.purpose': 'Returns one annotation by id with its target, note, owning layer and code lines. Use when a search row, a report or another record names an annotation and its full note is needed.',
    'help.leaf.adapt.annotation.revise.purpose': (
        'Records a corrected note that replaces an earlier annotation on the same record or file, which stays archived. Use when a recorded observation turns out wrong or incomplete; an observation about a '
        'different record or file is a new annotation.'
    ),
    'help.leaf.adapt.annotation.search.purpose': (
        'Finds annotations by text, or returns the notes nearest a goal, plan or task id up the work hierarchy, or nearest a code position given as path or path:line. Use before starting or resuming work at a '
        'record or a file, to see what was noticed there earlier.'
    ),
    'help.leaf.adapt.blocker.create.purpose': (
        'Opens a blocker on a task revision when something in the codebase stops the task. Use when work cannot continue because of a defect, a missing piece or a failing dependency in the code; a problem '
        "with an AI model's own performance is a LEARNING instead, and a blocker is repaired in the codebase."
    ),
    'help.leaf.adapt.blocker.reopen.purpose': 'Reopens a blocker after it was resolved or superseded, with the reason, guarded by the newest blocker event seen. Use when the codebase problem it recorded comes back or its fix proves incomplete.',
    'help.leaf.adapt.blocker.resolve.purpose': (
        "Resolves the current occurrence of a blocker with the reason; a terminal_failure blocker also needs the investigation's evaluation_id and the newest event seen, other categories keep their existing "
        'resolution authority, and findings alone never resolve one. Use when the codebase problem that stopped a task has been fixed and verified.'
    ),
    'help.leaf.adapt.blocker.return.purpose': 'Returns one blocker by id with its task, category, state and events. Use when a search row, a situation report or a task names a blocker and its detail is needed.',
    'help.leaf.adapt.blocker.search.purpose': 'Finds blockers by text, or lists every blocker in order. Use before opening a blocker, to check whether the codebase problem is already recorded, or when picking up blocked work.',
    'help.leaf.adapt.blocker.supersede.purpose': 'Marks a blocker superseded with the reason, guarded by the newest blocker event seen. Use when a newer blocker or changed work replaces the problem it described.',
    'help.leaf.adapt.delegation.accept.purpose': (
        "Records a worker's response against the original request packet, which marks the request answered. Use when a delegated worker returns its result; the parent still reviews scope, changes and "
        'evidence, and checks them with `verify delegation check`, before completing any task.'
    ),
    'help.leaf.adapt.delegation.prepare.purpose': (
        'Saves an assignment packet for a program, plan, research record, task or chosen tasks, bound to the design specification agreed with the user and its source revisions. Use when handing bounded work '
        "to a subagent or another worker after the user's decisions are recorded and the specification is bound to the plan."
    ),
    'help.leaf.adapt.delegation.return.purpose': 'Returns a saved request or response packet with its body, sources, integrity facts and linked packets. Use when giving an assignment to a worker, or when reviewing what a worker answered.',
    'help.leaf.adapt.delegation.search.purpose': "Finds delegation packets by exact target, by text, or by state answered or unanswered. Use when tracking which assignments still wait for a worker's response.",
    'help.leaf.adapt.goal.abandon.purpose': 'Abandons a goal alone, with the reason; nothing under the goal is abandoned with it. Use when the owner drops the goal or it can no longer be met.',
    'help.leaf.adapt.goal.complete.purpose': "Moves an implemented goal to completed, on the owner's recorded approval when the goal switch requires it. Use when every record the goal lists is finished and the goal's outcome is accepted.",
    'help.leaf.adapt.goal.implement.purpose': 'Records that every record a goal lists is completed or abandoned, moving the goal to implemented. Use when the last program, plan or research record the goal lists has finished.',
    'help.leaf.adapt.goal.return.purpose': 'Returns one goal by id with its state, listed records and current revision id. Use when the full goal is needed, or its revision id before implementing, completing or abandoning it.',
    'help.leaf.adapt.goal.search.purpose': 'Finds goals by text, or lists every goal in order. Use when locating the goal a piece of work belongs to.',
    'help.leaf.adapt.gotcha.return.purpose': (
        'Returns one GOTCHA by id: a LEARNED lesson the user promoted, which may shape environment and codebase changes that address a verified model execution problem. Use when a search row or a report names '
        'a GOTCHA and its full lesson is needed before the work it guards.'
    ),
    'help.leaf.adapt.gotcha.search.purpose': (
        'Finds GOTCHA lessons by text or state, where the work happens; every GOTCHA write is a `manage gotcha` verb. Use before work in an area where a known model execution problem may repeat, to read the '
        'lessons that apply.'
    ),
    'help.leaf.adapt.learning.create.purpose': (
        'Records a LEARNING: an observed AI model performance problem with its write-once evidence, such as the command that surfaced it, the exit code, an error excerpt and the reproduction steps. Use when a '
        'model, the working one included, made a mistake worth preventing; a problem in the codebase is a blocker instead.'
    ),
    'help.leaf.adapt.learning.return.purpose': 'Returns one LEARNING by id with its evidence, category, priority and status. Use when a search row or a report names a LEARNING and its detail is needed.',
    'help.leaf.adapt.learning.revise.purpose': "Changes a LEARNING's text, category, priority or status while its evidence stays as recorded. Use when the description of an observed model problem needs correcting or its triage changes.",
    'help.leaf.adapt.learning.search.purpose': 'Finds LEARNING records by text or status. Use before recording a model performance problem, to find an existing record it repeats, or when reviewing the open lessons.',
    'help.leaf.adapt.plan.abandon.purpose': (
        'Abandons a plan and every ready task with one reason. A revision of the plan afterwards returns it to progressing or ready, returning the tasks its abandonment abandoned; tasks abandoned separately '
        'keep their state. Use when the owner drops the plan or its work can no longer proceed.'
    ),
    'help.leaf.adapt.plan.complete.purpose': "Moves an implemented plan to completed, on the owner's recorded approval when the plan switch requires it. Use when every task is completed or abandoned and the plan's outcome is accepted.",
    'help.leaf.adapt.plan.resume.purpose': "Reads a plan's current work: its state and its next ready tasks. Use when starting or returning to a plan's execution, to know what to do next.",
    'help.leaf.adapt.plan.return.purpose': (
        'Returns one plan by id with its state, current revision id, tasks and doctrine ids, shown as display ids or, with --permids, as permanent ids. Use when the full plan is needed, or its revision id '
        'before completing a task or revising the plan.'
    ),
    'help.leaf.adapt.plan.search.purpose': 'Finds plans by text, or lists every plan in order. Use when locating the plan a piece of work belongs to.',
    'help.leaf.adapt.program.abandon.purpose': (
        "Abandons a program, every ready or progressing member and each such member's ready tasks in one transaction, with one reason. A revision of the program afterwards returns it to progressing or ready, "
        'returning what its abandonment abandoned. Use when the owner drops the program or it can no longer proceed.'
    ),
    'help.leaf.adapt.program.checkpoint.purpose': (
        "Records a program's resume note, what a returning session needs to know first, at most 8192 UTF-8 bytes, guarded by the checkpoint last seen. Use at a stopping point in a program, before a session "
        'ends or compacts, so the next session resumes correctly.'
    ),
    'help.leaf.adapt.program.complete.purpose': "Moves an implemented program to completed, on the owner's recorded approval when the program switch requires it. Use when every member is finished and the program's outcome is accepted.",
    'help.leaf.adapt.program.discover.purpose': "Lists a plan group's plan and research records and the program that holds them. Use when a plan group id is known and its program or sibling records are needed.",
    'help.leaf.adapt.program.resume.purpose': "Derives a program's next ready member and that member's next ready task from record states, and returns the newest checkpoint note. Use when starting or returning to a program's execution.",
    'help.leaf.adapt.program.return.purpose': 'Returns one program by id with its state, members and current revision id. Use when the full program record or its revision id is needed.',
    'help.leaf.adapt.program.search.purpose': 'Finds programs by text, or lists every program in order. Use when locating the program a piece of work belongs to.',
    'help.leaf.adapt.research.abandon.purpose': (
        'Abandons a research record and every ready task with one reason. A revision of the record afterwards returns it to progressing or ready, returning the tasks its abandonment abandoned. Use when the '
        'research is dropped or can no longer proceed.'
    ),
    'help.leaf.adapt.research.complete.purpose': "Moves an implemented research record to completed, on the owner's recorded approval when its switch requires it. Use when every research task is finished and its findings are accepted.",
    'help.leaf.adapt.research.resume.purpose': (
        "Reads a research record's current work: its state and its next ready tasks, such as questions to answer, sources to acquire and assess, and intake. Use when starting or returning to research "
        'execution.'
    ),
    'help.leaf.adapt.research.return.purpose': (
        'Returns one research record by id with its state, current revision id, tasks and doctrine ids, shown as display ids or, with --permids, as permanent ids. Use when the full research record or its '
        'revision id is needed.'
    ),
    'help.leaf.adapt.research.search.purpose': 'Finds research records by text, or lists every one in order. Use when looking for research on a subject, or the record a research task belongs to.',
    'help.leaf.adapt.situation.report.purpose': (
        'Reports the current ADAPT state around one goal, program, plan or research record, computed in one read and stored nowhere: its state, its items by state, the last completed and next open item, the '
        'state move it can take, the path above it, and the open blockers and active lessons on the tasks under it. Use when resuming work or checking progress on a record.'
    ),
    'help.leaf.adapt.situation.search.purpose': 'Lists the records the situation report accepts, most recently touched first. Use when the id of the record to report on is no longer known.',
    'help.leaf.adapt.source.conform.purpose': (
        'Retrieves a bounded selection of caption or frame units from an exact source package generation, with their exact identities, source text and declared timings; a temporal match establishes no '
        'semantic support. Under development: every invocation answers DENIED_UNDER_DEVELOPMENT, so read source records with `scope source search` and `scope source return` meanwhile.'
    ),
    'help.leaf.adapt.source.return.purpose': 'Returns one source unit from an exact source package. Under development: every invocation answers DENIED_UNDER_DEVELOPMENT, so read source records with `scope source return` meanwhile.',
    'help.leaf.adapt.source.search.purpose': 'Finds source units in an exact source package. Under development: every invocation answers DENIED_UNDER_DEVELOPMENT, so find source records with `scope source search` meanwhile.',
    'help.leaf.adapt.source.submit.purpose': (
        'Records an authored statement with its supporting, contradicting or context evidence from exact source units, bound to a research revision and optionally a task or question; recording adds no '
        'semantic verdict. Under development: every invocation answers DENIED_UNDER_DEVELOPMENT.'
    ),
    'help.leaf.adapt.task.abandon.purpose': "Abandons one task with the reason, given its revision id and its plan's revision id. Use when a task's work is no longer needed or other tasks replace it.",
    'help.leaf.adapt.task.complete.purpose': (
        "Completes one task after checking its declared action against the file system: a created target exists, an edited target's hash changed, a moved target sits at its destination, and a delete target "
        "first moves into the plan folder's recycle/. Use right after doing a task's work, with its revision id and its plan's revision id."
    ),
    'help.leaf.adapt.task.return.purpose': 'Returns one task by id with its action, target, body, state and current revision id. Use before doing or completing a task, to read exactly what it requires.',
    'help.leaf.adapt.task.search.purpose': (
        "Finds tasks by text, or lists the tasks of one plan or research record with --plan, in their order; --status keeps one state's tasks, such as the next ready ones, "
        "filtered before --limit counts them. Use when locating a task, finding the next ready tasks, or reviewing a plan's task list."
    ),
}
