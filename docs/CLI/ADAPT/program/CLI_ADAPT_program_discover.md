# kaizen.py adapt program discover

[Area index and available verbs](CLI_ADAPT_program.md).

Lists a plan group's plan and research records and the program that holds them. Use when a plan group id is known and its program or sibling records are needed.

Usage: `kaizen.py adapt program discover [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--input_json` | flag | strict UTF-8 JSON file for structured input (no public inline JSON) |
| `plan_group_id` | required field | the plan group whose plan and research records and program to list |

Example: `kaizen.py adapt program discover --input_json request.json --output_json`
