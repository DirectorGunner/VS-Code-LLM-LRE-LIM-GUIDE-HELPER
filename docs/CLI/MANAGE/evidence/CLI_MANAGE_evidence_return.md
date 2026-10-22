# kaizen.py manage evidence return

[Area index and available verbs](CLI_MANAGE_evidence.md).

Returns one retained evidence receipt, case or run by its id, with its original provenance unchanged. Use when a record cites evidence by id and its content is needed.

Usage: `kaizen.py manage evidence return [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--id` | flag | ID of the record to read or change |

Example: `kaizen.py manage evidence return --id <qv_..., qe_... or qr_...> --output_json`
