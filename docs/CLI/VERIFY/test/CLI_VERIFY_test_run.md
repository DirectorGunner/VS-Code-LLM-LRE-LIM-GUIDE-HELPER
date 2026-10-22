# kaizen.py verify test run

[Area index and available verbs](CLI_VERIFY_test.md).

Runs one test target, a lane, which runs the lane's fast modules, the target verbose, which runs every verbose module of both lanes, a registry identity, a declared subject or tests.<module>, records each module's seconds, and answers OK or FAILED with the exit code and the tail of the runner's output. With targets it resolves several targets before any runs, runs each as one target runs, and answers each one's result, OK only when every target passed. Use after changing code, to run the tests that cover it.

Usage: `kaizen.py verify test run [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--input_json` | flag | strict UTF-8 JSON file for structured input (no public inline JSON) |
| `--limit` | flag | most characters of the runner's output kept in output_tail; 4000 when omitted |
| `target` | optional field | a lane, verbose, registry identity, declared subject, or tests.<module>; refused together with targets |
| `targets` | optional field | several targets of the forms target takes, as a list, run in one call, each with its own result; refused together with target |

Example: `kaizen.py verify test run --input_json request.json --output_json`
