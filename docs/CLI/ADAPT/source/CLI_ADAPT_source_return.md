# kaizen.py adapt source return

[Area index and available verbs](CLI_ADAPT_source.md).

Returns one source unit from an exact source package. Under development: every invocation answers DENIED_UNDER_DEVELOPMENT, so read source records with `scope source return` meanwhile.

Usage: `kaizen.py adapt source return [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |

Example: `kaizen.py adapt source return --output_json`
