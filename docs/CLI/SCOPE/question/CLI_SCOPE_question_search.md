# kaizen.py scope question search

[Area index and available verbs](CLI_SCOPE_question.md).

Lists the questions asked of one goal, program, plan or research record, or finds questions by text or state. Use when reviewing what is still open on a record before scoping further.

Usage: `kaizen.py scope question search [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--query` | flag | search text; without it, search enumerates every eligible record in deterministic order |
| `--status` | flag | keep only the rows whose state is exactly this value |
| `--id` | flag | exact goal, program, plan or research id; the questions asked of that record are listed |
| `--limit` | flag | most rows returned; each leaf's own default when omitted |

Example: `kaizen.py scope question search --id <g_..., prg_... or p_...> --output_json`
