# kaizen.py adapt learning create

[Area index and available verbs](CLI_ADAPT_learning.md).

Records a LEARNING: an observed AI model performance problem with its write-once evidence, such as the command that surfaced it, the exit code, an error excerpt and the reproduction steps. Use when a model, the working one included, made a mistake worth preventing; a problem in the codebase is a blocker instead.

Usage: `kaizen.py adapt learning create [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--input_json` | flag | strict UTF-8 JSON file for structured input (no public inline JSON) |
| `title` | required field | one-line LEARNING name |
| `summary` | required field | the observed AI model performance problem in one paragraph |
| `body` | required field | detail beyond the summary |
| `category` | optional field | code-error\|test-failure\|build-packaging\|tooling\|performance\|data-integrity\|ux\|behavior\|process-workflow\|doc-drift\|environment\|security\|agent-conduct\|external; behavior when omitted. Accepted values: code-error \| test-failure \| build-packaging \| tooling \| performance \| data-integrity \| ux \| behavior \| process-workflow \| doc-drift \| environment \| security \| agent-conduct \| external. |
| `priority` | optional field | low\|normal\|high\|critical: how urgent the problem is; normal when omitted. Accepted values: low \| normal \| high \| critical. |
| `surfaced_by_command` | optional field | the command whose run surfaced the problem; write-once evidence |
| `exit_code` | optional field | that command's exit code, as an integer; write-once evidence |
| `error_excerpt` | optional field | the error text, within the configured character limit; write-once evidence |
| `repro` | optional field | the steps that reproduce the problem; write-once evidence |
| `evidence_paths` | optional field | repository paths of files holding the evidence, such as a full log, as an array; each is read, hashed and recorded; write-once evidence |

Example: `kaizen.py adapt learning create --input_json request.json --output_json`
