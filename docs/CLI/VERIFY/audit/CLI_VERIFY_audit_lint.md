# kaizen.py verify audit lint

[Area index and available verbs](CLI_VERIFY_audit.md).

Checks code files against the declared bounds on file length, line length, comments, naming and paths, with --tokens the whole-file token bound, and type-checks Python files with Pyrefly. Given a path, or paths for several in one call, it answers their findings and records each checked file's lint record, its hash, time and finding count, which a run task naming that file completes on; without either it checks the whole codebase and records the run and every finding. Use after writing or refactoring code, and before completing a task that changed code files.

Usage: `kaizen.py verify audit lint [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--input_json` | flag | strict UTF-8 JSON file for structured input (no public inline JSON) |
| `--tokens` | flag | with a path to check, also check the whole-file token bound. Needs the fixed audit tokenizer; without this flag that one bound is skipped and the result says so |
| `--report` | flag | write the whole answer to a report file under work/ whatever its length, and return the counts and its path |
| `path` | optional field | one file or directory to check, answering each finding and recording each checked file's lint record, its hash, time and finding count; the whole codebase when path and paths are omitted, which records the run and every finding on it |
| `paths` | optional field | files or directories to check in one call, as a list of repository paths, answering each finding and recording each checked file's lint record; refused together with path |
| `relocations` | optional field | only with no path: each file or directory moved since the last recorded lint, as an "old=new" pair of repository paths. Passing the list, even empty, records every other file that left or appeared as a deletion or an addition |

Example: `kaizen.py verify audit lint --input_json request.json --output_json`
