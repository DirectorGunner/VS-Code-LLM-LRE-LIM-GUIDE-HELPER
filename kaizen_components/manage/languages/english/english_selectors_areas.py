# kaizen-language-pack {"kind":"language_pack","language":"english","schema_version":1,"role":"messages"}
"""English area names and descriptions for kaizen_components/manage."""

PACK = {'area.bootstrap': 'bootstrap',
 'area.cli': 'cli',
 'area.definitions': 'definitions',
 'area.engines': 'engines',
 'area.evidence': 'evidence',
 'area.fleet': 'fleet',
 'area.graph': 'graph',
 'area.gui': 'gui',
 'area.harness': 'harness',
 'area.intake': 'intake',
 'area.kaizen_session': 'kaizen_session',
 'area.manage.annotation.purpose': 'An observation made while managing that is outside the current work: '
                                   'noticed in passing, not part of the record being managed, and recorded '
                                   'for later review.',
 'area.manage.annotation.short': 'record an observation outside the current management work for later '
                                 'review',
 'area.manage.bootstrap.purpose': 'The instruction-file projection. `sync` records docs/BOOTSTRAP.md as '
                                  'one immutable generation of template sections, each naming the outputs '
                                  'it renders into: a plan by default, applied with --apply on the '
                                  'reported confirm_plan hash or on an owner Scope answer that carries the '
                                  "plan's kaizen-selection block. `render` writes the newest generation's "
                                  "sections, the newest doctrine generation's rule text and the "
                                  'progressive disclosure list into AGENTS.md and CLAUDE.md, fail-closed '
                                  'in both directions. `check` is the drift read. `search` and `return` '
                                  'read the sync generations.',
 'area.manage.bootstrap.short': 'sync the docs/BOOTSTRAP.md template and project it with the published '
                                'rules into AGENTS.md and CLAUDE.md',
 'area.manage.cli.purpose': 'Manage the command interface and its generated command documentation.',
 'area.manage.cli.short': 'manage the CLI surface',
 'area.manage.configuration.purpose': 'Record what `configuration.toml` holds as generations (`sync`) and '
                                      'delete every generation but the newest (`prune`). The file stays '
                                      'the single authority; recorded generations are how an operator sees '
                                      'what a value used to be.',
 'area.manage.configuration.short': 'manage the configuration.toml settings and generations',
 'area.manage.database.purpose': 'Manage the control-database lifecycle and its generated schema '
                                 'documentation.',
 'area.manage.database.short': 'manage the control-database lifecycle and schema reference',
 'area.manage.definitions.purpose': 'Manage definitions and their source documents through individual '
                                    'drafts. Published revisions remain authoritative while proposed '
                                    'changes develop through Scope.',
 'area.manage.definitions.short': 'Manage definitions through individual drafts and exact approved '
                                  'publication',
 'area.manage.engines.purpose': 'Create, rename, delete and run reprose campaigns over document '
                                "directories. A campaign's files live in "
                                'generation/reprose/campaigns/<campaign ID>/ and its work in work/<campaign '
                                'ID>/. Exactly one action flag selects what happens, so nothing here takes '
                                'a payload file or selects a record by ID.',
 'area.manage.engines.short': 'Kaizen engines for doing unique work',
 'area.manage.evidence.purpose': 'Read retained evidence and domain receipts without changing their '
                                 'original provenance. Kinds are receipt, case and run. Retrieval confers '
                                 'no blocker or protected-domain ownership.',
 'area.manage.evidence.short': 'Read retained evidence and domain receipts without changing their original '
                               'provenance. Kinds are receipt, case and run. Retrieval confers no blocker '
                               'or protected-domain ownership.',
 'area.manage.fleet.purpose': 'Fleet registry: register and reconcile machines. Leases, heartbeats, and '
                              'coordinator epochs stay internal. Every fleet verb runs only when the '
                              'KAIZEN_DIST_MODE environment variable is observe or active. With the default, '
                              'off, each answers DENIED_DIST_MODE_OFF.',
 'area.manage.fleet.short': 'manage the fleet registry of machines',
 'area.manage.gotcha.purpose': 'GOTCHA records, the last rung of the lesson pipeline: `create` promotes a '
                               'LEARNED, and `create` and `revise` each proceed only with the project '
                               "owner's explicit permission, confirmed at a prompt. `purge` deletes on the "
                               "owner's instruction.",
 'area.manage.gotcha.short': "create, revise, and purge GOTCHA lessons, each on the project owner's word",
 'area.manage.graph.purpose': 'The source graph of a local project folder: packages, files, classes, '
                              'functions and document sections, with parent containment and evidenced '
                              'calls. Git is optional and adds retained commit history. A plain folder or '
                              'a repository without commits can build a current-file graph.\n'
                              '\n'
                              'Current files are selected by knowledge_graph.source_policy: local '
                              '.gitignore files and explicit excluded_names/excluded_paths. Git is never '
                              'invoked to select files. Ignore rules apply to tracked and untracked files '
                              'alike; global Git exclusions and the index do not override them. Link '
                              'entries are identified but never followed.\n'
                              '\n'
                              'Every verb acts on --repository, else the folder of the project kaizen.py '
                              "runs in. Every graph is kept in that project's Kaizen folder ($KAIZEN for "
                              'Kaizen itself, else $DEVROOT/PROJECTS/Kaizen_<project folder name>): its '
                              "store at db/graph/knowledge.db for the project's own folder and at "
                              'db/graph/<checkout id>/knowledge.db for any other, its page under '
                              'graph/knowledge/<checkout id>, and its registration. select, rebuild and '
                              'reconcile also remove the store, page and staging folders of any checkout '
                              "that Kaizen folder holds without a registration, holding that checkout's "
                              'build lock, and answer them under orphans.\n'
                              '\n'
                              'select loads or builds and reports source freshness; rebuild derives '
                              'current files and available history; reconcile refreshes current files and '
                              'reconciles available commits. When Git is unavailable, stored history is '
                              'retained and labelled unverified. search walks from a seed and return reads '
                              'a node with its evidence. Stores requiring a relationship-contract update '
                              'must be reconciled before reading or restoring their page.',
 'area.manage.graph.short': "select, derive, search and return a project's knowledge graph, and generate "
                            'its codebase wiki',
 'area.manage.gui.purpose': 'Open a graphical user interface. One flag names the window to open and is '
                            'required, so nothing here takes a payload file or selects a record by ID.',
 'area.manage.gui.short': 'open a Kaizen graphical user interface',
 'area.manage.harness.purpose': 'The durable registry of control surfaces able to own a conversation loop. '
                                "`reconcile` is the registry's only writer. `status` returns the harness "
                                'status: doctrine drift, the defining documents whose bytes no longer '
                                'match the served doctrine sync, and the waiting work as counts of ready '
                                'goals, programs, and plans, active LEARNING, LEARNED, and GOTCHA records, '
                                'and open blockers, in one read that writes nothing. A section flag '
                                'expands its count to the waiting records as id and title, and the flags '
                                'combine.',
 'area.manage.harness.short': 'manage harness related data',
 'area.manage.intake.purpose': 'Register content stores, stage structured YouTube captions and frame '
                               'references, and admit verified packages with source lineage. Originals '
                               'stay in generation/transcriptor/YT_transcripts. Retry the same complete '
                               'request after an interruption. This area is being developed. Until the '
                               'feature is designed, every invocation answers DENIED_UNDER_DEVELOPMENT.',
 'area.manage.intake.short': 'preserve structured sources, asset references and admission lineage',
 'area.manage.kaizen_session.purpose': 'The Kaizen-driven conversation chain: `check` reads state, '
                                       'timelines, and counts with zero processes; `mutate` sets only the '
                                       'caller-owned states and ratings.',
 'area.manage.kaizen_session.short': 'manage the Kaizen-driven conversation chain',
 'area.manage.model.purpose': 'Local models and remote model endpoints. `register` relinks a local model '
                              'in the workspace catalog, or registers a remote endpoint with the lanes it '
                              'serves and a failover priority. `search` and `return` read endpoints, '
                              '`probe` measures local backends and endpoints, `purge` deletes an endpoint, '
                              'and `reconcile` checks the catalog. Model identity is measured by probe, '
                              'never caller-asserted.',
 'area.manage.model.short': 'manage local models and remote model endpoints',
 'area.manage.profile.purpose': 'Owner mode profiles: create, revise, select.',
 'area.manage.profile.short': 'manage owner mode profiles',
 'area.manage.projects.purpose': "Each project's Kaizen folder in DEVROOT/PROJECTS: initialize makes it from "
                                 'inside the project folder, repairs missing folders and files when run '
                                 'again, and binds a replaced project folder to the existing Kaizen folder.',
 'area.manage.projects.short': 'manage project Kaizen folders',
 'area.manage.provider_session.purpose': 'Observed third-party transcripts and logical campaign sessions. '
                                         '`register` imports a transcript, `group` moves verified '
                                         'transcripts into campaign-only evidence under one campaign '
                                         'including restarts, `separate` previews or applies relocation of '
                                         'existing campaign memberships, `check` reports logical totals, '
                                         'transcript_totals, drift, and timelines, and `reconcile` imports '
                                         'appended source bytes.',
 'area.manage.provider_session.short': 'manage observed third-party transcripts and campaign sessions',
 'area.manage.report.purpose': 'Create and retrieve generated reports over recorded work, by record kind, '
                               'period or topic.',
 'area.manage.report.short': 'create, search and return generated reports',
 'area.manage.rules.purpose': 'Manage rules and their source documents through individual drafts. '
                              'Published revisions remain authoritative while proposed changes develop '
                              'through Scope.',
 'area.manage.rules.short': 'Manage rules through individual drafts and exact approved publication',
 'area.manage.runtime.purpose': 'Lifecycle of the managed local ComfyUI runtime: start, stop and reconcile.',
 'area.manage.runtime.short': 'manage the runtime lifecycle',
 'area.manage.skills.purpose': 'Skill-store lifecycle: register, rebuild, reconcile. `rebuild` plans the '
                               "store's INDEX.md and never a host path. `reconcile` plans the validated "
                               'skill-context snapshot of the store, reports whether every host surface '
                               'holds the same link set, and applies the snapshot to the control database '
                               'once the plan hash is confirmed. Editing skill source is plan-owned ADAPT '
                               'work.',
 'area.manage.skills.short': 'manage the skill-store lifecycle',
 'area.manage.vector.purpose': 'Vector-store generations: rebuild, activate, reconcile, prune. Rebuild '
                               'writes whole-file and source-chunk vectors to searchable payloads, with '
                               'optional file selection limits. Partial coverage remains resumable; '
                               'activation requires complete compatible profiles and owner confirmation. '
                               "Prune removes one inactive profile's embedding and status rows.",
 'area.manage.vector.short': 'manage vector-store generations',
 'area.manage.workflow.purpose': 'Workflow registry: register and reconcile. Executing a workflow is '
                                 'ADAPT.',
 'area.manage.workflow.short': 'manage the workflow registry',
 'area.model': 'model',
 'area.profile': 'profile',
 'area.projects': 'projects',
 'area.provider_session': 'provider_session',
 'area.report': 'report',
 'area.rules': 'rules',
 'area.runtime': 'runtime',
 'area.skills': 'skills',
 'area.vector': 'vector',
 'area.workflow': 'workflow',
    'area.languages': 'languages',
    'area.manage.languages.purpose': 'Discover and document source language folders.',
    'area.manage.languages.short': 'generate the language map',
}
