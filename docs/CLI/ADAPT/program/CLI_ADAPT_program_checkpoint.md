# kaizen.py adapt program checkpoint

[Area index and available verbs](CLI_ADAPT_program.md).

Records a program's resume note, what a returning session needs to know first, at most 8192 UTF-8 bytes, guarded by the checkpoint last seen. Use at a stopping point in a program, before a session ends or compacts, so the next session resumes correctly.

Usage: `kaizen.py adapt program checkpoint [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--input_json` | flag | strict UTF-8 JSON file for structured input (no public inline JSON) |
| `--id` | flag | ID of the record to read or change |
| `expected_checkpoint_id` | required field | the checkpoint the caller last observed, or explicit JSON null before the first one |
| `resume_context` | required field | the resume note: what a returning session needs to know first, at most 8192 UTF-8 bytes |

Example: `kaizen.py adapt program checkpoint --id prg_... --input_json request.json --output_json`
