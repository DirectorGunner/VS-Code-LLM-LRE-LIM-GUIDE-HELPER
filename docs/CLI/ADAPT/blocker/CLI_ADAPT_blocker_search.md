# kaizen.py adapt blocker search

[Area index and available verbs](CLI_ADAPT_blocker.md).

Finds blockers by text, or lists every blocker in order. Use before opening a blocker, to check whether the codebase problem is already recorded, or when picking up blocked work.

Usage: `kaizen.py adapt blocker search [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--query` | flag | search text; without it, search enumerates every eligible record in deterministic order |
| `--status` | flag | keep only the rows whose state is exactly this value. Accepted values: open \| resolved \| superseded. |
| `--limit` | flag | most rows returned; each leaf's own default when omitted |

Example: `kaizen.py adapt blocker search --query "topic" --output_json`
