# kaizen-language-pack {"kind":"language_pack","language":"english","schema_version":1,"role":"messages"}
"""English verb purposes for kaizen_components/improve: what each verb does and when to use it."""

PACK: dict[str, str] = {
    'help.leaf.improve.annotation.add.purpose': (
        'Records an annotation: one observation, made while reviewing, about a record such as a goal, plan, task or retrospective, or about a code file or line range, that lies outside the retrospective in '
        'hand, kept for later review. Use when a review turns up something worth remembering that the retrospective being written does not cover.'
    ),
    'help.leaf.improve.annotation.return.purpose': 'Returns one annotation by id with its target, note, owning layer and code lines. Use when a search row, a report or another record names an annotation and its full note is needed.',
    'help.leaf.improve.annotation.revise.purpose': (
        'Records a corrected note that replaces an earlier annotation on the same record or file, which stays archived. Use when a recorded review observation turns out wrong or incomplete; an observation '
        'about a different record or file is a new annotation.'
    ),
    'help.leaf.improve.annotation.search.purpose': 'Finds annotations by text, or lists every one in order. Use before reviewing a record or a file, to see what was noticed there earlier.',
    'help.leaf.improve.anti_pattern.create.purpose': 'Creates a record of a pattern that harms maintainability. Under development: every invocation answers DENIED_UNDER_DEVELOPMENT.',
    'help.leaf.improve.anti_pattern.retire.purpose': 'Retires a recorded anti-pattern that no longer applies. Under development: every invocation answers DENIED_UNDER_DEVELOPMENT.',
    'help.leaf.improve.anti_pattern.return.purpose': 'Returns one recorded anti-pattern by id. Under development: every invocation answers DENIED_UNDER_DEVELOPMENT.',
    'help.leaf.improve.anti_pattern.revise.purpose': 'Revises a recorded anti-pattern. Under development: every invocation answers DENIED_UNDER_DEVELOPMENT.',
    'help.leaf.improve.anti_pattern.search.purpose': 'Finds recorded anti-patterns. Under development: every invocation answers DENIED_UNDER_DEVELOPMENT.',
    'help.leaf.improve.blocker_eval.create.purpose': (
        'Records one investigation of a codebase blocker, bound to its current event and task revision: the question, method, observations, findings and limitations, with the tested files and registered '
        "evidence, each checked against its sha256. It runs no checks and never resolves the blocker. Use after reproducing or checking a blocker's condition and registering the evidence, before `adapt "
        "blocker resolve`, which needs the investigation's id."
    ),
    'help.leaf.improve.blocker_eval.return.purpose': 'Returns one blocker investigation by id with its question, method, observations, findings, limitations, subjects and evidence. Use when resolving a blocker or reviewing why it was cleared.',
    'help.leaf.improve.blocker_eval.search.purpose': 'Lists the investigations of one blocker, given its id, newest first. Use before investigating a blocker again, to read what earlier investigations found.',
    'help.leaf.improve.irl.return.purpose': 'Returns one In Real Life impact study. Under development: every invocation answers DENIED_UNDER_DEVELOPMENT.',
    'help.leaf.improve.irl.search.purpose': 'Finds In Real Life impact studies. Under development: every invocation answers DENIED_UNDER_DEVELOPMENT.',
    'help.leaf.improve.lab.propose.purpose': (
        "Records a candidate variant for a task contract as an improvement proposal, at status proposed with no verdict or priority; nothing is applied. Use when an idea for doing a contract's task better "
        "should be judged against the lab's cases."
    ),
    'help.leaf.improve.lab.record.purpose': "Sets the owner's verdict, yes or no, and priority together on one lab proposal, kept apart from the judge's suggestion. Use when the owner decides a proposal after reading the lab's advisory judgment.",
    'help.leaf.improve.lab.return.purpose': "Returns one lab proposal by id with its variant text, the owner's verdict and priority, and the judge's suggested pair. Use when reviewing a proposal before recording a decision on it.",
    'help.leaf.improve.lab.run.purpose': (
        "Asks the configured text backend to judge a contract's proposals against its lab cases, at most 50 or the given limit, optionally of one category, and stores one advisory yes or no per proposal with "
        "the strongest priority any case suggested. It never changes a proposal's status or the owner's verdict. Use after proposing variants for a contract, to get the judge's view before the owner decides."
    ),
    'help.leaf.improve.lab.search.purpose': (
        "Lists lab proposals highest priority first, then oldest, with the owner's and the judge's verdicts, or those matching text or an exact status. Use when choosing which proposal to judge, decide or "
        'promote.'
    ),
    'help.leaf.improve.lab_case.create.purpose': (
        'Records one lab case: a title and summary with an optional category, scope, status, fixture path and expected behavior as JSON, which `improve lab run` judges proposals against. Use when a task '
        'contract needs a concrete case its variants must handle.'
    ),
    'help.leaf.improve.lab_case.return.purpose': 'Returns one lab case by id with its category, scope, status, fixture path and expected behavior. Use when reading what a case expects before proposing or judging variants.',
    'help.leaf.improve.lab_case.search.purpose': "Finds lab cases by text or exact status, or lists every one in order. Use before creating a case, to find an existing one, or when choosing the cases a contract's variants must meet.",
    'help.leaf.improve.retrospective.create.purpose': (
        'Opens a retrospective on the record it is about: notes on what has been worked out so far, with optional unverified hypotheses and proposed changes. Use when figuring out why something happened or '
        'how a process could improve; a report of what was done belongs to `manage report`.'
    ),
    'help.leaf.improve.retrospective.purge.purpose': (
        'Deletes the named retrospectives without a backup; a version whose replacement is not named too is refused, so a chain is purged whole from the named version forward. Use only when the owner asks for '
        'those retrospectives to be removed.'
    ),
    'help.leaf.improve.retrospective.return.purpose': 'Returns one retrospective by id with its anchor, notes, hypotheses and proposed changes. Use when continuing or reviewing a retrospective.',
    'help.leaf.improve.retrospective.revise.purpose': "Appends the next version of a retrospective with new notes, hypotheses or proposed changes, leaving one current version. Use when a retrospective's thinking moves on.",
    'help.leaf.improve.retrospective.search.purpose': 'Finds retrospectives by text, or lists them in order. Use before opening a retrospective on a record, to continue an existing one instead of starting another.',
}
