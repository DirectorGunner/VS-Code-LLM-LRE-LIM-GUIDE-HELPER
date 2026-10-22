# kaizen.py adapt delegation prepare

Read the [area workflow and shared prerequisites](CLI_ADAPT_delegation.md) before using this command.

Saves an assignment packet for a program, plan, research record, task or chosen tasks, bound to the design specification agreed with the user and its source revisions. Use when handing bounded work to a subagent or another worker after the user's decisions are recorded and the specification is bound to the plan.

Before preparing:
Record the user's decisions through scope question ask and scope answer create. Binding sources must be answered Q&A attributed to owner or joint; model-only material is supporting evidence.
The parent organizes those decisions into a core and complete conditional files under its allocated directory in work/. The CLI checks and preserves the package.

The specification manifest is a JSON file containing:
    format: 1
    core: {path, sha256}
    sections: [{key, path, sha256, covers, load_when}]
    sources: [{id, content_hash, record_id, revision_id, role}]
    coverage: [{source_id, requirement, targets}]
Paths are relative to the manifest. Each section says what it covers and when to read it. A source names its Q&A row, matching revision/hash, and binding or supporting role. Coverage maps each binding source requirement to core or section keys.

Bind the manifest to the plan; replace the example IDs and WORK path:
    kaizen.py scope plan revise --id PLAN_ID --input_json binding.json
binding.json:
    {
      "expected_revision_id": "CURRENT_PLAN_REVISION_ID",
      "design_spec_path": "work/WORK/design.json"
    }
Use scope research revise for a research record. See scope plan revise --help or scope research revise --help for other fields.
Programs use the member revisions pinned in their program manifest. After binding a member's specification, update the program's member list to that revision when needed: kaizen.py scope program revise --help.

Write the assignment in request.json:
    {
      "title": "Storage work",
      "summary": "Implement the agreed storage changes.",
      "body": "Allowed files: ... Forbidden files: ... Required checks: ...",
      "payload_json": {"verification": {"required_checks": ["unit_tests"]}}
    }
The identifier may name a program, plan, research record, or task. To select several tasks, pass their plan or research record ID and add task_ids: ["t_...", "t_..."].
A plan/task request includes the specification core and conditional links. A program request lists member core/index links to open before each member's work.
The final assembled body, including generated text, must fit delegation.body_character_limit, configured as 81920 characters. Reduce immediate content through progressive disclosure when it is too large.
The optional verification.required_checks checklist in payload_json names checks the parent must evidence before a result can pass verify delegation check.
Preparation returns a request packet ID and preserves the selected source revisions. Next: kaizen.py adapt delegation return --help.

Usage: `kaizen.py adapt delegation prepare [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--input_json` | flag | strict UTF-8 JSON file for structured input (no public inline JSON) |
| `--id` | flag | ID of the record to read or change |
| `title` | required field | required one-line packet name |
| `summary` | required field | the packet summary |
| `body` | required field | required assignment or result text; the final stored body must fit delegation.body_character_limit |
| `task_ids` | optional field | optional nonempty subset of tasks belonging to the selected plan or research record |
| `payload_json` | optional field | optional caller metadata object; generated delegation field names are reserved |

Example: `kaizen.py adapt delegation prepare --id PROGRAM_PLAN_RESEARCH_OR_TASK_ID --input_json request.json --output_json`
