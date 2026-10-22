# kaizen.py manage bootstrap sync

[Area index and available verbs](CLI_MANAGE_bootstrap.md).

Records docs/BOOTSTRAP.md as one immutable generation of template sections, each naming the outputs it renders into: a plan by default, applied with --apply on the plan's --confirm_plan hash or on an owner Scope answer that carries the plan's selection block. Use after docs/BOOTSTRAP.md is edited, before rendering the instruction files.

Usage: `kaizen.py manage bootstrap sync [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--apply` | flag | record the planned generation and refresh the outputs; takes --confirm_plan or --input_json authorization, one of the two |
| `--confirm_plan` | flag | the confirm_plan hash the plan step reported; with --apply, records that exact plan on the owner's direct confirmation |
| `--input_json` | flag | strict UTF-8 JSON file for structured input (no public inline JSON) |
| `authorization` | optional field | apply: a list of exactly one owner or joint Scope answer as qa_id plus content_hash, whose question or answer carries the plan's kaizen-selection block; the alternative to --confirm_plan |

Example: `kaizen.py manage bootstrap sync --output_json`
