# kaizen.py scope plan draft_check

[Area index and available verbs](CLI_SCOPE_plan.md).

Lists every problem of a draft at once, each with its line, key, rule and fix, by calling the checks plan and task creation call. Use after editing a draft by hand or by script, and before promoting.

Usage: `kaizen.py scope plan draft_check [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--id` | flag | ID of the record to read or change |

Example: `kaizen.py scope plan draft_check --id <wa_... or p_...> --output_json`
