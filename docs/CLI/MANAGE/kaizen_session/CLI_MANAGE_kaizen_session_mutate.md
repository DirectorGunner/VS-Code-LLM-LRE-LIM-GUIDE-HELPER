# kaizen.py manage kaizen_session mutate

[Area index and available verbs](CLI_MANAGE_kaizen_session.md).

Sets the owner-settable columns of one Kaizen session: its state to closed or canceled, or its rating. Use when the owner closes, cancels or rates a session.

Usage: `kaizen.py manage kaizen_session mutate [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--input_json` | flag | strict UTF-8 JSON file for structured input (no public inline JSON) |
| `by_session_id` | required field | the session whose owner-settable columns change |
| `change_state` | optional field | closed\|canceled; the session states a command may set. Accepted values: closed \| canceled. |
| `change_rating` | optional field | poor\|acceptable\|excellent, or clear to remove the rating. Accepted values: poor \| acceptable \| excellent \| clear. |

Example: `kaizen.py manage kaizen_session mutate --input_json mutate.json --output_json`
