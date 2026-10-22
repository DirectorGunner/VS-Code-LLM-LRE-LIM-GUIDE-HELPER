"""Manage family: nouns, verbs, admitted arguments, and leaf metadata."""

from kaizen_components.savmi.surface import Command
from kaizen_components.manage.rule_surface import rule_commands


# Each harness status section flag expands its count to the waiting records.
HARNESS_STATUS_SECTION_FLAGS = ("--goals", "--programs", "--programs_progressing", "--plans",
                                "--plans_progressing", "--learning", "--learned", "--gotcha", "--blockers",
                                "--allocations")


MANAGE = {
    "rules": rule_commands(),
    "definitions": rule_commands("definitions"),
    "evidence": {
        "identifier": "identifier.evidence",
        "search": Command(("--query", "--kind", "--limit")),
        "return": Command(("--id",)),
    },
    # Notes of the Manage layer plus the lifecycle of every note: `purge` deletes notes by
    # id on the owner's instruction and is the only deletion path.
    "annotation": {
        "identifier": "identifier.annotation",
        "search": Command(("--query", "--limit")),
        "return": Command(("--id",)),
        "add": Command(("--input_json",)),
        "revise": Command(("--input_json", "--id")),
        "purge": Command(("--input_json",)),
    },
    # The last rung of the lesson pipeline. `create` promotes a LEARNED and `revise` changes
    # the record, each only with the owner's explicit permission confirmed at a prompt.
    # `purge` deletes GOTCHAs by id on the owner's instruction, with their revisions and
    # session attachments, and asks for no backup: the only deletion path there is.
    "gotcha": {
        "identifier": "identifier.gotcha",
        "search": Command(("--query", "--status", "--limit")),
        "return": Command(("--id",)),
        # The new record has no existing identifier; the payload is the whole create request.
        "create": Command(("--input_json",)),
        "revise": Command(("--input_json", "--id")),
        "purge": Command(("--input_json",)),
    },
    # Database operations own no anchored row to search or return.
    "database": {
        "identifier": "identifier.default",
        "reconcile": Command(("--input_json",)),
        "purge": Command(("--input_json",)),
        "backup": Command(()),
        "restore": Command(("--input_json",)),
        "prune": Command(("--abandoned_work",)),
        "schema": Command(("--regenerate", "--check", "--projects"), effect="effect.reference",
                          example="example.reference"),
    },
    # Reconcile's probe enumerates known harnesses itself; it needs no payload or identifier.
    # The durable registry of control surfaces able to own a conversation loop: Kaizen
    # itself, Claude Code, Codex, and future harnesses. `reconcile` is the registry's
    # only writer. `status` returns the harness status: doctrine drift and a count of the
    # waiting goals, programs, plans, lessons, and blockers, each expanded by its section
    # flag. It stores nothing.
    "harness": {
        "identifier": "identifier.harness",
        "search": Command(("--query", "--limit")),
        "return": Command(("--id",)),
        "reconcile": Command(()),
        # A read that computes rather than fetches: nothing to identifier and nothing to supply.
        # Each section flag expands that section's count to its waiting records.
        "status": Command(
            HARNESS_STATUS_SECTION_FLAGS,
            effect="effect.none",
        ),
    },
    # Each project's Kaizen folder. `initialize` makes, repairs, or rebinds the selected project's Kaizen folder and is
    # the one command the project check does not gate.
    "projects": {
        "identifier": "identifier.default",
        "initialize": Command(()),
    },
    "intake": {
        "identifier": "identifier.content_store",
        "search": Command(("--query", "--status", "--limit")),
        "return": Command(("--id",)),
        "register": Command(("--input_json",)),
        "stage": Command(("--input_json",)),
        "admit": Command(("--input_json",)),
        "reconcile": Command(("--input_json",)),
    },
    # Observed third-party transcripts. `register` is the sole entry point by which a
    # transcript enters the system: nothing here discovers a file, and an unregistered
    # transcript is out of scope by design.
    # `check --by_session_id` identifies one session, so `return` would duplicate that read.
    # Session read flags use underscored names; --by_ selects a record by id.
    # Each read declares exactly its admitted flags for help; effect verbs take --input_json.
    "provider_session": {
        "identifier": "identifier.default",
        "search": Command(
            ("--query", "--status", "--provider", "--by_session_id", "--limit"),
            example="example.provider_session.search",
        ),
        "register": Command(("--input_json",), example="example.provider_session.register"),
        "group": Command(
            ("--input_json",),
            effect="effect.provider_session.group",
            example="example.provider_session.group",
        ),
        "separate": Command(
            ("--input_json",),
            effect="effect.provider_session.separate",
            example="example.provider_session.separate",
        ),
        "check": Command(
            (
                "--by_session_id", "--list_recent", "--provider", "--drift", "--total", "--in_state",
                "--timeline",
            ),
            effect="effect.none",
            example="example.provider_session.check",
        ),
        "reconcile": Command(("--input_json",), example="example.provider_session.reconcile"),
    },
    # The Kaizen-driven conversation chain. No `reconcile`: the chain is written by Kaizen's
    # own lifecycle. `verify database check` scans link integrity when its payload sets
    # `integrity` to true.
    # `check --by_session_id` identifies one session, so `return` would duplicate that read.
    # Session read flags use underscored names; --by_ selects a record by id.
    # Each read declares exactly its admitted flags for help; mutate takes --input_json.
    "kaizen_session": {
        "identifier": "identifier.default",
        "search": Command(
            ("--query", "--status", "--by_session_id", "--id", "--limit"),
            example="example.kaizen_session.search",
        ),
        "check": Command(
            ("--by_session_id", "--by_task_id", "--list_recent", "--total", "--in_state", "--timeline"),
            effect="effect.none",
            example="example.kaizen_session.check",
        ),
        "mutate": Command(("--input_json",), example="example.kaizen_session.mutate"),
    },
    # Local models in the workspace catalog, and the registry of remote model endpoints.
    # `register` writes the store its payload names. The reads, an anchored `probe`, and
    # `purge` act on endpoints.
    "model": {
        "identifier": "identifier.model",
        "search": Command(("--query", "--limit")),
        "return": Command(("--id",)),
        "register": Command(("--input_json",), effect="effect.model.register"),
        # The optional identifier narrows the probe; the example shows the unanchored form,
        # and the flag's help explains the narrower request.
        "probe": Command(
            ("--id",),
            effect="effect.model.probe",
            example="example.bare",
            identifier="identifier.none",
        ),
        "reconcile": Command(("--input_json",)),
        "purge": Command(("--id",), effect="effect.model.purge"),
    },
    # Runtime operations own no anchored row to search or return.
    "runtime": {
        "identifier": "identifier.default",
        "start": Command(("--input_json",)),
        "stop": Command(("--input_json",)),
        "reconcile": Command(("--input_json",)),
    },
    "workflow": {
        "identifier": "identifier.generative_run",
        "search": Command(("--query", "--limit")),
        "return": Command(("--id",)),
        "register": Command(("--input_json",)),
        "reconcile": Command(("--input_json",)),
    },
    # This noun has no anchored row for `return`; discovery is exposed through `search`.
    "skills": {
        "identifier": "identifier.skill",
        "search": Command(("--query", "--limit")),
        "register": Command(("--input_json",)),
        "rebuild": Command(("--input_json",)),
        "reconcile": Command(("--input_json",), effect="effect.skill.reconcile"),
    },
    # Vector operations have no anchored row for `return`; retrieval uses `search`.
    "vector": {
        "identifier": "identifier.default",
        "search": Command(("--query", "--limit")),
        "rebuild": Command(("--input_json", "--limit"), effect="effect.vector.rebuild"),
        "activate": Command(("--input_json",)),
        "reconcile": Command(()),
        # The payload names the profile. A profile id is not a record identifier.
        "prune": Command(("--input_json",)),
    },
    "graph": {
        "identifier": "identifier.node",
        "search": Command(("--repository", "--query", "--id", "--mode", "--limit", "--revision"), example="example.graph.search"),
        "return": Command(("--repository", "--id", "--revision"), example="example.graph.return"),
        "select": Command(("--repository",), effect="effect.graph.select", example="example.graph.select"),
        "rebuild": Command(("--repository",), effect="effect.graph.rebuild", example="example.graph.rebuild"),
        "reconcile": Command(("--repository",), effect="effect.graph.reconcile", example="example.graph.reconcile"),
        "wiki": Command(("--regenerate", "--check"), effect="effect.graph.wiki", example="example.graph.wiki"),
    },
    # Generated reports share one search/return path; source-item authoring has its own nouns.
    "report": {
        "identifier": "identifier.report",
        "search": Command(("--kind", "--query", "--limit")),
        "return": Command(("--id",)),
        "create": Command(("--input_json",)),
    },
    # Help assembles every page in root-to-leaf order without writing. The reference
    # writer projects the same contract and catalogue to the page tree under docs/CLI/.
    "languages": {
        "identifier": "identifier.default",
        "map": Command(("--generate",), effect="effect.language_map", example="example.language_map"),
    },
    "cli": {
        "identifier": "identifier.default",
        # Help takes everything from the leaf contract; no payload or identifier is needed.
        "help": Command((), effect="effect.none"),
        "commands": Command(("--regenerate", "--check", "--language"), effect="effect.reference", example="example.reference"),
    },
    # The instruction-file projection. `sync` records docs/BOOTSTRAP.md as one immutable
    # generation of template sections, each naming the outputs it renders into: a plan by
    # default, applied on the reported confirm_plan hash or on an owner Scope answer that
    # carries the plan's selection block. `render` writes the newest generation's sections,
    # the newest doctrine generation's rule text and the progressive disclosure list into
    # AGENTS.md and CLAUDE.md. Fail-closed in both directions (a cited rule must be
    # approved and all-tagged, and every approved all-tagged rule must be cited) so a
    # membership change surfaces as a typed denial naming the delta, never a quietly stale
    # projection. `check` compares sources, the template and managed outputs, excluding
    # the local AGENTS.md and CLAUDE.md files, whose session context may vary independently.
    # `search` and `return` read the sync generations.
    "bootstrap": {
        "identifier": "identifier.default",
        "search": Command(("--query", "--limit")),
        "return": Command(("--id",)),
        "sync": Command(("--apply", "--confirm_plan", "--input_json"), effect="effect.bootstrap.sync",
                          example="example.bare"),
        # Render and check take everything from the newest sync generation and the newest
        # doctrine generation; neither needs a payload or an identifier.
        "render": Command(()),
        "check": Command((), effect="effect.none"),
    },
    # configuration.toml is what every consumer reads, so this area does not serve values.
    # `sync` records what the file holds as one generation, `search` and `return` read
    # those generations back, which is how an operator sees what a value used to be, and
    # `prune` deletes every configuration generation but the newest.
    "configuration": {
        "identifier": "identifier.configuration",
        "search": Command(("--query", "--limit")),
        "return": Command(("--id",)),
        "sync": Command(()),
        "prune": Command(()),
    },
    "profile": {
        "identifier": "identifier.default",
        "search": Command(("--query", "--limit")),
        "return": Command(("--id",)),
        "create": Command(("--input_json",)),
        "revise": Command(("--input_json",)),
        "select": Command(("--input_json",)),
    },
    "fleet": {
        "identifier": "identifier.node",
        "search": Command(("--query", "--limit")),
        "return": Command(("--id",)),
        "register": Command(("--input_json",)),
        "reconcile": Command(("--input_json",)),
    },
    # Windows have no record to return; each window is already named by its verb's flag,
    # so a search verb would duplicate the available-window declaration.
    # Each window's example shows the flag that names it.
    # Window requests take neither a payload nor a record identifier.
    # Windows, not records. Each verb opens exactly one window, named by a required flag:
    # `monitor` a progress window over a campaign root or the model monitor window, `explorer` a read-only database window.
    "gui": {
        "identifier": "identifier.default",
        # Each window takes its naming boolean plus any root that window reads.
        "monitor": Command(
            ("--reprose", "--model", "--campaign-root"),
            effect="effect.gui.monitor",
            example="example.gui.monitor",
        ),
        "explorer": Command(("--database",), effect="effect.gui.explorer", example="example.gui.explorer"),
    },
    # Campaigns, not records. Exactly one action flag selects what happens; `--campaign`
    # selects foreground work, a detached launch, or a nonmutating launch preview.
    "engines": {
        "identifier": "identifier.default",
        # One action flag per invocation plus that action's companions. No payload, no identifier.
        "reprose": Command(
            (
                "--create_campaign", "--input_dir", "--shards", "--mode", "--rename_campaign", "--delete_campaign",
                "--list_campaigns", "--search_campaigns", "--limit", "--campaign", "--provider", "--workers",
                "--background", "--controllers", "--max_files", "--dry_run", "--recover_launches", "--shutdown", "--stop",
                "--list_templates", "--validate_templates", "--explain_content", "--preview_templates",
                "--activate_templates", "--rel", "--baseline_report", "--preview_sha256", "--catalog_sha256",
            ),
            effect="effect.engine.reprose",
            example="example.engine",
        ),
    },
}
