# kaizen-language-pack {"kind":"language_pack","language":"english","schema_version":1,"role":"messages"}
"""English sentences the help renderer, the parser and the runner say in their own voice for the improve family: headings, usage lines, denial sentences, prompts, remedies and the other words no selector, field, effect or example file carries."""

from __future__ import annotations

PACK: dict[str, str] = {
    "identifier.blocker_eval": "bev_...",
    "identifier.proposal": "ip_...",
    "identifier.lab_case": "qe_...",
    "identifier.retrospective": "ret_...",
    'help.leaf.improve.blocker_eval.create': (
     'Read the blocker first to obtain its task_revision_id and current_event_id. Run the applicable reproduction or check, and save its output as evidence files. This command records the investigation; it does not execute checks.\n\n'
     'Use evaluation.json with this shape, replacing the identifiers and hashes with the values you read:\n'
     '    {\n'
     '      "blocker_id": "BLOCKER_ID", "expected_event_id": "CURRENT_EVENT_ID",\n'
     '      "task_revision_id": "TASK_REVISION_ID",\n'
     '      "question": "Does the failing reproduction now reach the required state?",\n'
     '      "method": "Describe the exact command or inspection performed.",\n'
     '      "observations": "Record what happened, including incomplete attempts.",\n'
     '      "findings": "Explain what those observations support.",\n'
     '      "limitations": "State the untested conditions.",\n'
     '      "subjects": [{"path": "SUBJECT_PATH", "sha256": "SUBJECT_SHA256"}],\n'
     '      "evidence": [{"path": "EVIDENCE_PATH", "sha256": "EVIDENCE_SHA256"}]\n'
     '    }\n'
     '    kaizen.py improve blocker_eval create --input_json evaluation.json --output_json\n\n'
     'Findings may be negative or inconclusive. A new investigation may name previous_evaluation_id; each record remains immutable.\n\n'
     'After deciding that the evidence supports clearance, use adapt blocker resolve with expected_state, expected_event_id, summary and evaluation_id. Resolution rechecks subject and evidence bytes and binds the evaluation to that occurrence. A reopened blocker requires a new investigation. File checks describe observed snapshots and do not lock the filesystem.'),
    'lab.case.invalid_expected_json': 'expected_json must contain valid JSON',
    'lab.case.invalid_limit': 'provide a limit from 1 through {maximum}',
    'lab.case.missing': 'search improve lab_case and select an existing case',
    'lab.case.required': 'create lab cases with improve lab_case create before judging proposals',
    'lab.case_set.count': 'Lab cases: {count}',
    'lab.case_set.heading': '## Lab cases (the trainset)',
}
