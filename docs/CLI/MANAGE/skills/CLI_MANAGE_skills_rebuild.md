# kaizen.py manage skills rebuild

[Area index and available verbs](CLI_MANAGE_skills.md).

Plans, or applies on the confirmed plan hash, the skill store's INDEX.md for one skill or all; it never writes a host path. Use after a skill is added, renamed or removed in the store.

Usage: `kaizen.py manage skills rebuild [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--input_json` | flag | strict UTF-8 JSON file for structured input (no public inline JSON) |
| `action` | optional field | status\|plan\|apply; plan when omitted. Accepted values: status \| plan \| apply. |
| `skill` | optional field | one skill to act on; every skill when omitted |
| `store_root` | optional field | the skill store root |
| `host` | optional field | the host whose links are managed. Accepted values: codex \| claude \| both. |
| `confirm_plan` | optional field | apply: the plan hash the plan step reported |

Example: `kaizen.py manage skills rebuild --input_json request.json --output_json`
