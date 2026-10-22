# kaizen.py verify test return

[Area index and available verbs](CLI_VERIFY_test.md).

Returns one registered test module, named by registry identity, selector or declared subject, with its lane, effect, subjects, the seconds of its last recorded run as last_seconds and the runtime class, fast or verbose, derived from them. Use when choosing a test target for a change or checking how a test module is declared.

Usage: `kaizen.py verify test return [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--id` | flag | ID of the record to read or change |

Example: `kaizen.py verify test return --id <test-identity> --output_json`
