# kaizen.py scope plan draft_show

[Area index and available verbs](CLI_SCOPE_plan.md).

Writes DRAFT_REVIEW.md beside the draft: its state, every problem, and every line in the order promote places it. Use to hand the draft to the owner for review.

Usage: `kaizen.py scope plan draft_show [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--id` | flag | ID of the record to read or change |

Example: `kaizen.py scope plan draft_show --id <wa_... or p_...> --output_json`
