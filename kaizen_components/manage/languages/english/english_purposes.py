# kaizen-language-pack {"kind":"language_pack","language":"english","schema_version":1,"role":"messages"}
"""English verb purposes for kaizen_components/manage: what each verb does and when to use it."""

PACK: dict[str, str] = {
    'help.leaf.manage.annotation.add.purpose': (
        'Records an annotation: one observation, made while managing, about a record such as a goal, plan, task or GOTCHA, or about a code file or line range, that lies outside the record being managed, kept '
        'for later review. Use when management work turns up something worth remembering that the record in hand does not cover.'
    ),
    'help.leaf.manage.annotation.purge.purpose': 'Deletes the named annotations, given as a list of ids; it is the only way a note is ever deleted. Use only when the owner asks for those notes to be removed.',
    'help.leaf.manage.annotation.return.purpose': 'Returns one annotation by id with its target, note, owning layer and code lines. Use when a search row, a report or another record names an annotation and its full note is needed.',
    'help.leaf.manage.annotation.revise.purpose': (
        'Records a corrected note that replaces an earlier annotation on the same record or file, which stays archived. Use when a recorded management observation turns out wrong or incomplete; an observation '
        'about a different record or file is a new annotation.'
    ),
    'help.leaf.manage.annotation.search.purpose': 'Finds annotations by text, or lists every one in order. Use before managing a record or a file, to see what was noticed there earlier.',
    'help.leaf.manage.bootstrap.check.purpose': (
        'Checks published source documents, docs/BOOTSTRAP.md and managed outputs against their recorded generations; excludes the local AGENTS.md and CLAUDE.md files and writes nothing. '
        'Use after source or template changes to inspect drift and pending publication recovery.'
    ),
    'help.leaf.manage.bootstrap.render.purpose': (
        "Writes AGENTS.md and CLAUDE.md from the newest bootstrap generation's sections, the newest doctrine generation's rule text and the progressive disclosure list, refusing with the difference named when "
        'the cited rules and the approved rules marked for every session disagree. Use after a new bootstrap or doctrine generation is recorded, to refresh the instruction files.'
    ),
    'help.leaf.manage.bootstrap.return.purpose': 'Returns one recorded bootstrap generation by id with its template sections and the outputs each renders into. Use when inspecting what a bootstrap sync recorded.',
    'help.leaf.manage.bootstrap.search.purpose': 'Finds recorded bootstrap generations by text, or lists them in order. Use when looking for the generation a render used or an earlier version of docs/BOOTSTRAP.md.',
    'help.leaf.manage.bootstrap.sync.purpose': (
        "Records docs/BOOTSTRAP.md as one immutable generation of template sections, each naming the outputs it renders into: a plan by default, applied with --apply on the plan's --confirm_plan hash or on an "
        "owner Scope answer that carries the plan's selection block. Use after docs/BOOTSTRAP.md is edited, before rendering the instruction files."
    ),
    'help.leaf.manage.cli.commands.purpose': (
        "Regenerates or checks the active language's generated command reference against the command declarations: docs/CLI/ for English and docs/CLI/languages/<language>/ for other languages. Use after a "
        'command, its arguments or its help text change, or to confirm the pages are current.'
    ),
    'help.leaf.manage.cli.help.purpose': 'Prints every CLI help page in hierarchy order: the root, the families, the areas and the verbs. Use when the whole command surface must be read at once, such as to search it in a terminal.',
    'help.leaf.manage.configuration.prune.purpose': 'Deletes every recorded configuration generation but the newest, with its settings. Use when the recorded history of configuration.toml is no longer needed.',
    'help.leaf.manage.configuration.return.purpose': "Returns one recorded configuration generation by id with every value it held, or, given a setting key, that key's value in every generation. Use when checking what a setting used to be.",
    'help.leaf.manage.configuration.search.purpose': 'Lists the recorded configuration generations, newest first. Use when choosing a generation to read or compare.',
    'help.leaf.manage.configuration.sync.purpose': (
        'Records what configuration.toml holds now as one new generation; the file stays the only authority. Use after editing configuration.toml, when `verify configuration check` reports the file differs '
        'from the newest generation.'
    ),
    'help.leaf.manage.database.backup.purpose': 'Creates a recoverable backup of the control database in its backups folder, with a manifest of hashes. Use when the owner asks for a backup.',
    'help.leaf.manage.database.prune.purpose': (
        'Removes recorded work allocations whose folders hold no file, deleting each row and its empty folder; folders holding any file and folders no allocation records stay. Use when `manage harness status` '
        'counts unbound work allocations that were never used.'
    ),
    'help.leaf.manage.database.purge.purpose': (
        'Plans the removal of named root records, or applies exactly that saved plan once its plan_sha256 is confirmed. Use when the owner asks for specific records to be deleted from the control '
        'database.'
    ),
    'help.leaf.manage.database.reconcile.purpose': (
        'Initializes the control database and its managed folders, or brings an existing database to the current declarations. Use on first install, after an upgrade, or when a command is refused on schema '
        'status.'
    ),
    'help.leaf.manage.database.restore.purpose': (
        'Plans a restore of the control database from a backup folder, which is the default, or applies exactly that plan once its hash is confirmed, taking a rescue snapshot of the current database first. '
        'Use when the database must return to a backed-up state.'
    ),
    'help.leaf.manage.database.schema.purpose': (
        "Regenerates or checks docs/DB_SCHEMA_KAIZEN.md against the schema declarations without changing the live database; with --projects, run from Kaizen, also brings every registered project's control "
        'database to the current schema and writes its schema pages. Use after a schema declaration changes.'
    ),
    'help.leaf.manage.definitions.create.purpose': "Saves one definition's exact authored content as a draft for review through Scope, or with --apply publishes approved item and document revisions. Use when adding a term to a definitions document.",
    'help.leaf.manage.definitions.edit.purpose': (
        'Saves a field-preserving revision of a definition, or a number, order or move mapping, as a draft for review through Scope, or with --apply publishes the approved selection. Use when a published '
        "definition's wording, number or position must change."
    ),
    'help.leaf.manage.definitions.hash.purpose': (
        'Checks the authored, revision, lineage and published-file hashes of definitions without writing; with --apply, runs an approved application or the recovery and repair modes. Use when a definitions '
        'document may have drifted from its published revisions.'
    ),
    'help.leaf.manage.definitions.return.purpose': (
        "Returns one saved definition revision's exact text, hashes, lineage and metadata, by entity, revision or display id, or a document's published revision with --document_id. Use when the exact authored "
        'text of a definition is needed, such as before editing it.'
    ),
    'help.leaf.manage.definitions.search.purpose': 'Finds published definitions by keyword, phrase, id, file or category, or drafts and history with --state. Use when looking up what a term means in this project or locating a definition to change.',
    'help.leaf.manage.definitions.sync.purpose': (
        'Preserves a supplied definitions file and drafts each of its items separately for review through Scope, or with --apply rebuilds the documents from approved items. Use when a definitions document was '
        'edited outside the CLI or is imported for the first time.'
    ),
    'help.leaf.manage.engines.reprose.purpose': (
        'Reproses and conforms documentation for use by inference models: technical manuals become skill reference '
        'material, and documentation becomes more appropriate for model consumption once retrieval and graph '
        'relationships choose which file a model loads into context. Creates, renames, deletes, lists, searches and '
        'runs reprose campaigns, whose Codex or Claude Code workers under an AI controller rewrite a folder of '
        'Markdown documents and conform it into a skill whose folder and file names say what each file holds, and '
        'shuts down, stops and recovers their launches and previews and activates their content templates. Use to '
        'reprose or conform documentation, or to control a running campaign.'
    ),
    'help.leaf.manage.evidence.return.purpose': 'Returns one retained evidence receipt, case or run by its id, with its original provenance unchanged. Use when a record cites evidence by id and its content is needed.',
    'help.leaf.manage.evidence.search.purpose': 'Lists retained evidence newest first, receipts, cases and runs, optionally of one kind or matching text. Use when looking for the evidence behind a check, a review or an investigation.',
    'help.leaf.manage.fleet.reconcile.purpose': (
        "Fetches the hub's fleet records and reconciles them into this machine's, or with action sweep judges which nodes went stale by heartbeat age, or with action status reports the fleet's state without "
        'writing. Use after the hub changes or when a machine stops answering.'
    ),
    'help.leaf.manage.fleet.register.purpose': 'Registers this machine as a fleet node with its role, display name and capabilities. Use when a machine joins the fleet as a coordinator, worker, hub or model-server.',
    'help.leaf.manage.fleet.return.purpose': "Returns one fleet node from the roster by node id. Use when a node's role, capabilities or last heartbeat is needed.",
    'help.leaf.manage.fleet.search.purpose': "Lists the fleet's node roster, or the nodes matching text. Use when finding a node id or checking which machines are registered.",
    'help.leaf.manage.gotcha.create.purpose': (
        'Promotes a LEARNED lesson to a GOTCHA with a title, summary, body and optional fix plan, only after the owner confirms permission at a prompt. Use when the owner decides a validated lesson must guard '
        'future work.'
    ),
    'help.leaf.manage.gotcha.purge.purpose': 'Deletes the named GOTCHAs with their revisions and session attachments, without a backup. Use only when the owner asks for those GOTCHAs to be removed.',
    'help.leaf.manage.gotcha.return.purpose': 'Returns one GOTCHA by id with its lesson and status. Use when a search row or a report names a GOTCHA and its full text is needed.',
    'help.leaf.manage.gotcha.revise.purpose': "Changes a GOTCHA's status, summary, body or fix plan, only after the owner confirms permission at a prompt. Use when the owner resolves, supersedes or rewords a GOTCHA.",
    'help.leaf.manage.gotcha.search.purpose': 'Finds GOTCHAs by text or exact state, or lists every one in order. Use when reviewing the lessons that guard work or finding one to revise.',
    'help.leaf.manage.graph.rebuild.purpose': (
        'Builds the source graph of a project folder from its current files, and its Git history when available: packages, files, classes, functions and document sections, with containment and evidenced '
        'calls, verifying the new store before it replaces the old one. Use when a graph is missing, refused as mismatched, or must be built again from scratch.'
    ),
    'help.leaf.manage.graph.reconcile.purpose': (
        "Refreshes a project folder's stored source graph: re-extracts the current files and, with Git, adds the commits missing from the configured window. Use after code changes, when `manage graph select` "
        'or `manage graph search` reports the graph is stale.'
    ),
    'help.leaf.manage.graph.return.purpose': (
        'Reads one source graph node by id at the newest or a given revision: its text, calls with their evidence, unresolved call sites, and freshness against the source tree. Use when inspecting a function, '
        'class or file that `manage graph search` found.'
    ),
    'help.leaf.manage.graph.search.purpose': (
        'Walks the source graph from a seed node, following calls both ways in neighbourhood mode or incoming calls in impact mode, and lists the nodes and edges with every limit and omission. Use when '
        'exploring how code connects or what a change could affect.'
    ),
    'help.leaf.manage.graph.select.purpose': (
        "Opens the selected checkout's source graph, loading its registered store or building it, and reports its identity, coverage, freshness and the reconcile command that refreshes it. Use before `manage "
        'graph search` or `manage graph return` in a project, to load its graph.'
    ),
    'help.leaf.manage.graph.wiki.purpose': (
        "Regenerates or checks the codebase wiki: one page per folder that holds code, from the selected checkout's registered source graph, under docs/codebase_wiki/ of the project's data root, "
        'routing from a root page down the folder tree. Use after `manage graph reconcile` to give readers a map of the code, or to confirm the pages are current.'
    ),
    'help.leaf.manage.gui.explorer.purpose': 'Opens the database explorer window on the control database, read-only, with its catalog, rows, records and schema. Use when the owner asks to browse records in a window.',
    'help.leaf.manage.gui.monitor.purpose': (
        "Opens a monitor window: with --reprose, a campaign's progress, active claims and controls; with --model, the GPU state, running models, recent model calls and an emergency stop. Use when the owner "
        'asks to watch a campaign or the local models.'
    ),
    'help.leaf.manage.harness.reconcile.purpose': (
        "Probes every known control surface able to own a conversation loop, such as Kaizen, Claude Code and Codex, and records its measured facts; it is the harness registry's only writer. Use after "
        'installing or updating a harness.'
    ),
    'help.leaf.manage.harness.return.purpose': "Returns one registered harness by id with its measured facts. Use when a harness's recorded version or capabilities are needed.",
    'help.leaf.manage.harness.search.purpose': 'Finds registered harnesses by text, or lists them in order. Use when looking up which harnesses are registered.',
    'help.leaf.manage.harness.status.purpose': (
        'Reports doctrine drift, the defining documents whose bytes no longer match the served doctrine, the language pack files whose texts fall back to English or to their canonical names and the keys no '
        'pack file declares, and the waiting work as counts of ready goals, programs and plans, active lessons and open blockers, in '
        "one read that writes no record; a section flag lists that section's records. Use at session start and whenever deciding what to work on next."
    ),
    'help.leaf.manage.intake.admit.purpose': (
        'Admits an exact source package into a digest store after an acceptable source-conformance receipt, persisting structured units and admission lineage while preserving original asset paths. Under '
        'development: every invocation answers DENIED_UNDER_DEVELOPMENT.'
    ),
    'help.leaf.manage.intake.reconcile.purpose': (
        'Compares registered package bindings with stored content and current source assets and returns the drift and pending request identities. Under development: every invocation answers '
        'DENIED_UNDER_DEVELOPMENT.'
    ),
    'help.leaf.manage.intake.register.purpose': (
        'Registers a content store: YouTube ingest uses youtube-ingest/v1 at db/ingest.db and digest uses youtube-digest/v1 at db/digest.db. Under development: every invocation answers '
        'DENIED_UNDER_DEVELOPMENT.'
    ),
    'help.leaf.manage.intake.return.purpose': 'Returns one registered content store. Under development: every invocation answers DENIED_UNDER_DEVELOPMENT.',
    'help.leaf.manage.intake.search.purpose': 'Finds registered content stores. Under development: every invocation answers DENIED_UNDER_DEVELOPMENT.',
    'help.leaf.manage.intake.stage.purpose': (
        'Imports exact caption units and optional frame references from one YouTube video folder into structured storage and returns the package identity and hashes for later selection and verification. Under '
        'development: every invocation answers DENIED_UNDER_DEVELOPMENT.'
    ),
    'help.leaf.manage.kaizen_session.check.purpose': (
        "Reads Kaizen-driven conversation sessions without starting a process: one or more by id, those bound to a task, the most recent, counts only, or one session's timeline, optionally by state. Use when "
        "reviewing a session's state, records or order."
    ),
    'help.leaf.manage.kaizen_session.mutate.purpose': 'Sets the owner-settable columns of one Kaizen session: its state to closed or canceled, or its rating. Use when the owner closes, cancels or rates a session.',
    'help.leaf.manage.kaizen_session.search.purpose': 'Finds Kaizen sessions whose message text matches, newest first, or lists the most recent, optionally by state or harness. Use when looking for the session in which something was said or done.',
    'help.leaf.manage.languages.map.purpose': (
        "Generates the maintenance index of every language folder from the packs' language metadata: docs/LANGUAGE_MAP.md for English and docs/languages/<language>/LANGUAGE_MAP.md for every other language "
        'with a pack. Use after adding, moving or splitting a language pack.'
    ),
    'help.leaf.manage.model.probe.purpose': (
        "Probes model availability and saves each endpoint's health and advertised models: one endpoint with --id, or else the configured local backends, loading weights where required, and every enabled "
        'endpoint. Use after registering an endpoint or when a model lane fails.'
    ),
    'help.leaf.manage.model.purge.purpose': 'Deletes one registered remote model endpoint by id. Use when an endpoint is retired.',
    'help.leaf.manage.model.reconcile.purpose': "Checks the workspace's local model catalog, or with action relink or delete changes one local model's entry. Use when local model files moved or a model call cannot find its weights.",
    'help.leaf.manage.model.register.purpose': (
        'Relinks a local model in the workspace catalog, or, given endpoint fields, registers a remote OpenAI-compatible endpoint with the lanes it serves and a failover priority. Use when adding a model '
        'source.'
    ),
    'help.leaf.manage.model.return.purpose': "Returns one registered model endpoint by id with its lanes, model, priority, health and last probe. Use when checking an endpoint's configuration or health.",
    'help.leaf.manage.model.search.purpose': 'Lists the registered model endpoints, or those matching text. Use when finding an endpoint id or reviewing which endpoints serve each lane.',
    'help.leaf.manage.profile.create.purpose': (
        "Runs the body's action on owner mode profiles: set saves a profile's permission mode, write roots under the data root, never db/, and summary, while list and show read profiles; `manage profile "
        'revise` and `manage profile select` do the same. Use when the owner defines a new mode profile.'
    ),
    'help.leaf.manage.profile.return.purpose': 'Returns one owner mode profile by name with its permission mode, write roots and summary. Use when checking what a profile allows.',
    'help.leaf.manage.profile.revise.purpose': (
        "Runs the body's action on owner mode profiles: set changes a profile's permission mode, write roots under the data root, never db/, or summary, while list and show read profiles; `manage profile "
        'create` and `manage profile select` do the same. Use when the owner changes an existing profile.'
    ),
    'help.leaf.manage.profile.search.purpose': 'Lists the owner mode profiles with their permission modes and write roots, or those matching text. Use when choosing or reviewing profiles.',
    'help.leaf.manage.profile.select.purpose': (
        "Runs the body's action on owner mode profiles: list them, show one, or set one, exactly as `manage profile create` and `manage profile revise` do. Use when reading or setting the profile the owner "
        'names.'
    ),
    'help.leaf.manage.projects.initialize.purpose': (
        "Run from inside a project folder in DEVROOT: makes or repairs the project's Kaizen folder in DEVROOT/PROJECTS with its folders, basic Claude Code and Codex settings, a VS Code workspace and Windows launcher, seeded documents and a new "
        'control database, registers it, and binds a replaced project folder to the existing Kaizen folder. Use when starting Kaizen on a project, after its Kaizen folder lost parts, or when a command is '
        'refused because the project folder was replaced.'
    ),
    'help.leaf.manage.provider_session.check.purpose': (
        "Reports imported provider transcripts and logical campaign sessions: one or more by id, the most recent, totals, drift between the control database and the transcripts, or one session's timeline. Use "
        'when reviewing what a Claude Code or Codex session recorded.'
    ),
    'help.leaf.manage.provider_session.group.purpose': (
        'Previews, or with apply true writes in one transaction, a logical campaign session that groups already imported transcripts, restarts included, under one campaign as campaign-only evidence. Use when '
        "several transcripts belong to one campaign's run."
    ),
    'help.leaf.manage.provider_session.reconcile.purpose': 'Imports the bytes appended to one registered transcript, or to every registered one, optionally of one provider. Use after a registered session continued, to bring its record up to date.',
    'help.leaf.manage.provider_session.register.purpose': 'Imports one Claude Code or Codex transcript file, the only way a transcript enters the records, optionally into an existing campaign group. Use when a provider session must be kept as evidence.',
    'help.leaf.manage.provider_session.search.purpose': 'Finds imported provider sessions whose records contain text, or lists the most recent logical sessions, optionally by state or provider. Use when looking for the session in which something happened.',
    'help.leaf.manage.provider_session.separate.purpose': (
        "Previews, or with apply true and the preview's digest applies, the relocation of existing campaign memberships into separate campaign evidence. Use when campaign transcripts recorded as ordinary "
        'sessions must move into campaign-only evidence.'
    ),
    'help.leaf.manage.report.create.purpose': (
        'Generates a report from recorded work, an inventory of tasks, the ledger, lessons, evidence, lab cases, sources or anti-patterns, a weekly, monthly or yearly period, or a topic, and saves its path '
        'and hash. Use when the owner asks for a summary of recorded work.'
    ),
    'help.leaf.manage.report.return.purpose': "Returns one saved report's id, kind, scope, path, summary and hash; its content is in the file at that path. Use when a report is cited by id.",
    'help.leaf.manage.report.search.purpose': "Finds saved reports by kind or text, newest first, with each report's id, path, summary and hash, without generating one. Use before creating a report, to find an existing one.",
    'help.leaf.manage.rules.create.purpose': "Saves one rule's exact authored content as a draft for review through Scope, or with --apply publishes approved item and document revisions. Use when adding a rule to a rules document.",
    'help.leaf.manage.rules.edit.purpose': (
        "Saves a field-preserving revision of a rule, or a number, order or move mapping, as a draft for review through Scope, or with --apply publishes the approved selection. Use when a published rule's "
        'wording, number or position must change.'
    ),
    'help.leaf.manage.rules.hash.purpose': (
        'Checks the authored, revision, lineage and published-file hashes of rules without writing; with --apply, runs an approved application or the recovery and repair modes. Use when a rules document may '
        'have drifted from its published revisions.'
    ),
    'help.leaf.manage.rules.return.purpose': (
        "Returns one saved rule revision's exact text, hashes, lineage and metadata, by entity, revision or display id, or a document's published revision with --document_id. Use when the exact text of a rule "
        'is needed, such as before editing or citing it.'
    ),
    'help.leaf.manage.rules.search.purpose': 'Finds published rules by keyword, phrase, id, file or category, or drafts and history with --state. Use when checking which rules govern a change or locating a rule to edit.',
    'help.leaf.manage.rules.sync.purpose': (
        'Preserves a supplied rules file and drafts each of its items separately for review through Scope, or with --apply rebuilds the documents from approved items. Use when a rules document was edited '
        'outside the CLI or is imported for the first time.'
    ),
    'help.leaf.manage.runtime.reconcile.purpose': "Reports the managed local ComfyUI runtime's installation, process and whether its loopback endpoint answers, changing nothing. Use before running a ComfyUI workflow, or when a generation call fails.",
    'help.leaf.manage.runtime.start.purpose': (
        'Starts the managed local ComfyUI runtime as one detached loopback process, records its process id and log, and waits up to the timeout for it to answer; a runtime already running is refused. Use '
        'before running a ComfyUI workflow when the runtime is not up.'
    ),
    'help.leaf.manage.runtime.stop.purpose': "Stops the managed local ComfyUI runtime and reports it stopped only once its process is gone. Use when generation work is finished and the runtime's memory should be freed.",
    'help.leaf.manage.skills.rebuild.purpose': "Plans, or applies on the confirmed plan hash, the skill store's INDEX.md for one skill or all; it never writes a host path. Use after a skill is added, renamed or removed in the store.",
    'help.leaf.manage.skills.reconcile.purpose': (
        'Plans, or applies on the confirmed plan hash, the validated skill-context snapshot of the store to the control database, and reports whether every host surface holds the same link set. Use after '
        'skills change, when `verify skill check` reports the snapshot is not current.'
    ),
    'help.leaf.manage.skills.register.purpose': (
        'Plans, or applies on the confirmed plan hash, the links that expose store skills to Codex, Claude Code or both, for one skill or all, or with action status reports the current links. Use when a skill '
        'must become available to a host.'
    ),
    'help.leaf.manage.skills.search.purpose': "Reports each store skill's validation and link state across the hosts, or the named skills only. Use when checking which skills are valid and linked.",
    'help.leaf.manage.vector.activate.purpose': 'Probes and activates one exact reranker model revision for code-vector search, the configured revision when none is named. Use after installing a new reranker revision.',
    'help.leaf.manage.vector.prune.purpose': "Removes one inactive vector profile's embedding and status rows; the active profile is refused. Use when a superseded embedding profile's vectors are no longer needed.",
    'help.leaf.manage.vector.rebuild.purpose': (
        "Embeds the project's files as whole-file and source-chunk vectors into searchable payloads, optionally bounded by a path prefix or a file limit, resuming partial coverage. Use after code changes, "
        'when `manage vector search` reports missing or stale coverage.'
    ),
    'help.leaf.manage.vector.reconcile.purpose': (
        'Converges the vector shard onto the control inventory: drops payloads and status rows of files that left it, adds missing status rows, and clears a stale build interrupt marker. Use when `manage '
        'vector search` reports drift between the shard and the inventory.'
    ),
    'help.leaf.manage.vector.search.purpose': (
        "Reports the code-vector store's build, profile and capacity state with its warnings, or the rows matching text; it does not search code. Use when checking vector coverage before relying on "
        'code-vector search.'
    ),
    'help.leaf.manage.workflow.reconcile.purpose': 'Probes the ComfyUI endpoint and validates every registered workflow graph against its live node inventory, reporting each graph the server refuses. Use after updating ComfyUI or its custom nodes.',
    'help.leaf.manage.workflow.register.purpose': 'Registers a ComfyUI prompt graph JSON file as a hashed workflow artifact after proving it parses, optionally tied to a task. Use when a new image or media workflow should become runnable.',
    'help.leaf.manage.workflow.return.purpose': 'Returns one registered workflow by id with its path, hash and notes. Use when inspecting a workflow before running it.',
    'help.leaf.manage.workflow.search.purpose': 'Lists the registered workflows, or those matching text. Use when finding a workflow id to run or inspect.',
}
