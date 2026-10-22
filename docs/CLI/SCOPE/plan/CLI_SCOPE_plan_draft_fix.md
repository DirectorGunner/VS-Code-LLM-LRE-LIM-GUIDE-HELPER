# kaizen.py scope plan draft_fix

[Area index and available verbs](CLI_SCOPE_plan.md).

Rewrites the draft with line feeds alone, without a byte order mark, and with a key on every line, leaving a line that does not parse as written. Use when draft_check reports those problems.

Usage: `kaizen.py scope plan draft_fix [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--id` | flag | ID of the record to read or change |

Example: `kaizen.py scope plan draft_fix --id <wa_... or p_...> --output_json`
