# kaizen.py improve blocker_eval create

[Area index and available verbs](CLI_IMPROVE_blocker_eval.md).

Records one investigation of a codebase blocker, bound to its current event and task revision: the question, method, observations, findings and limitations, with the tested files and registered evidence, each checked against its sha256. It runs no checks and never resolves the blocker. Use after reproducing or checking a blocker's condition and registering the evidence, before `adapt blocker resolve`, which needs the investigation's id.

Read the blocker first to obtain its task_revision_id and current_event_id. Run the applicable reproduction or check, and save its output as evidence files. This command records the investigation; it does not execute checks.

Use evaluation.json with this shape, replacing the identifiers and hashes with the values you read:
    {
      "blocker_id": "BLOCKER_ID", "expected_event_id": "CURRENT_EVENT_ID",
      "task_revision_id": "TASK_REVISION_ID",
      "question": "Does the failing reproduction now reach the required state?",
      "method": "Describe the exact command or inspection performed.",
      "observations": "Record what happened, including incomplete attempts.",
      "findings": "Explain what those observations support.",
      "limitations": "State the untested conditions.",
      "subjects": [{"path": "SUBJECT_PATH", "sha256": "SUBJECT_SHA256"}],
      "evidence": [{"path": "EVIDENCE_PATH", "sha256": "EVIDENCE_SHA256"}]
    }
    kaizen.py improve blocker_eval create --input_json evaluation.json --output_json

Findings may be negative or inconclusive. A new investigation may name previous_evaluation_id; each record remains immutable.

After deciding that the evidence supports clearance, use adapt blocker resolve with expected_state, expected_event_id, summary and evaluation_id. Resolution rechecks subject and evidence bytes and binds the evaluation to that occurrence. A reopened blocker requires a new investigation. File checks describe observed snapshots and do not lock the filesystem.

Usage: `kaizen.py improve blocker_eval create [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--input_json` | flag | strict UTF-8 JSON file for structured input (no public inline JSON) |
| `blocker_id` | required field | the codebase blocker this investigation concerns |
| `expected_event_id` | required field | the exact current blocker event; stale occurrences are refused |
| `task_revision_id` | required field | the exact task revision belonging to the blocker |
| `question` | required field | the blocking condition or clearance criterion being investigated |
| `method` | required field | the checks and reasoning used to investigate the condition |
| `subjects` | required field | tested subjects as path and sha256 objects; current bytes must match |
| `observations` | required field | what the investigation observed, including incomplete attempts |
| `findings` | required field | the findings supported by the evidence |
| `evidence` | required field | evidence files as path and sha256 objects, each read, checked and recorded when the investigation is written |
| `limitations` | optional field | what the evidence does not establish |
| `previous_evaluation_id` | optional field | an earlier investigation of the same blocker |

Example: `kaizen.py improve blocker_eval create --input_json request.json --output_json`
