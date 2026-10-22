# kaizen.py scope answer search

[Area index and available verbs](CLI_SCOPE_answer.md).

Lists the answered questions of one goal, program, plan or research record, or finds answers by text. Use when reviewing the decisions already recorded for a record before scoping or delegating its work.

Usage: `kaizen.py scope answer search [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--id` | flag | exact goal, program, plan or research id; the answered questions of that record are listed |
| `--limit` | flag | most rows returned; each leaf's own default when omitted |

Example: `kaizen.py scope answer search --id <g_..., prg_... or p_...> --output_json`
