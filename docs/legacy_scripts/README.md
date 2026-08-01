# Legacy Prompt Builder Scripts

**Retired. Not for use.**

These were among the very first scripts developed while working out the idea of what Agent Kaizen would become. At the time the working assumption was that the way to get reliable output from a language model was to build the prompt carefully — interview the operator, record the answers, assemble a paste-ready block, and verify that the required safety and quality clauses were present before handing it over.

That assumption no longer holds here. Prompt building is entirely unnecessary in this repository today. Deterministic harnessing and skills are the standard for controlling AI-generated output.

That will remain the right shape until models carry more deterministic controls in their own internals.

## Why they are still here

They record how the problem was understood before the harness existed, and the interview-then-verify structure is the direct ancestor of how tasks are shaped now. Nothing in the running system imports them.

One live test still loads `skill_package_prompt_builder.py` — `tests/test_aux.py` pins a regression where the script read external skill files at module top level and crashed on a fresh clone without the skills junction. That guard is worth keeping; the script must stay importable for it.

## Layout

The folder is flat. Each builder sits beside its own support module and a package holding its workflow steps. Only `skill_package_prompt_builder.log` still matches its builder's name; `generate_prompt_for_new_script.log` and `parallax_image_panel_prompting.log` are retained under the pre-rename names the scripts wrote them with.

```text
script_prompt_builder.py          script_prompt_base.py          script_prompt_workflow/
skill_package_prompt_builder.py   skill_package_prompt_base.py   skill_package_workflow/
parallax_prompt_builder.py        parallax_prompt_support.py     parallax_prompt_workflow/
```

To run one, from the repository root:

```powershell
python ./docs/legacy_scripts/script_prompt_builder.py
```

## How they behaved

Recorded because it explains the artifacts left in this folder, not as instructions to follow.

- **Sibling log:** each script wrote a `.log` beside itself with the same base name, holding current settings and a compact run history.
- **Prompts were never logged:** the generated text was printed and optionally copied, but only the answers were stored — the same answers reproduce the same prompt, and `last` reprinted the previous one.
- **Clipboard first, terminal always:** the prompt was copied when the platform supported it and always printed between clear markers.
- **Sessions:** a Continue / New choice recorded a short root hash so separate projects stayed distinct and prior answers returned as editable defaults.
- **Optional LLM assist:** an opt-out copy-paste loop that worked with any model and no API key. Suggestions became editable defaults, so the final prompt was still assembled deterministically.
- **Extension versus online:** some scripts asked where the prompt would run, because a prompt for an in-editor agent may reference repository files by path while one for a web chat must be self-contained.

The scripts never called an AI API, never generated code or images themselves, and depended on the standard library alone — `json-repair` was the single optional package, used only to make pasted replies easier to parse.
