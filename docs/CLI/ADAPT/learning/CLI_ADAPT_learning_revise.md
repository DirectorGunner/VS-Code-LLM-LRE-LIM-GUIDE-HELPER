# kaizen.py adapt learning revise

[Area index and available verbs](CLI_ADAPT_learning.md).

Changes a LEARNING's text, category, priority or status while its evidence stays as recorded. Use when the description of an observed model problem needs correcting or its triage changes.

Usage: `kaizen.py adapt learning revise [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--input_json` | flag | strict UTF-8 JSON file for structured input (no public inline JSON) |
| `--id` | flag | ID of the record to read or change |
| `status` | optional field | active\|superseded. Accepted values: active \| superseded. |
| `summary` | optional field | the replacement summary |
| `body` | optional field | the replacement body |
| `category` | optional field | code-error\|test-failure\|build-packaging\|tooling\|performance\|data-integrity\|ux\|behavior\|process-workflow\|doc-drift\|environment\|security\|agent-conduct\|external; behavior when omitted. Accepted values: code-error \| test-failure \| build-packaging \| tooling \| performance \| data-integrity \| ux \| behavior \| process-workflow \| doc-drift \| environment \| security \| agent-conduct \| external. |
| `priority` | optional field | low\|normal\|high\|critical: how urgent the problem is; normal when omitted. Accepted values: low \| normal \| high \| critical. |

Example: `kaizen.py adapt learning revise --id l_... --input_json request.json --output_json`
