# kaizen.py manage profile select

[Area index and available verbs](CLI_MANAGE_profile.md).

Runs the body's action on owner mode profiles: list them, show one, or set one, exactly as `manage profile create` and `manage profile revise` do. Use when reading or setting the profile the owner names.

Usage: `kaizen.py manage profile select [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--input_json` | flag | strict UTF-8 JSON file for structured input (no public inline JSON) |
| `action` | optional field | list\|show\|set; list when omitted. The profile store reads the action from the body, whichever verb is named. Accepted values: list \| show \| set. |
| `name` | optional field | the profile name; required for show and set |
| `permission_mode` | optional field | set: plan\|ask\|agent\|full. Accepted values: plan \| ask \| agent \| full. |
| `designated_write_roots` | optional field | set: roots the profile may write, as a list, relative to the project data root, which is $KAIZEN when Kaizen works on itself and $DEVROOT/PROJECTS/Kaizen_<project folder name> otherwise; never db/ |
| `summary` | optional field | set: the profile summary; omitted uses the profile's generated default summary |

Example: `kaizen.py manage profile select --input_json request.json --output_json`
