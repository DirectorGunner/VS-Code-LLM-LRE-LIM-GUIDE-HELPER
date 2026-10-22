# kaizen.py verify audit contract_lint

[Area index and available verbs](CLI_VERIFY_audit.md).

Checks prose, given as text or as a file, for filler, hedging and repeated sentences, and answers with the hits and their counts, or writes them to a report under work/ when there are many or --report asks. Use before recording rule, contract or design prose, to remove wording that adds nothing.

Usage: `kaizen.py verify audit contract_lint [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--input_json` | flag | strict UTF-8 JSON file for structured input (no public inline JSON) |
| `--report` | flag | write the whole answer to a report file under work/ whatever its length, and return the counts and its path |
| `body` | optional field | the prose to check |
| `path` | optional field | a file holding the prose to check, read when body is absent |

Example: `kaizen.py verify audit contract_lint --input_json request.json --output_json`
