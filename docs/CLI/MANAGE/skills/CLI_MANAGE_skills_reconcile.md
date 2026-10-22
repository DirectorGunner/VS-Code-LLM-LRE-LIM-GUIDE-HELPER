# kaizen.py manage skills reconcile

[Area index and available verbs](CLI_MANAGE_skills.md).

Plans, or applies on the confirmed plan hash, the validated skill-context snapshot of the store to the control database, and reports whether every host surface holds the same link set. Use after skills change, when `verify skill check` reports the snapshot is not current.

Usage: `kaizen.py manage skills reconcile [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--input_json` | flag | strict UTF-8 JSON file for structured input (no public inline JSON) |
| `action` | optional field | plan\|apply; plan when omitted. Accepted values: plan \| apply. |
| `store_root` | optional field | the skill store root |
| `host` | optional field | codex\|claude\|both, or a list of them; the hosts whose skill surfaces the snapshot records; both when omitted. Accepted values: codex \| claude \| both. |
| `confirm_plan` | optional field | apply: the plan hash the plan step reported |

Example: `kaizen.py manage skills reconcile --input_json request.json --output_json`
