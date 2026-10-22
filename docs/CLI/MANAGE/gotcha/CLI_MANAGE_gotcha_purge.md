# kaizen.py manage gotcha purge

[Area index and available verbs](CLI_MANAGE_gotcha.md).

Deletes the named GOTCHAs with their revisions and session attachments, without a backup. Use only when the owner asks for those GOTCHAs to be removed.

Usage: `kaizen.py manage gotcha purge [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--input_json` | flag | strict UTF-8 JSON file for structured input (no public inline JSON) |
| `gotcha_ids` | required field | the GOTCHAs to delete with their revisions and session attachments, as a nonempty list of ids |

Example: `kaizen.py manage gotcha purge --input_json request.json --output_json`
