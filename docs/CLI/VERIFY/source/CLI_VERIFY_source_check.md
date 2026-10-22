# kaizen.py verify source check

[Area index and available verbs](CLI_VERIFY_source.md).

Checks a staged source candidate's package hashes and current asset bytes and returns fidelity findings; source fidelity does not decide whether the material supports a research statement. Under development: every invocation answers DENIED_UNDER_DEVELOPMENT.

Usage: `kaizen.py verify source check [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |

Example: `kaizen.py verify source check --output_json`
