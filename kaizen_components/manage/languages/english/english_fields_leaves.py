# kaizen-language-pack {"kind":"language_pack","language":"english","schema_version":1,"role":"messages"}
"""English leaf-specific payload descriptions for kaizen_components/manage."""

PACK = {'input.manage.annotation.purge.annotation_ids': 'the notes to delete, as a nonempty list of ids',
 'input.manage.database.reconcile.repair_empty_planning': 'true explicitly removes surplus required columns that block inserts in empty planning tables; refuses if related planning records exist; default false',
 'input.manage.bootstrap.sync.authorization': 'apply: a list of exactly one owner or joint Scope answer as '
                                              'qa_id plus content_hash, whose question or answer carries '
                                              "the plan's kaizen-selection block; the alternative to "
                                              '--confirm_plan',
 'input.manage.database.purge.action': 'plan|apply. plan reads targets and returns a saved plan; apply '
                                       'takes that saved plan whole with confirm_plan equal to its '
                                       'plan_sha256',
 'input.manage.database.purge.confirm_plan': 'apply: the plan_sha256 of the saved plan being applied',
 'input.manage.database.purge.targets': 'plan: a list of objects with table and record_ids naming the '
                                        'ordinary root records to purge',
 'input.manage.database.restore.accept_missing_rescue': 'apply: true to proceed when no rescue snapshot of '
                                                        'the current database can be taken',
 'input.manage.database.restore.action': 'plan|apply; plan when omitted',
 'input.manage.database.restore.backup_dir': 'the backup directory to restore from',
 'input.manage.database.restore.confirm_plan': 'apply: the plan hash the plan step reported',
 'input.manage.database.restore.reason': 'why the restore is being run',
 'input.manage.fleet.reconcile.action': 'reconcile, sweep, or status; reconcile when omitted',
 'input.manage.fleet.reconcile.hub_remote': 'git remote to fetch from during a reconcile; the '
                                            "environment's remote when omitted",
 'input.manage.fleet.reconcile.skew_margin_s': 'seconds of clock skew sweep allows before judging a '
                                               'heartbeat stale',
 'input.manage.fleet.reconcile.stale_after_s': 'seconds without a heartbeat before sweep treats a node as '
                                               'stale',
 'input.manage.fleet.reconcile.summary': 'why the reconcile is being run; a reference line is recorded '
                                         'when omitted',
 'input.manage.fleet.register.capabilities': 'a JSON object describing what this node can run',
 'input.manage.fleet.register.role': 'coordinator, worker, hub, or model-server: what this node is in the '
                                     'fleet',
 'input.manage.fleet.register.summary': 'why the node is being registered; a reference line is recorded '
                                        'when omitted',
 'input.manage.fleet.register.tailnet_name': "display name for this node; the machine's own display name "
                                             'when omitted',
 'input.manage.gotcha.create.body': 'detail beyond the summary',
 'input.manage.gotcha.create.fix_plan_id': 'the plan that carries the fix, when one exists',
 'input.manage.gotcha.create.learned_id': 'the LEARNED the GOTCHA is promoted from',
 'input.manage.gotcha.create.summary': 'the pitfall in one paragraph',
 'input.manage.gotcha.create.title': 'one-line GOTCHA name',
 'input.manage.gotcha.purge.gotcha_ids': 'the GOTCHAs to delete with their revisions and session '
                                         'attachments, as a nonempty list of ids',
 'input.manage.intake.admit.from_store_id': 'registered youtube-ingest/v1 store containing the exact '
                                            'package',
 'input.manage.intake.admit.generation': 'positive integer source package generation',
 'input.manage.intake.admit.object_key': 'exact source package key',
 'input.manage.intake.admit.to_store_id': 'registered youtube-digest/v1 destination at db/digest.db',
 'input.manage.intake.admit.verification_id': 'VERIFIED_ACCEPTABLE source-conformance receipt with no '
                                              'findings, bound to candidate, package hash and destination',
 'input.manage.intake.reconcile.store_id': 'registered store whose package bindings, hashes and assets are '
                                           'checked',
 'input.manage.intake.register.lineage_store_id': 'the store this one derives from',
 'input.manage.intake.register.location': 'portable store location; the YouTube ingest store is '
                                          'db/ingest.db and the YouTube digest store is db/digest.db',
 'input.manage.intake.register.publication_posture': 'published|unpublished; unpublished when omitted, and '
                                                     'only a vector store publishes',
 'input.manage.intake.register.role': 'ingest|digest|skill_digest|vector',
 'input.manage.intake.register.schema_contract': 'store schema contract; YouTube ingest: '
                                                 'youtube-ingest/v1; YouTube digest: youtube-digest/v1',
 'input.manage.intake.register.scope_kind': 'project|corpus|skill_root',
 'input.manage.intake.register.scope_name': "the scope's name",
 'input.manage.intake.stage.object_key': 'package key; defaults to youtube/<video_id>/<track>/<language>',
 'input.manage.intake.stage.path': 'transcript JSON beneath '
                                   'generation/transcriptor/YT_transcripts/<channel>/<video>/',
 'input.manage.intake.stage.source_id': "source-lock record assessing this video's exact URL or transcript "
                                        'path',
 'input.manage.intake.stage.store_id': 'registered youtube-ingest/v1 store at db/ingest.db',
 'input.manage.kaizen_session.mutate.by_session_id': 'the session whose owner-settable columns change',
 'input.manage.kaizen_session.mutate.change_rating': 'poor|acceptable|excellent, or clear to remove the '
                                                     'rating',
 'input.manage.kaizen_session.mutate.change_state': 'closed|canceled; the session states a command may set',
 'input.manage.model.reconcile.action': 'check|relink|delete; check when omitted',
 'input.manage.model.register.action': 'relink|check|delete; relink when omitted',
 'input.manage.model.register.base_url': 'remote endpoint: its OpenAI-compatible base url, https, or http '
                                         'on loopback or the tailnet. Naming any endpoint field registers '
                                         'an endpoint instead of relinking a local model',
 'input.manage.model.register.lanes': 'remote endpoint: the lanes it serves, a nonempty list drawn from '
                                      'embed, text, judge, and rerank',
 'input.manage.model.register.model': 'remote endpoint: the model it serves',
 'input.manage.model.register.node_id': 'remote endpoint: the fleet node that advertises it',
 'input.manage.model.register.priority': 'remote endpoint: its failover order, a nonnegative integer, '
                                         'lower first; 100 when omitted',
 'input.manage.model.register.summary': 'remote endpoint: why it is registered; a line naming its url and '
                                        'lanes when omitted',
 'input.manage.provider_session.group.apply': 'boolean; false or omitted previews without writes, true '
                                              'applies the group atomically',
 'input.manage.provider_session.group.campaign_path': 'absolute campaign path; restarts belong to the same '
                                                      'campaign; no campaign files are read or changed',
 'input.manage.provider_session.group.evidence_ref': 'evidence identifying this campaign and its '
                                                     'transcript membership',
 'input.manage.provider_session.group.members': 'array of objects with provider, native_session_id, '
                                                'verified_prefix_bytes, and verified_prefix_sha256; each '
                                                'names an already imported transcript and its verified '
                                                'prefix',
 'input.manage.provider_session.group.title': 'display title for the logical campaign session',
 'input.manage.provider_session.reconcile.all': 'true to import the appended tail of every registered '
                                                'session; exclusive with by_session_id',
 'input.manage.provider_session.reconcile.by_session_id': 'one registered session whose appended tail is '
                                                          'imported; exclusive with all',
 'input.manage.provider_session.reconcile.provider': 'claude|codex; limits the sweep to one provider plane',
 'input.manage.provider_session.register.group_id': 'existing logical campaign group to associate this '
                                                    'transcript with',
 'input.manage.provider_session.register.provider': 'claude|codex; the provider plane the transcript '
                                                    'belongs to',
 'input.manage.provider_session.register.source_path': 'absolute path of the transcript file to register',
 'input.manage.provider_session.separate.apply': 'boolean; false or omitted previews, true relocates '
                                                 'registered campaign sources and their complete evidence',
 'input.manage.provider_session.separate.preview_digest': 'digest returned by a current preview; required '
                                                          'when apply is true',
 'input.manage.report.create.kind': 'task, ledger, learning, evidence, lab_case, source, anti_pattern, '
                                    'weekly, monthly, yearly or topic; topic requires query',
 'input.manage.skills.reconcile.action': 'plan|apply; plan when omitted',
 'input.manage.skills.reconcile.host': 'codex|claude|both, or a list of them; the hosts whose skill '
                                       'surfaces the snapshot records; both when omitted',
 'input.manage.vector.activate.dev_root': 'the folder holding the shared Python environment, inside '
                                          'DEVROOT; DEVROOT when omitted, and refused while DEVROOT is '
                                          'undeclared',
 'input.manage.vector.activate.reranker_revision': 'the reranker model revision; the configured one when '
                                                   'omitted',
 'input.manage.vector.activate.workspace_root': 'the workspace whose store is activated',
 'input.manage.vector.prune.profile_id': 'the profile whose embedding and status rows are removed, as the '
                                         "build block of `manage vector search` or a denial's "
                                         'known_profiles names it; the active profile is refused',
 'input.manage.vector.rebuild.batch_size': 'source chunks embedded per batch, from 1 to 64; 16 when '
                                           'omitted; whole files embed individually',
 'input.manage.vector.rebuild.confirm_projection': 'the projection confirmation the previous pass reported',
 'input.manage.vector.rebuild.dev_root': 'the folder holding the shared Python environment, inside '
                                         'DEVROOT; DEVROOT when omitted, and refused while DEVROOT is '
                                         'undeclared',
 'input.manage.vector.rebuild.lease_token': 'the build lease token the previous pass reported',
 'input.manage.vector.rebuild.max_files': 'optional positive file selection limit; omit for the full '
                                          'scope; equivalent to --limit, never supply both',
 'input.manage.vector.rebuild.model_revision': 'the embedding model revision; the configured one when '
                                               'omitted',
 'input.manage.vector.rebuild.path': 'a path prefix that bounds the pass',
 'input.manage.vector.rebuild.workspace_root': 'the workspace vectorized',
 'input.manage.workflow.register.body': 'longer notes stored with the artifact',
 'input.manage.workflow.register.summary': 'what the graph produces; a reference line is recorded when '
                                           'omitted',
 'input.manage.workflow.register.task_id': 'the task this graph belongs to'}
