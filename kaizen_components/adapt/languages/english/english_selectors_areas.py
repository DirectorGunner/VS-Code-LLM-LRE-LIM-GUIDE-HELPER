# kaizen-language-pack {"kind":"language_pack","language":"english","schema_version":1,"role":"messages"}
"""English words of the adapt family's areas: the surface form, purpose and short description of each area."""

from __future__ import annotations

# Families, areas, verbs, and the purposes shown above their listings.
PACK: dict[str, str] = {
    "area.blocker": "blocker",
    "area.learning": "learning",
    "area.situation": "situation",
    "area.adapt.plan.purpose": (
        "Plan execution uses an explicit plan ID. `resume` reads the plan's current work. "
        "The plan's state follows its tasks: progressing once the first is completed or abandoned, implemented once every one is completed or abandoned with at least one completed, and abandoned when every one is abandoned. "
        "`complete` follows implemented, on the owner's recorded approval when the plan switch is true, and `abandon` abandons the plan and every ready task with one reason. "
        "A revision returns the plan to progressing when a task under it is completed or abandoned and to ready otherwise, returning the tasks its abandonment abandoned; tasks abandoned separately keep their state. "
        "A research record is executed by `adapt research`."),
    "area.adapt.research.purpose": (
        "Research execution uses an explicit research record ID. Research is the plan type that defines part of a specification: its tasks include developing and answering questions, acquiring and assessing sources, and intake, and it may carry limited code edits for tests and trials.\n\n"
        "`resume` reads the record's current work. The record's state follows its tasks: progressing once the first is completed or abandoned, implemented once every one is completed or abandoned with at least one completed, and abandoned when every one is abandoned. "
        "`complete` follows implemented, on the owner's recorded approval when the research switch is true, and `abandon` abandons the record and every ready task with one reason. "
        "A revision returns the record to progressing when a task under it is completed or abandoned and to ready otherwise, returning the tasks its abandonment abandoned."),
    "area.adapt.program.purpose": (
        "Program execution names the program ID. `resume` derives the next ready member and its next ready task from record states and returns the newest checkpoint note, `checkpoint` records that note, and `discover` lists a plan group's records and its program.\n\nThe program's state follows its members: progressing once the first leaves ready, implemented once none is ready or progressing and at least one is implemented or completed, and abandoned when every one is abandoned. "
        "`complete` follows implemented, on the owner's recorded approval when the program switch is true, and `abandon` abandons the program, every ready or progressing member and each such member's ready tasks in one transaction, with one reason. "
        "A revision returns the program to progressing when a member has left ready and to ready otherwise, returning what its abandonment abandoned."
    ),
    "area.adapt.task.purpose": "Task commands name the task ID. `complete` and `abandon` name it with the revision IDs `adapt task return` and `scope plan return` answer, and `scope task revise` is the revising verb.",
    "area.adapt.annotation.short": "record an observation outside the current execution work for later review",
    "area.adapt.blocker.short": "record and resolve blockers on codebase work",
    "area.adapt.delegation.short": "prepare and accept bounded subagent packets",
    "area.adapt.goal.short": "execute the goal lifecycle",
    "area.adapt.gotcha.short": "retrieve GOTCHA lessons, the last rung of the lesson pipeline. GOTCHAs are managed in the manage cycle.",
    "area.adapt.learning.short": "record LEARNING lessons, an observed AI model performance problem with its evidence",
    "area.adapt.plan.short": "execute plans",
    "area.adapt.program.short": "execute programs",
    "area.adapt.research.short": "execute research records",
    "area.adapt.source.short": "retrieve source units and record research evidence selections",
    "area.adapt.task.short": "execute tasks",
    "area.adapt.situation.short": "report the current state of the ADAPT cycle around one record",
    "area.adapt.annotation.purpose": "An observation made while executing that is outside the current work: noticed in passing, not part of the task in hand, and recorded for later review.",
    "area.adapt.blocker.purpose": "Blockers on the owning plan's work: `create` opens one when something in the codebase stops the task, and `resolve`, `reopen`, and `supersede` move it as the work changes. A blocker is repaired in the codebase and never enters the lesson pipeline.",
    "area.adapt.delegation.purpose": "Delegate programs, plans, research, tasks, or selected tasks using the design agreed with the user. Keep each assignment and its linked responses as retrievable packets.",
    "area.adapt.goal.purpose": "Goal execution names the goal ID. `implement` records that every record the goal lists is completed or abandoned, `complete` follows implemented, on the owner's recorded approval when the goal switch is true, and `abandon` abandons the goal alone with a reason: nothing under a goal is abandoned with it. A revision of the goal, of a record it lists, or of work under that record returns the goal to ready unless the goal is abandoned.",
    "area.adapt.gotcha.purpose": "GOTCHA records, the last rung of the lesson pipeline, read where the work happens. Every GOTCHA write is a `manage gotcha` verb.",
    "area.adapt.learning.purpose": "LEARNING records, the observed AI model performance problem with its write-once evidence. `revise` changes the text, category, priority, and status. Sufficient research promotes one into a LEARNED. A problem in the codebase is not a LEARNING, it is a blocker.",
    "area.adapt.source.purpose": "Retrieve bounded caption or frame units from an exact source package, then record an authored statement and its selected evidence under a research revision. This area is being developed. Until the feature is designed, every invocation answers DENIED_UNDER_DEVELOPMENT. Source records stay readable through `scope source search` and `scope source return`.",
    "area.adapt.situation.purpose": (
        "The current state of the ADAPT cycle around one goal, program, plan, or research record, "
        "computed from record states in one read and stored nowhere. `report` walks the hierarchy from "
        "the id given: the record's state, its items counted by state, the last completed item by "
        "order, the next open item, the state move the record can take, the path above it, and the "
        "open blockers and active lessons on the tasks under it; a record on a work item nests that "
        "item's report. `search` lists the records the report accepts, most recently touched first, "
        "for a caller that no longer holds the id. The report carries no decision or authorization: "
        "those stay in the record bodies and the work root."
    ),
}
