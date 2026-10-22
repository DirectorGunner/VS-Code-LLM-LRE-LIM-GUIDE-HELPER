# kaizen.py improve lab search

[Area index and available verbs](CLI_IMPROVE_lab.md).

Lists lab proposals highest priority first, then oldest, with the owner's and the judge's verdicts, or those matching text or an exact status. Use when choosing which proposal to judge, decide or promote.

Usage: `kaizen.py improve lab search [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--query` | flag | search text; without it, search enumerates every eligible record in deterministic order |
| `--status` | flag | keep only the rows whose state is exactly this value |
| `--limit` | flag | most rows returned; each leaf's own default when omitted |

Example: `kaizen.py improve lab search --query "topic" --output_json`
