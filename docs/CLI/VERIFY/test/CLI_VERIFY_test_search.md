# kaizen.py verify test search

[Area index and available verbs](CLI_VERIFY_test.md).

Lists the test lanes and every registered test module with its selector, lane and subjects, or those matching text, with the registry's findings, such as a lane member without declarations. Use when choosing which test target covers a change, or checking that every lane member is registered.

Usage: `kaizen.py verify test search [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--query` | flag | search text; without it, search enumerates every eligible record in deterministic order |
| `--limit` | flag | most rows returned; each leaf's own default when omitted |

Example: `kaizen.py verify test search --query "topic" --output_json`
