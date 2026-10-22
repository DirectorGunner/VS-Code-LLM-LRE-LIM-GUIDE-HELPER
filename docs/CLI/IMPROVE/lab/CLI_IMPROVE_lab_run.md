# kaizen.py improve lab run

[Area index and available verbs](CLI_IMPROVE_lab.md).

Asks the configured text backend to judge a contract's proposals against its lab cases, at most 50 or the given limit, optionally of one category, and stores one advisory yes or no per proposal with the strongest priority any case suggested. It never changes a proposal's status or the owner's verdict. Use after proposing variants for a contract, to get the judge's view before the owner decides.

Usage: `kaizen.py improve lab run [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--input_json` | flag | strict UTF-8 JSON file for structured input (no public inline JSON) |
| `--limit` | flag | how many lab cases to judge against; 50 when omitted |
| `contract` | required field | the task contract (the signature) this work serves |
| `category` | optional field | judge only against lab cases carrying this category |
| `limit` | optional field | how many lab cases to judge against; the same cap as --limit, never both |

Example: `kaizen.py improve lab run --input_json request.json --output_json`
