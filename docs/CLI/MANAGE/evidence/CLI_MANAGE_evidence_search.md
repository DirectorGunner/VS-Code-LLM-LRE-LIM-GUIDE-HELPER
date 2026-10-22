# kaizen.py manage evidence search

[Area index and available verbs](CLI_MANAGE_evidence.md).

Lists retained evidence newest first, receipts, cases and runs, optionally of one kind or matching text. Use when looking for the evidence behind a check, a review or an investigation.

Usage: `kaizen.py manage evidence search [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--query` | flag | search text; without it, search enumerates every eligible record in deterministic order |
| `--kind` | flag | restrict retained evidence to receipt, case or run |
| `--limit` | flag | most rows returned; each leaf's own default when omitted |

Example: `kaizen.py manage evidence search --query "topic" --output_json`
