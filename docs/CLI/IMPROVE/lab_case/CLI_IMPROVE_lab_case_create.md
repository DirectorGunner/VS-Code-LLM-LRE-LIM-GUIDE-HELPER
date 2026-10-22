# kaizen.py improve lab_case create

[Area index and available verbs](CLI_IMPROVE_lab_case.md).

Records one lab case: a title and summary with an optional category, scope, status, fixture path and expected behavior as JSON, which `improve lab run` judges proposals against. Use when a task contract needs a concrete case its variants must handle.

Usage: `kaizen.py improve lab_case create [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--input_json` | flag | strict UTF-8 JSON file for structured input (no public inline JSON) |
| `title` | required field | the lab case title |
| `summary` | required field | a concise description of the recorded evidence |
| `body` | optional field | supporting detail for the record |
| `category` | optional field | the lab case category |
| `scope` | optional field | the case scope |
| `status` | optional field | the case state |
| `path` | optional field | the fixture path |
| `expected_json` | optional field | a JSON-encoded string describing the lab case's expected behavior |

Example: `kaizen.py improve lab_case create --input_json request.json --output_json`
