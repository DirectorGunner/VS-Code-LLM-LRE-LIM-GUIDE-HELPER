# kaizen-language-pack {"kind":"language_pack","language":"english","schema_version":1,"role":"messages"}
"""English verb purposes for kaizen_components/verify: what each verb does and when to use it."""

PACK: dict[str, str] = {
    'help.leaf.verify.annotation.add.purpose': (
        'Records an annotation: one observation, made while verifying, about a record such as a goal, plan, task or blocker, or about a code file or line range, that lies outside the claim being checked, kept '
        'for later review. Use when a check turns up something worth remembering that the verification in hand does not cover.'
    ),
    'help.leaf.verify.annotation.return.purpose': 'Returns one annotation by id with its target, note, owning layer and code lines. Use when a search row, a report or another record names an annotation and its full note is needed.',
    'help.leaf.verify.annotation.revise.purpose': (
        'Records a corrected note that replaces an earlier annotation on the same record or file, which stays archived. Use when a recorded verification observation turns out wrong or incomplete; an '
        'observation about a different record or file is a new annotation.'
    ),
    'help.leaf.verify.annotation.search.purpose': 'Finds annotations by text, or lists every one in order. Use before verifying work on a record or a file, to see what was noticed there earlier.',
    'help.leaf.verify.audit.contract_lint.purpose': (
        'Checks prose, given as text or as a file, for filler, hedging and repeated sentences, and answers with the hits and their counts, or writes them to a report under work/ when there are many or '
        '--report asks. Use before recording rule, contract or design prose, to remove wording that adds nothing.'
    ),
    'help.leaf.verify.audit.lint.purpose': (
        "Checks code files against the declared bounds on file length, line length, comments, naming and paths, with --tokens the whole-file token bound, and type-checks Python files with Pyrefly. Given "
        "a path, or paths for several in one call, it "
        "answers their findings and records each checked file's lint record, its hash, time and finding count, which a run task naming that file completes on; without either it checks the whole codebase "
        'and records the run and every finding. Use after writing or refactoring code, and before completing a task that changed code files.'
    ),
    'help.leaf.verify.audit.pii_scan.purpose': (
        'Scans text, given inline or as a file, for secrets and personal data, records the scan, and answers with its hits. Use before text that may hold credentials, keys or personal details is stored in a '
        'record, a report or a delegation packet.'
    ),
    'help.leaf.verify.audit.return.purpose': 'Returns the findings of one recorded lint run by its run id. Use when `verify audit search` or a report names a lint run and its findings are needed.',
    'help.leaf.verify.audit.search.purpose': (
        'Lists the audit checks and names the active and the last completed recorded lint runs, whose ids `verify audit return` reads. Use when looking for the newest whole-codebase lint run to read its '
        'findings.'
    ),
    'help.leaf.verify.configuration.check.purpose': (
        'Reports whether the newest recorded configuration generation still matches the bytes of configuration.toml, and which keys were added or removed since it was recorded; writes nothing. Use after '
        'editing configuration.toml, or when a setting seems not to take effect, to learn whether `manage configuration sync` must run.'
    ),
    'help.leaf.verify.database.check.purpose': (
        "Reports the control database's schema status and its difference from the declared schema, and with integrity true adds an integrity scan. Use when a command is refused on schema status or drift, "
        'after a reconcile, or when the database may be damaged.'
    ),
    'help.leaf.verify.delegation.check.purpose': (
        'Checks one delegation result packet: whether its sources are intact, its evidence hashes match, its required checks passed and a parent review is recorded, answering passed, failed or needs_review. '
        "The verdict is advisory, and the check runs no tests. Use after a worker's result is accepted and reviewed, before completing the delegated tasks."
    ),
    'help.leaf.verify.delegation.record.purpose': (
        "Records the parent's review of a delegated result, bound to the exact request, result and checked files, with its conclusion, findings and remedies; the command does not execute the named checks. "
        "Use after running a delegation's required checks and saving their evidence files, so that `verify delegation check` can pass the result."
    ),
    'help.leaf.verify.learned.create.purpose': (
        'Promotes a LEARNING to a LEARNED lesson once research has established its root cause, recording that cause, the explanation the evidence rules out, and the files that tell the two '
        "apart, each read and hashed at promotion. Use when a model performance problem's cause is proven; the lesson then waits for the owner and becomes a GOTCHA only on their word."
    ),
    'help.leaf.verify.learned.return.purpose': 'Returns one LEARNED lesson by id with its root cause, rejected alternative, evidence and status. Use when a search row, a trace or a report names a lesson and its detail is needed.',
    'help.leaf.verify.learned.search.purpose': 'Finds LEARNED lessons by text or exact state, or lists every one in order. Use before promoting a LEARNING, to find a lesson it repeats, or when reviewing lessons waiting for the owner.',
    'help.leaf.verify.learned.trace.purpose': (
        'Returns one LEARNED lesson with the LEARNING it was promoted from and the GOTCHA promoted from it when one exists, in one read. Use when checking where a lesson came from or whether the owner '
        'promoted it.'
    ),
    'help.leaf.verify.research.record.purpose': (
        'Records evidence owned by an exact research-plan revision: source references or evidence files, with a summary, conclusion, findings and remedies; a revision of any other plan is refused. Use '
        'when research establishes a finding that must stay tied to the research revision it answers.'
    ),
    'help.leaf.verify.skill.check.purpose': (
        'Compares the applied skill snapshot with a fresh read of the skill store and reports whether it is current and each skill as fresh, stale, missing or invalid. Use after a skill is added or changed, '
        'or when a skill is not offered as expected.'
    ),
    'help.leaf.verify.source.check.purpose': (
        "Checks a staged source candidate's package hashes and current asset bytes and returns fidelity findings; source fidelity does not decide whether the material supports a research statement. Under "
        'development: every invocation answers DENIED_UNDER_DEVELOPMENT.'
    ),
    'help.leaf.verify.source.record.purpose': 'Records a source-conformance decision for an exact candidate hash and destination, which intake checks before admission. Under development: every invocation answers DENIED_UNDER_DEVELOPMENT.',
    'help.leaf.verify.test.return.purpose': (
        'Returns one registered test module, named by registry identity, selector or declared subject, with its lane, effect, subjects, the seconds of its last recorded run as last_seconds and the runtime '
        'class, fast or verbose, derived from them. Use when choosing a test target for a change or checking how a test module is declared.'
    ),
    'help.leaf.verify.test.run.purpose': (
        "Runs one test target, a lane, which runs the lane's fast modules, the target verbose, which runs every verbose module of both lanes, a registry identity, a declared subject or tests.<module>, "
        "records each module's seconds, and answers OK or FAILED with the exit code and the tail of the runner's output. With targets it resolves several targets before any runs, runs each "
        "as one target runs, and answers each one's result, OK only when every target passed. Use after changing code, to run the tests that cover it."
    ),
    'help.leaf.verify.test.search.purpose': (
        "Lists the test lanes and every registered test module with its selector, lane and subjects, or those matching text, with the registry's findings, such as a lane member without declarations. Use when "
        'choosing which test target covers a change, or checking that every lane member is registered.'
    ),
}
