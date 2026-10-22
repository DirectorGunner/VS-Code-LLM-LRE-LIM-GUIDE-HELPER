# kaizen.py verify source record

[Area index and available verbs](CLI_VERIFY_source.md).

Records a source-conformance decision for an exact candidate hash and destination, which intake checks before admission. Under development: every invocation answers DENIED_UNDER_DEVELOPMENT.

Usage: `kaizen.py verify source record [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |

Example: `kaizen.py verify source record --output_json`
