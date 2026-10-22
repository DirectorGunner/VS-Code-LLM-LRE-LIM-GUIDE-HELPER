# kaizen.py improve blocker_eval search

[Area index and available verbs](CLI_IMPROVE_blocker_eval.md).

Lists the investigations of one blocker, given its id, newest first. Use before investigating a blocker again, to read what earlier investigations found.

Usage: `kaizen.py improve blocker_eval search [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--id` | flag | ID of the record to read or change |
| `--limit` | flag | most rows returned; each leaf's own default when omitted |

Example: `kaizen.py improve blocker_eval search --id blk_... --output_json`
