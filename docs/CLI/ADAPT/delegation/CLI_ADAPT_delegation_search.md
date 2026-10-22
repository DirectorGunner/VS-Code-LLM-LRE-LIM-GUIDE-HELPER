# kaizen.py adapt delegation search

Read the [area workflow and shared prerequisites](CLI_ADAPT_delegation.md) before using this command.

Finds delegation packets by exact target, by text, or by state answered or unanswered. Use when tracking which assignments still wait for a worker's response.

--id matches the exact program, plan, research, or task target. --query searches packet text; results contain bounded metadata. --limit caps returned rows.
--status unanswered or answered selects requests only. Unanswered means no result is recorded; answered means at least one result is recorded. These states describe stored responses, not worker liveness or verification approval.

Find unanswered requests for one target:
    kaizen.py adapt delegation search --id TARGET_ID --status unanswered --limit 20
Include a goal/program/plan and all its descendants:
    kaizen.py adapt situation report --id GOAL_PROGRAM_OR_PLAN_ID
The report omits packet bodies and omits the delegation list when empty. historical_unlinked marks requests whose earlier pairing was never recorded; it does not establish unfinished work.

Read a selected packet: kaizen.py adapt delegation return --help.

Usage: `kaizen.py adapt delegation search [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--query` | flag | search text; without it, search enumerates every eligible record in deterministic order |
| `--status` | flag | keep only the rows whose state is exactly this value. Accepted values: unanswered \| answered. |
| `--id` | flag | ID of the record to read or change |
| `--limit` | flag | most rows returned; each leaf's own default when omitted |

Example: `kaizen.py adapt delegation search --query "topic" --output_json`
