# kaizen.py manage bootstrap render

[Area index and available verbs](CLI_MANAGE_bootstrap.md).

Writes AGENTS.md and CLAUDE.md from the newest bootstrap generation's sections, the newest doctrine generation's rule text and the progressive disclosure list, refusing with the difference named when the cited rules and the approved rules marked for every session disagree. Use after a new bootstrap or doctrine generation is recorded, to refresh the instruction files.

Usage: `kaizen.py manage bootstrap render [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |

Example: `kaizen.py manage bootstrap render --output_json`
