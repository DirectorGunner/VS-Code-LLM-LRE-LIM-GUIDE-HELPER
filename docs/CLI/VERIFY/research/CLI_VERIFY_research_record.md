# kaizen.py verify research record

[Area index and available verbs](CLI_VERIFY_research.md).

Records evidence owned by an exact research-plan revision: source references or evidence files, with a summary, conclusion, findings and remedies; a revision of any other plan is refused. Use when research establishes a finding that must stay tied to the research revision it answers.

Usage: `kaizen.py verify research record [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--input_json` | flag | strict UTF-8 JSON file for structured input (no public inline JSON) |
| `research_revision_id` | required field | the exact revision of a research plan owning this evidence |
| `summary` | required field | a concise description of the recorded evidence |
| `evidence` | optional field | nonempty source references or structured research evidence; required unless evidence_paths is nonempty |
| `conclusion` | optional field | the evidence decision; EVIDENCE_RECORDED when omitted |
| `body` | optional field | supporting detail for the record |
| `findings` | optional field | the findings supported by the evidence |
| `remedies` | optional field | actions addressing the findings |
| `evidence_paths` | optional field | repository paths of the files the decision rests on, each read, hashed and recorded when the receipt is written |

Example: `kaizen.py verify research record --input_json request.json --output_json`
