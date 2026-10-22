# kaizen.py manage database restore

[Area index and available verbs](CLI_MANAGE_database.md).

Plans a restore of the control database from a backup folder, which is the default, or applies exactly that plan once its hash is confirmed, taking a rescue snapshot of the current database first. Use when the database must return to a backed-up state.

Usage: `kaizen.py manage database restore [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--input_json` | flag | strict UTF-8 JSON file for structured input (no public inline JSON) |
| `action` | optional field | plan\|apply; plan when omitted. Accepted values: plan \| apply. |
| `backup_dir` | optional field | the backup directory to restore from |
| `confirm_plan` | optional field | apply: the plan hash the plan step reported |
| `accept_missing_rescue` | optional field | apply: true to proceed when no rescue snapshot of the current database can be taken |
| `reason` | optional field | why the restore is being run |

Example: `kaizen.py manage database restore --input_json request.json --output_json`
