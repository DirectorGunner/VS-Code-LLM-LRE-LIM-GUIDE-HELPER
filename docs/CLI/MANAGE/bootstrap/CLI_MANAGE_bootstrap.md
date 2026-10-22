# kaizen.py manage bootstrap

The instruction-file projection. `sync` records docs/BOOTSTRAP.md as one immutable generation of template sections, each naming the outputs it renders into: a plan by default, applied with --apply on the reported confirm_plan hash or on an owner Scope answer that carries the plan's kaizen-selection block. `render` writes the newest generation's sections, the newest doctrine generation's rule text and the progressive disclosure list into AGENTS.md and CLAUDE.md, fail-closed in both directions. `check` is the drift read. `search` and `return` read the sync generations.

Open a verb page for its complete command reference.

| Verb | Purpose | Open |
| --- | --- | --- |
| `search` | Finds recorded bootstrap generations by text, or lists them in order. Use when looking for the generation a render used or an earlier version of docs/BOOTSTRAP.md. | [CLI_MANAGE_bootstrap_search.md](CLI_MANAGE_bootstrap_search.md) |
| `return` | Returns one recorded bootstrap generation by id with its template sections and the outputs each renders into. Use when inspecting what a bootstrap sync recorded. | [CLI_MANAGE_bootstrap_return.md](CLI_MANAGE_bootstrap_return.md) |
| `sync` | Records docs/BOOTSTRAP.md as one immutable generation of template sections, each naming the outputs it renders into: a plan by default, applied with --apply on the plan's --confirm_plan hash or on an owner Scope answer that carries the plan's selection block. Use after docs/BOOTSTRAP.md is edited, before rendering the instruction files. | [CLI_MANAGE_bootstrap_sync.md](CLI_MANAGE_bootstrap_sync.md) |
| `render` | Writes AGENTS.md and CLAUDE.md from the newest bootstrap generation's sections, the newest doctrine generation's rule text and the progressive disclosure list, refusing with the difference named when the cited rules and the approved rules marked for every session disagree. Use after a new bootstrap or doctrine generation is recorded, to refresh the instruction files. | [CLI_MANAGE_bootstrap_render.md](CLI_MANAGE_bootstrap_render.md) |
| `check` | Checks published source documents, docs/BOOTSTRAP.md and managed outputs against their recorded generations; excludes the local AGENTS.md and CLAUDE.md files and writes nothing. Use after source or template changes to inspect drift and pending publication recovery. | [CLI_MANAGE_bootstrap_check.md](CLI_MANAGE_bootstrap_check.md) |
