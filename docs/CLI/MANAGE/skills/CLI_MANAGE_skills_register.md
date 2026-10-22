# kaizen.py manage skills register

[Area index and available verbs](CLI_MANAGE_skills.md).

Plans, or applies on the confirmed plan hash, the links that expose store skills to Codex, Claude Code or both, for one skill or all, or with action status reports the current links. Use when a skill must become available to a host.

Usage: `kaizen.py manage skills register [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--input_json` | flag | strict UTF-8 JSON file for structured input (no public inline JSON) |
| `action` | optional field | status\|plan\|apply; plan when omitted. Accepted values: status \| plan \| apply. |
| `skill` | optional field | one skill to act on; every skill when omitted |
| `store_root` | optional field | the skill store root |
| `host` | optional field | the host whose links are managed. Accepted values: codex \| claude \| both. |
| `confirm_plan` | optional field | apply: the plan hash the plan step reported |

Example: `kaizen.py manage skills register --input_json request.json --output_json`
