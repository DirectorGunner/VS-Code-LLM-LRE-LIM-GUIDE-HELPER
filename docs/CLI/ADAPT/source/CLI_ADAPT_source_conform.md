# kaizen.py adapt source conform

[Area index and available verbs](CLI_ADAPT_source.md).

Retrieves a bounded selection of caption or frame units from an exact source package generation, with their exact identities, source text and declared timings; a temporal match establishes no semantic support. Under development: every invocation answers DENIED_UNDER_DEVELOPMENT, so read source records with `scope source search` and `scope source return` meanwhile.

Usage: `kaizen.py adapt source conform [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |

Example: `kaizen.py adapt source conform --output_json`
