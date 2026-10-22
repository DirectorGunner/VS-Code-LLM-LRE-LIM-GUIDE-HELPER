# kaizen.py adapt delegation accept

Read the [area workflow and shared prerequisites](CLI_ADAPT_delegation.md) before using this command.

Records a worker's response against the original request packet, which marks the request answered. Use when a delegated worker returns its result; the parent still reviews scope, changes and evidence, and checks them with `verify delegation check`, before completing any task.

Pass the original request packet ID with --id and supply a result file:
    kaizen.py adapt delegation accept --id REQUEST_PACKET_ID --input_json result.json
result.json:
    {
      "title": "Storage result",
      "summary": "Completed the requested storage changes.",
      "body": "Changed files: ... Passed: ... Failed: ... Not run: ..."
    }
The result copies the request's target and source identity. Its body must fit delegation.body_character_limit, configured as 81920 characters. Multiple results may answer the same request.
The first result makes the request answered and removes it from open-delegation reporting. Acceptance records a response; the parent still reviews scope, changes, and verification evidence before completing tasks. Task and plan completion are separate operations.

Review recorded results: kaizen.py adapt delegation return --help.
Check review evidence: kaizen.py verify delegation check --help.
After verification, task completion details: kaizen.py adapt task complete --help.

Usage: `kaizen.py adapt delegation accept [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--input_json` | flag | strict UTF-8 JSON file for structured input (no public inline JSON) |
| `--id` | flag | ID of the record to read or change |
| `title` | required field | required one-line packet name |
| `summary` | required field | the packet summary |
| `body` | required field | required assignment or result text; the final stored body must fit delegation.body_character_limit |
| `payload_json` | optional field | optional caller metadata object; generated delegation field names are reserved |

Example: `kaizen.py adapt delegation accept --id REQUEST_PACKET_ID --input_json request.json --output_json`
