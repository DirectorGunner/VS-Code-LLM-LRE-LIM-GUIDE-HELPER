# kaizen.py improve lab propose

[Area index and available verbs](CLI_IMPROVE_lab.md).

Records a candidate variant for a task contract as an improvement proposal, at status proposed with no verdict or priority; nothing is applied. Use when an idea for doing a contract's task better should be judged against the lab's cases.

Usage: `kaizen.py improve lab propose [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--input_json` | flag | strict UTF-8 JSON file for structured input (no public inline JSON) |
| `contract` | required field | the task contract (the signature) this work serves |
| `title` | required field | one-line name for the candidate variant |
| `summary` | required field | what the variant changes |
| `body` | optional field | the variant text the judge reads |

Example: `kaizen.py improve lab propose --input_json request.json --output_json`
