# kaizen.py verify skill check

[Area index and available verbs](CLI_VERIFY_skill.md).

Compares the applied skill snapshot with a fresh read of the skill store and reports whether it is current and each skill as fresh, stale, missing or invalid. Use after a skill is added or changed, or when a skill is not offered as expected.

Usage: `kaizen.py verify skill check [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |

Example: `kaizen.py verify skill check --output_json`
