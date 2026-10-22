# kaizen.py scope research rehash

[Area index and available verbs](CLI_SCOPE_research.md).

Restamps a research record's stored revision digests from its stored content, and those of every program pinning a restamped revision; approvals anchored at a restamped digest go stale. Use when its content_hash_verified reads false while its content is right.

Usage: `kaizen.py scope research rehash [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--id` | flag | ID of the record to read or change |

Example: `kaizen.py scope research rehash --id p_... --output_json`
