# kaizen.py adapt source search

[Area index and available verbs](CLI_ADAPT_source.md).

Finds source units in an exact source package. Under development: every invocation answers DENIED_UNDER_DEVELOPMENT, so find source records with `scope source search` meanwhile.

Usage: `kaizen.py adapt source search [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |

Example: `kaizen.py adapt source search --output_json`
