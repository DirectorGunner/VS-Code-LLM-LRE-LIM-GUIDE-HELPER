# kaizen-language-pack {"kind":"language_pack","language":"english","schema_version":1,"role":"messages"}
"""English command effect descriptions for kaizen_components/manage."""

PACK = {'effect.bootstrap.sync': 'plan the sync of docs/BOOTSTRAP.md and report its sections, outputs and '
                          'confirm_plan; --apply with --confirm_plan, or with --input_json naming one '
                          'owner Scope answer, records the generation and then refreshes the outputs',
 'effect.engine.reprose': 'create, rename, delete, list, search, join, shut down, or stop reprose '
                          "campaigns; writes stay inside the named campaign's folders "
                          'generation/reprose/campaigns/<campaign ID>/ and work/<campaign ID>/, the campaign '
                          'registry, and the machine lane-budget file',
 'effect.graph.rebuild': "derive the selected folder's current-file graph, refresh available Git history "
                         'or retain stored history when unavailable, and publish the verified store, '
                         'registration, page and chooser; a failed live step restores earlier artifacts or '
                         'names recovery copies left',
 'effect.graph.reconcile': 're-extract current files; re-extract retained and newly available commits when '
                           'Git is available, otherwise preserve stored history; replace the selected '
                           "folder's store, registration and page through the verified publication path",
 'effect.graph.select': "load the selected checkout's registered graph, or build, register and render it "
                        'when none exists, and rewrite the chooser page under graph/knowledge in the '
                        'project data root; a registered graph is not rebuilt, and a missing or mismatched '
                        'page is rendered again from the verified store and registered',
 'effect.graph.wiki': "check the codebase wiki against the selected checkout's registered graph without writing, or "
                      "regenerate its pages under docs/codebase_wiki/ in the project data root and remove every "
                      'other file there; no action displays help',
 'effect.gui.explorer': 'open the database explorer window on the control database; no record is written',
 'effect.gui.monitor': 'open the monitor window; no record is written',
 'effect.model.probe': 'with `--id`, probe that endpoint; otherwise load every configured local backend, '
                       'weights included, and report its probe, then probe every enabled endpoint; each '
                       "probed endpoint's row stores its health, its probe time, the model ids it lists at "
                       '<base_url>/models, null when it does not answer the list, and whether the '
                       'registered model is among them, and its answer carries the same',
 'effect.model.purge': "delete the selected endpoint's row from the endpoint registry; nothing else is "
                       'written',
 'effect.model.register': 'with any endpoint field, add a remote endpoint row to the endpoint registry; '
                          "otherwise check, relink, or delete one local model in the workspace's persisted "
                          'provider-target snapshot',
 'effect.provider_session.group': 'preview a campaign group; apply=true records membership and relocates '
                                  'its full evidence atomically',
 'effect.provider_session.separate': 'preview registered campaign evidence relocation; apply=true and the '
                                     'current preview_digest move it atomically to campaign-only tables',
 'effect.reference': 'Check the reference without writing, or regenerate only its file; no action displays '
                     'help',
 'effect.rules.create': 'Save one item draft; --apply publishes existing approved item/document selections',
 'effect.rules.edit': 'Save item or placement revisions; --apply publishes existing approved selections',
 'effect.rules.hash': 'Check exact hashes; --apply executes an approved selection or resumes/restores a '
                      'publication',
 'effect.rules.sync': 'Preserve supplied originals and create individual item drafts; --apply publishes '
                      'approved selections',
 'effect.skill.reconcile': 'action plan computes the skill-context snapshot plan from the skill store and '
                           'writes nothing; action apply, with the plan hash confirmed, writes a new '
                           'current snapshot and its change events to the control database, keeping the '
                           'previous snapshot as not current, and writes nothing when the current snapshot '
                           'already matches',
 'effect.vector.rebuild': 'embed eligible whole files and source chunks into the searchable shard '
                          'payloads; optional file selection limits bound a pass, while batches remain '
                          'resource-bounded; partial coverage remains resumable and cannot authorize '
                          'activation; complete candidate coverage requires owner-confirmed activation',
    'effect.language_map': 'Generate the map only with the generation flag; otherwise display help.',
}
