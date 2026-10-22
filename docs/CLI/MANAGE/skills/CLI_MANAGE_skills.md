# kaizen.py manage skills

Skill-store lifecycle: register, rebuild, reconcile. `rebuild` plans the store's INDEX.md and never a host path. `reconcile` plans the validated skill-context snapshot of the store, reports whether every host surface holds the same link set, and applies the snapshot to the control database once the plan hash is confirmed. Editing skill source is plan-owned ADAPT work.

Open a verb page for its complete command reference.

| Verb | Purpose | Open |
| --- | --- | --- |
| `search` | Reports each store skill's validation and link state across the hosts, or the named skills only. Use when checking which skills are valid and linked. | [CLI_MANAGE_skills_search.md](CLI_MANAGE_skills_search.md) |
| `register` | Plans, or applies on the confirmed plan hash, the links that expose store skills to Codex, Claude Code or both, for one skill or all, or with action status reports the current links. Use when a skill must become available to a host. | [CLI_MANAGE_skills_register.md](CLI_MANAGE_skills_register.md) |
| `rebuild` | Plans, or applies on the confirmed plan hash, the skill store's INDEX.md for one skill or all; it never writes a host path. Use after a skill is added, renamed or removed in the store. | [CLI_MANAGE_skills_rebuild.md](CLI_MANAGE_skills_rebuild.md) |
| `reconcile` | Plans, or applies on the confirmed plan hash, the validated skill-context snapshot of the store to the control database, and reports whether every host surface holds the same link set. Use after skills change, when `verify skill check` reports the snapshot is not current. | [CLI_MANAGE_skills_reconcile.md](CLI_MANAGE_skills_reconcile.md) |
