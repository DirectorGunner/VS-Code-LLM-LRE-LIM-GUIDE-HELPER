# kaizen-language-pack {"kind":"language_pack","language":"english","schema_version":1,"role":"messages"}
"""English descriptions each verify leaf gives its own payload fields."""

from __future__ import annotations

# Field names, shared descriptions, and leaf-specific descriptions.
PACK: dict[str, str] = {
    "input.verify.audit.lint.path": "one file or directory to check, answering each finding and recording each checked file's lint record, its hash, time and finding count; the whole codebase when path and paths are omitted, which records the run and every finding on it",
    "input.verify.audit.lint.paths": "files or directories to check in one call, as a list of repository paths, answering each finding and recording each checked file's lint record; refused together with path",
    "input.verify.audit.lint.relocations": "only with no path: each file or directory moved since the last recorded lint, as an \"old=new\" pair of repository paths. Passing the list, even empty, records every other file that left or appeared as a deletion or an addition",
    "input.verify.audit.contract_lint.body": "the prose to check",
    "input.verify.audit.contract_lint.path": "a file holding the prose to check, read when body is absent",
    "input.verify.audit.pii_scan.prompt": "the text to scan",
    "input.verify.audit.pii_scan.body": "the text to scan, read when prompt is absent",
    "input.verify.audit.pii_scan.path": "a file holding the text to scan, read when prompt and body are absent",
    "input.verify.audit.pii_scan.task_id": "the task the scan record names",
    "input.verify.audit.pii_scan.trace_id": "the trace the scan record names",
    "input.verify.audit.pii_scan.summary": "what the scan covered; a count of its hits when omitted",
    "input.verify.database.check.integrity": "true to add the integrity scan to the schema status",
    "input.verify.learned.create.learning_id": "the LEARNING the lesson is promoted from",
    "input.verify.learned.create.root_cause": "the root cause the research established, in one paragraph",
    "input.verify.learned.create.rejected_alternative": "the explanation the evidence rules out",
    "input.verify.learned.create.evidence_paths": "the repository paths of the files that prove the root cause, as an array; each is read and hashed at promotion",
    "input.verify.learned.create.title": "one-line lesson name; a fixed name when omitted",
    "input.verify.learned.create.summary": "the lesson in one paragraph; the root cause when omitted",
    "input.verify.learned.create.body": "the lesson text; the root cause and the rejected alternative when omitted",
    "input.verify.delegation.check.verification_id": "check this exact receipt; when omitted, check the newest delegation-review receipt for the result",
    "input.verify.test.run.target": "a lane, verbose, registry identity, declared subject, or tests.<module>; refused together with targets",
    "input.verify.test.run.targets": "several targets of the forms target takes, as a list, run in one call, each with its own result; refused together with target",
}
