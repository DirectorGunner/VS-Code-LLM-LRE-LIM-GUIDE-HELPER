# kaizen-language-pack {"kind":"language_pack","language":"english","schema_version":1,"role":"messages"}
"""English argument tokens and descriptions for kaizen_components/manage."""

PACK = {'flag.abandoned_work': '--abandoned_work',
 'flag.abandoned_work.help': 'remove every unbound work allocation whose folder holds no file, with its row',
 'flag.activate_templates': '--activate_templates',
 'flag.activate_templates.help': 'activate the exact complete preview after controllers settle; retains '
                                 'snapshots, baseline and historical completion identities',
 'flag.activate_templates.manage.engines.reprose.help': 'activate the exact complete preview after '
                                                        'controllers settle; retains snapshots, baseline '
                                                        'and historical completion identities',
 'flag.activate_templates.manage.engines.reprose.metavar': '<campaign>',
 'flag.allocations': '--allocations',
 'flag.allocations.help': 'expand work_allocations_unbound to the initialized work folders no plan holds as id '
                          'and work path',
 'flag.apply': '--apply',
 'flag.apply.bootstrap.sync.help': 'record the planned generation and refresh the outputs; takes '
                                   '--confirm_plan or --input_json authorization, one of the two',
 'flag.apply.help': 'execute the already-approved exact application; hash also accepts recorded recovery',
 'flag.apply.manage.definitions.create.help': 'publish the exact approved selection described by '
                                              'application',
 'flag.apply.manage.definitions.edit.help': 'publish the exact approved selection described by application',
 'flag.apply.manage.definitions.hash.help': 'execute an approved application or the documented '
                                            'recovery/repair mode',
 'flag.apply.manage.definitions.sync.help': 'publish the exact approved selection described by application',
 'flag.apply.manage.rules.create.help': 'publish the exact approved selection described by application',
 'flag.apply.manage.rules.edit.help': 'publish the exact approved selection described by application',
 'flag.apply.manage.rules.hash.help': 'execute an approved application or the documented recovery/repair '
                                      'mode',
 'flag.apply.manage.rules.sync.help': 'publish the exact approved selection described by application',
 'flag.background': '--background',
 'flag.background.help': 'with --campaign, start detached controllers and return their process IDs and '
                         'logs; each child still checks shared worker admission',
 'flag.background.manage.engines.reprose.help': 'with --campaign; switch: detach and return controller '
                                                'PIDs/logs; STARTED does not mean AI readiness or '
                                                'completion',
 'flag.baseline_report': '--baseline_report',
 'flag.baseline_report.help': 'optional ownership JSONL or JSONL.GZ captured before migration; required '
                              'for a campaign without a retained catalog/baseline',
 'flag.baseline_report.manage.engines.reprose.help': 'optional ownership JSONL or JSONL.GZ captured before '
                                                     'migration; required for a campaign without a '
                                                     'retained catalog/baseline',
 'flag.baseline_report.manage.engines.reprose.metavar': '<path>',
 'flag.blockers': '--blockers',
 'flag.blockers.help': 'expand open_blockers to the open blockers as id and title',
 'flag.by_session_id': '--by_session_id',
 'flag.by_session_id.help': 'exact session id, or a comma list of at most 42',
 'flag.by_session_id.provider_session.check.help': 'exact source session or logical group id, or a comma '
                                                   'list of at most 42',
 'flag.by_session_id.provider_session.search.help': 'exact source session or logical group id to search',
 'flag.by_task_id': '--by_task_id',
 'flag.by_task_id.help': 'exact task id; returns the sessions bound to it',
 'flag.campaign': '--campaign',
 'flag.campaign-root': '--campaign-root',
 'flag.campaign-root.help': 'directory holding campaign.json, which the opened window reads',
 'flag.campaign.help': 'action: work an existing campaign.json or its directory; foreground blocks until '
                       'completion or a stop condition; --provider selects codex or claude, otherwise '
                       'detect the invoking harness',
 'flag.campaign.manage.engines.reprose.help': 'action: join an existing campaign.json or its directory; '
                                              'foreground by default; explicit --provider avoids harness '
                                              'detection',
 'flag.campaign.manage.engines.reprose.metavar': '<path>',
 'flag.case_sensitive': '--case_sensitive',
 'flag.case_sensitive.help': 'match the keyword or literal phrase with its authored letter case; default '
                             'is insensitive',
 'flag.catalog_sha256': '--catalog_sha256',
 'flag.catalog_sha256.help': 'select a retained campaign catalog for rollback; omitted selects the '
                             'repository definitions',
 'flag.catalog_sha256.manage.engines.reprose.help': 'select a retained campaign catalog for rollback; '
                                                    'omitted selects the repository definitions',
 'flag.catalog_sha256.manage.engines.reprose.metavar': '<sha256>',
 'flag.category': '--category',
 'flag.category.help': 'filter search by an exact category name, case-insensitively',
 'flag.check': '--check',
 'flag.check.help': 'check whether the reference file matches its declarations; write nothing',
 'flag.check.manage.cli.commands.help': "check the active language's pages against the declarations: "
                                        'docs/CLI/ for English, docs/CLI/languages/<language>/ otherwise; '
                                        'write nothing',
 'flag.check.manage.graph.wiki.help': "compare the pages under docs/codebase_wiki/ with the registered graph's "
                                        'rendering; write nothing',
 'flag.confirm_plan': '--confirm_plan',
 'flag.confirm_plan.help': 'the confirm_plan hash the plan step reported; with --apply, records that exact '
                           "plan on the owner's direct confirmation",
 'flag.controllers': '--controllers',
 'flag.controllers.help': 'with --campaign --background, controller process count from 1 to 64 (default '
                          '1); count times workers must fit the total cap',
 'flag.controllers.manage.engines.reprose.help': 'with --campaign --background only; 1..64, default 1; N '
                                                 'times workers must fit the total cap',
 'flag.controllers.manage.engines.reprose.metavar': '<N>',
 'flag.create_campaign': '--create_campaign',
 'flag.create_campaign.help': 'action: create a campaign with this name from --input_dir; its files go to '
                              'generation/reprose/campaigns/<campaign ID>/ and its work to work/<campaign '
                              'ID>/',
 'flag.create_campaign.manage.engines.reprose.help': 'action: 3 to 4 lowercase nouns joined by '
                                                     'underscores; requires --input_dir; creates '
                                                     'generation/reprose/campaigns/<ID>/ and work/<ID>/, '
                                                     'where the ID is <yyyyMMddHHmm>_<name>, and returns '
                                                     'that ID',
 'flag.create_campaign.manage.engines.reprose.metavar': '<campaign name>',
 'flag.database': '--database',
 'flag.database.help': 'select the database explorer window: the control database read-only, with its '
                       'catalog, rows, records, and schema, and any other SQLite or Turso file opened from '
                       'inside it',
 'flag.delete_campaign': '--delete_campaign',
 'flag.delete_campaign.help': 'action: delete the campaign files of the campaign with this ID after a '
                              'typed yes; its work folder and source documents stay',
 'flag.delete_campaign.manage.engines.reprose.help': 'action: after a typed yes on stdin, removes '
                                                     'generation/reprose/campaigns/<campaign ID>/; the work '
                                                     'folder and source documents stay; refuses while a '
                                                     'controller is live',
 'flag.delete_campaign.manage.engines.reprose.metavar': '<campaign ID>',
 'flag.document_id': '--document_id',
 'flag.document_id.help': 'qualify an item by permanent document identity; alone on return, select that '
                          'published document',
 'flag.drift': '--drift',
 'flag.drift.help': 'report where the control database and the provider transcripts disagree',
 'flag.dry_run': '--dry_run',
 'flag.dry_run.help': 'with --campaign, validate campaign/settings and preview commands; with '
                      '--recover_launches, check retained launch evidence without changes; no model calls, '
                      'processes, claims or campaign database writes',
 'flag.dry_run.manage.engines.reprose.help': 'with --campaign or --recover_launches; switch: check without '
                                             'changes; --campaign also previews --background/--controllers '
                                             'when supplied; no model calls, processes, claims or campaign '
                                             'database writes',
 'flag.explain_content': '--explain_content',
 'flag.explain_content.help': 'explain one source file under the current repository catalog; accepts a '
                              'campaign directory or campaign.json; read-only',
 'flag.explain_content.manage.engines.reprose.help': 'explain one source file under the current repository '
                                                     'catalog; accepts a campaign directory or '
                                                     'campaign.json; read-only',
 'flag.explain_content.manage.engines.reprose.metavar': '<campaign>',
 'flag.file': '--file',
 'flag.file.help': 'filter search by the stored repository-relative document path',
 'flag.goals': '--goals',
 'flag.goals.help': 'expand goals_ready to the ready goals as id and title',
 'flag.gotcha': '--gotcha',
 'flag.gotcha.help': 'expand gotcha_issues to the active GOTCHA records as id and title',
 'flag.id.kaizen_session.search.help': 'a harness id such as codex or claude; only the sessions that '
                                       'harness controlled are read',
 'flag.id.manage.graph.return.help': 'exact source graph node ID to read',
 'flag.id.manage.graph.search.help': 'exact source graph node ID to walk from; the text seed rule is not '
                                     'applied',
 'flag.in_state': '--in_state',
 'flag.in_state.help': 'filter by session state (provider_session: active|sealed; kaizen_session: '
                       'open|closed|canceled|failed)',
 'flag.input_dir': '--input_dir',
 'flag.input_dir.help': 'directory of Markdown documents to reprose; never written',
 'flag.input_dir.manage.engines.reprose.help': 'required with --create_campaign; existing readable '
                                               'Markdown source directory; never written',
 'flag.input_dir.manage.engines.reprose.metavar': '<directory>',
 'flag.kind': '--kind',
 'flag.kind.help': 'generated report kind to list; omit to search every generated kind',
 'flag.kind.manage.evidence.search.help': 'restrict retained evidence to receipt, case or run',
 'flag.kind.manage.report.search.help': 'task, ledger, learning, evidence, lab_case, source, anti_pattern, '
                                        'weekly, monthly, yearly or topic; omit for all kinds',
 'flag.language': '--language',
 'flag.language.help': 'language package for these generated CLI pages, such as english or spanish; '
                       'omitted uses cli.language_pack; does not change configuration',
 'flag.learned': '--learned',
 'flag.learned.help': 'expand learned_issues to the active LEARNED records as id and title',
 'flag.learning': '--learning',
 'flag.learning.help': 'expand learning_issues to the active LEARNING records as id and title',
 'flag.limit.engines.reprose.help': 'with --list_campaigns or --search_campaigns, most campaigns listed; '
                                    'every campaign when omitted',
 'flag.limit.manage.definitions.search.help': 'maximum matching items; default 20, accepted range 1 '
                                              'through 100',
 'flag.limit.manage.engines.reprose.help': 'with --list_campaigns or --search_campaigns; positive integer; '
                                           'omitted returns all matches',
 'flag.limit.manage.engines.reprose.metavar': '<N>',
 'flag.limit.manage.graph.search.help': 'most nodes listed; knowledge_graph.rows when omitted, never above '
                                        'knowledge_graph.rows_limit',
 'flag.limit.manage.report.search.help': 'maximum matching reports; without a query or limit, return all '
                                         'saved reports',
 'flag.limit.manage.rules.search.help': 'maximum matching items; default 20, accepted range 1 through 100',
 'flag.limit.vector.rebuild.help': 'optional positive file selection limit; omit for the full scope; '
                                   'equivalent to max_files, never supply both',
 'flag.list_campaigns': '--list_campaigns',
 'flag.list_campaigns.help': 'action: list known campaigns, a page at a time (N next, Q quit)',
 'flag.list_campaigns.manage.engines.reprose.help': 'action switch; lists known campaigns, N/Q pagination '
                                                    'on a terminal; --output_json returns without prompts',
 'flag.list_recent': '--list_recent',
 'flag.list_recent.help': 'number of most recent sessions to list, newest first',
 'flag.list_templates': '--list_templates',
 'flag.list_templates.help': 'list active template IDs, definitions, profiles and catalog identity; no '
                             'provider access',
 'flag.list_templates.manage.engines.reprose.help': 'list active template IDs, definitions, profiles and '
                                                    'catalog identity; no provider access',
 'flag.list_templates.manage.engines.reprose.metavar': '',
 'flag.max_files': '--max_files',
 'flag.max_files.help': 'with --campaign, stop each controller after this many claimed files; --workers 1 '
                        '--max_files 1 runs a small trial',
 'flag.max_files.manage.engines.reprose.help': 'with --campaign; positive integer of newly claimed files '
                                               'per controller, including failed files; omitted works '
                                               'continuously',
 'flag.max_files.manage.engines.reprose.metavar': '<N>',
 'flag.mode': '--mode',
 'flag.mode.help': "with --create_campaign, the campaign's authoring mode: file rewrites whole documents "
                   '(default), span banks per-span rewrites that survive interruption',
 'flag.mode.manage.engines.reprose.help': 'with --create_campaign; file (default) authors whole documents; '
                                          'span banks per-span work across interruptions',
 'flag.mode.manage.engines.reprose.metavar': '<file|span>',
 'flag.mode.manage.graph.search.help': 'neighbourhood (default) follows calls both ways to the configured '
                                       'depth; impact follows incoming calls, never skips hubs, and marks '
                                       'each path resolved or candidate',
 'flag.model': '--model',
 'flag.model.help': 'select the model monitor window: GPU state, the models running now, recent Kaizen '
                    'model calls, and a confirmed emergency stop',
 'flag.output_json.engines.reprose.help': 'emit one JSON document; foreground work stays silent until the '
                                          'controller ends; --background returns launch details '
                                          'immediately after startup',
 'flag.plans': '--plans',
 'flag.plans.help': 'expand plans_ready to the ready plans as id and title',
 'flag.plans_progressing': '--plans_progressing',
 'flag.plans_progressing.help': 'expand plans_progressing to the plans with work in flight as id and title',
 'flag.preview_sha256': '--preview_sha256',
 'flag.preview_sha256.help': 'digest returned by a complete preview; changed definitions, source, baseline '
                             'or campaign authority require a new preview',
 'flag.preview_sha256.manage.engines.reprose.help': 'digest returned by a complete preview; changed '
                                                    'definitions, source, baseline or campaign authority '
                                                    'require a new preview',
 'flag.preview_sha256.manage.engines.reprose.metavar': '<sha256>',
 'flag.preview_templates': '--preview_templates',
 'flag.preview_templates.help': 'compare complete campaign ownership, editable assignments and unit '
                                'grouping against its retained baseline; no claims, provider access or '
                                'campaign changes',
 'flag.preview_templates.manage.engines.reprose.help': 'compare complete campaign ownership, editable '
                                                       'assignments and unit grouping against its retained '
                                                       'baseline; no claims, provider access or campaign '
                                                       'changes',
 'flag.preview_templates.manage.engines.reprose.metavar': '<campaign>',
 'flag.programs': '--programs',
 'flag.programs.help': 'expand programs_ready to the ready programs as id and title',
 'flag.programs_progressing': '--programs_progressing',
 'flag.programs_progressing.help': 'expand programs_progressing to the programs with work in flight as id and '
                                   'title',
 'flag.projects': '--projects',
 'flag.projects.help': "run in KAIZEN only: also bring every registered project's control database to the "
                       'current schema in place and write its two schema pages, or with --check report each '
                       "project's drift and write nothing",
 'flag.provider': '--provider',
 'flag.provider.engines.reprose.help': 'with --campaign, codex or claude runner provider; omitted detects '
                                       'the invoking harness; either harness can explicitly launch either '
                                       'provider',
 'flag.provider.help': 'claude|codex; selects which provider plane the command reads or writes',
 'flag.provider.manage.engines.reprose.help': 'with --campaign; selects both AI controller and runner '
                                              'provider; omitted detects the invoking harness',
 'flag.provider.manage.engines.reprose.metavar': '<codex|claude>',
 'flag.query.kaizen_session.search.help': 'text to look for in session message text; without it, the most '
                                          'recent sessions are listed',
 'flag.query.manage.definitions.search.help': 'literal keyword or phrase; case-insensitive by default; '
                                              'omit to list eligible items up to the limit',
 'flag.query.manage.graph.search.help': 'text the seed rule resolves in order: an exact node id, a unique '
                                        'label, a unique path suffix, a unique substring, then its words '
                                        'matched in labels, names and docstrings and ranked by relevance, the '
                                        'last four among the nodes alive at the revision read; several '
                                        'matches list the candidates and walk nothing',
 'flag.query.manage.report.search.help': 'case-insensitive text in saved report metadata; omit to list '
                                         'reports, newest first',
 'flag.query.manage.rules.search.help': 'literal keyword or phrase; case-insensitive by default; omit to '
                                        'list eligible items up to the limit',
 'flag.query.provider_session.search.help': 'text to look for in imported record content; without it, the '
                                            'most recent logical sessions are listed',
 'flag.recover_launches': '--recover_launches',
 'flag.recover_launches.help': 'action: reconcile proven launch ownership without starting controllers or '
                               'spending provider usage; accepts campaign.json or its directory',
 'flag.recover_launches.manage.engines.reprose.help': 'action: reconcile proven launch records with '
                                                      'retained receipts; accepts campaign.json or its '
                                                      'directory; no model calls or work; --dry_run checks '
                                                      'without changes',
 'flag.recover_launches.manage.engines.reprose.metavar': '<path>',
 'flag.regenerate': '--regenerate',
 'flag.regenerate.help': 'regenerate the reference file from its declarations',
 'flag.regenerate.manage.cli.commands.help': "write the active language's pages and remove its stray "
                                             'files: docs/CLI/ for English, docs/CLI/languages/<language>/ '
                                             'otherwise; preserve other language trees',
 'flag.regenerate.manage.graph.wiki.help': "write every page under docs/codebase_wiki/ of the project's data root and "
                                           'remove every other file there',
 'flag.rel': '--rel',
 'flag.rel.help': 'exact source relation including the skill prefix, such as '
                  'library-api/references/encoding.md',
 'flag.rel.manage.engines.reprose.help': 'exact source relation including the skill prefix, such as '
                                         'library-api/references/encoding.md',
 'flag.rel.manage.engines.reprose.metavar': '<manifest-relative-path>',
 'flag.rename_campaign': '--rename_campaign',
 'flag.rename_campaign.help': 'action: give the campaign with this ID a new name; its ID, folders and '
                              'files stay',
 'flag.rename_campaign.manage.engines.reprose.help': 'action: two values; records a new name for the '
                                                     'campaign; its ID, folders and files stay',
 'flag.rename_campaign.manage.engines.reprose.metavar': '<campaign ID> <campaign name>',
 'flag.repository': '--repository',
 'flag.repository.help': "folder holding the doctrine sources to work on; defaults to the selected project's "
                         'Kaizen folder, which is $KAIZEN for Kaizen; machine scope uses $KAIZEN, the '
                         'current Kaizen installation',
 'flag.repository.manage.definitions.create.help': 'folder holding the doctrine sources to work on; defaults '
                                                   "to the selected project's Kaizen folder, which is "
                                                   '$KAIZEN for Kaizen',
 'flag.repository.manage.definitions.edit.help': 'folder holding the doctrine sources to work on; defaults '
                                                 "to the selected project's Kaizen folder, which is $KAIZEN "
                                                 'for Kaizen',
 'flag.repository.manage.definitions.hash.help': 'folder holding the doctrine sources to work on; defaults '
                                                 "to the selected project's Kaizen folder, which is $KAIZEN "
                                                 'for Kaizen',
 'flag.repository.manage.definitions.return.help': 'folder holding the doctrine sources to work on; defaults '
                                                   "to the selected project's Kaizen folder, which is "
                                                   '$KAIZEN for Kaizen',
 'flag.repository.manage.definitions.search.help': 'folder holding the doctrine sources to work on; defaults '
                                                   "to the selected project's Kaizen folder, which is "
                                                   '$KAIZEN for Kaizen',
 'flag.repository.manage.definitions.sync.help': 'folder holding the doctrine sources to work on; defaults '
                                                 "to the selected project's Kaizen folder, which is $KAIZEN "
                                                 'for Kaizen',
 'flag.repository.manage.graph.rebuild.help': 'folder whose graph to build or read, kept in the Kaizen '
                                              'folder of the project kaizen.py runs in; Git is optional; a '
                                              'relative path taken from the tool root; defaults to that '
                                              "project's folder; a linked worktree is its own checkout",
 'flag.repository.manage.graph.reconcile.help': 'folder whose graph to build or read, kept in the Kaizen '
                                                'folder of the project kaizen.py runs in; Git is optional; a '
                                                'relative path taken from the tool root; defaults to that '
                                                "project's folder; a linked worktree is its own checkout",
 'flag.repository.manage.graph.return.help': 'folder whose graph to build or read, kept in the Kaizen folder '
                                             'of the project kaizen.py runs in; Git is optional; a relative '
                                             "path taken from the tool root; defaults to that project's "
                                             'folder; a linked worktree is its own checkout',
 'flag.repository.manage.graph.search.help': 'folder whose graph to build or read, kept in the Kaizen folder '
                                             'of the project kaizen.py runs in; Git is optional; a relative '
                                             "path taken from the tool root; defaults to that project's "
                                             'folder; a linked worktree is its own checkout',
 'flag.repository.manage.graph.select.help': 'folder whose graph to build or read, kept in the Kaizen folder '
                                             'of the project kaizen.py runs in; Git is optional; a relative '
                                             "path taken from the tool root; defaults to that project's "
                                             'folder; a linked worktree is its own checkout',
 'flag.reprose': '--reprose',
 'flag.reprose.help': 'select the reprose progress window: campaign progress, active claims, and controls',
 'flag.revision': '--revision',
 'flag.revision.help': 'number of the stored revision to read at, from 1 to the count the snapshot '
                       'reports; the newest when omitted',
 'flag.scope': '--scope',
 'flag.scope.help': 'project (default) or machine; machine applies only to rules',
 'flag.scope.manage.definitions.create.help': 'project (default); definitions use project scope',
 'flag.scope.manage.definitions.edit.help': 'project (default); definitions use project scope',
 'flag.scope.manage.definitions.hash.help': 'project (default); definitions use project scope',
 'flag.scope.manage.definitions.return.help': 'project (default); definitions use project scope',
 'flag.scope.manage.definitions.search.help': 'project (default); definitions use project scope',
 'flag.scope.manage.definitions.sync.help': 'project (default); definitions use project scope',
 'flag.search_campaigns': '--search_campaigns',
 'flag.search_campaigns.help': 'action: list campaigns matching every given term, case-insensitively',
 'flag.search_campaigns.manage.engines.reprose.help': 'action: one quoted string; every '
                                                      'whitespace-separated term must match the campaign '
                                                      'ID, name or skill, case-insensitively',
 'flag.search_campaigns.manage.engines.reprose.metavar': '"<terms>"',
 'flag.shards': '--shards',
 'flag.shards.help': 'with --create_campaign, split the input into this many shards (shard-0..N-1 below '
                     'both campaign folders) sharing one campaign ID, each joinable by its own controller',
 'flag.shards.manage.engines.reprose.help': 'with --create_campaign; positive integer, omitted creates one '
                                            'campaign folder; split into N shards, shard-0..N-1 below both '
                                            'campaign folders, and join each separately',
 'flag.shards.manage.engines.reprose.metavar': '<N>',
 'flag.shutdown': '--shutdown',
 'flag.shutdown.help': 'action: ask every live controller on the named campaign to stop before its next '
                       'boundary; in-flight work drains, and --campaign resumes the work later',
 'flag.shutdown.manage.engines.reprose.help': 'action: drain all campaign controllers; accepts '
                                              'campaign.json or its directory; returns before draining '
                                              'ends',
 'flag.shutdown.manage.engines.reprose.metavar': '<path>',
 'flag.similar_to': '--similar_to',
 'flag.similar_to.help': 'report advisory exact/near-copy matches to one selected entity or revision; no '
                         'semantic verdict',
 'flag.state': '--state',
 'flag.state.help': 'published (default), draft, or history; exact revision IDs can select historical '
                    'content',
 'flag.status.intake.search.help': 'active|retired; keep only the stores in this state',
 'flag.status.kaizen_session.search.help': 'open|closed|canceled|failed; keep only the sessions in this '
                                           'state',
 'flag.status.provider_session.search.help': 'active|sealed; keep only the sessions in this state',
 'flag.stop': '--stop',
 'flag.stop.help': "action: terminate the named campaign's controller process trees on this machine only "
                   'after validating recorded process birth identity and live ownership; missing evidence '
                   "refuses termination. A controller's row ends, and the files its workers held return to "
                   'ready, only once descendant absence is proven; uncertain cleanup retains ownership. '
                   'Interrupted claims recover on a later join',
 'flag.stop.manage.engines.reprose.help': 'action: guarded immediate stop of campaign controller trees; '
                                          'accepts campaign.json or its directory; inspect cleanup result '
                                          'before relaunch',
 'flag.stop.manage.engines.reprose.metavar': '<path>',
 'flag.timeline': '--timeline',
 'flag.timeline.help': "with --by_session_id, reconstruct that session's record order",
 'flag.total': '--total',
 'flag.total.help': 'report counts only',
 'flag.total.provider_session.check.help': 'report logical session totals and separate transcript_totals',
 'flag.validate_templates': '--validate_templates',
 'flag.validate_templates.help': 'validate definitions and run fixtures; nonzero on failure; no campaign '
                                 'writes or provider access',
 'flag.validate_templates.manage.engines.reprose.help': 'validate definitions and run fixtures; nonzero on '
                                                        'failure; no campaign writes or provider access',
 'flag.validate_templates.manage.engines.reprose.metavar': '',
 'flag.workers': '--workers',
 'flag.workers.help': 'with --campaign, worker processes for this controller within configuration.toml '
                      'provider and total caps; omitted uses the configured default',
 'flag.workers.manage.engines.reprose.help': 'with --campaign; positive integer per controller; omitted '
                                             'uses its provider cap bounded by the total cap; the workers '
                                             'of live controllers count',
 'flag.workers.manage.engines.reprose.metavar': '<N>',
    'flag.generate': '--generate',
    'flag.generate.help': 'generate the map of every language; preserve the file on failure',
}
