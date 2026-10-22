# kaizen-language-pack {"kind":"language_pack","language":"english","schema_version":1,"role":"messages"}
"""English help, diagnostic and recovery sentences for kaizen_components/session_import."""

PACK = {
'runtime.manage.session_intake.identity.controls': 'supply a transcript with a control-free provider '
                                                    'identity',
 'runtime.manage.session_intake.move.action': 'inspect the identified campaign evidence conflict before '
                                              'retrying relocation',
 'runtime.manage.session_intake.move.apply_boolean': '{apply} must be a boolean',
 'runtime.manage.session_intake.move.columns': 'source and target columns differ',
 'runtime.manage.session_intake.move.compaction': 'optional compaction reference resolution changed',
 'runtime.manage.session_intake.move.copy': 'copied evidence differs',
 'runtime.manage.session_intake.move.identity': 'source identity exists in both storage planes',
 'runtime.manage.session_intake.move.membership': 'membership has missing or duplicate source/group',
 'runtime.manage.session_intake.move.outside': 'unselected evidence references moving parent',
 'runtime.manage.session_intake.move.preview_changed': 'preview changed; obtain a fresh preview',
 'runtime.manage.session_intake.move.preview_required': '{apply} requires the {preview_digest} returned by '
                                                        'a current preview',
 'runtime.manage.session_intake.move.reference': 'evidence reference crosses or leaves selected closure',
 'runtime.manage.session_intake.move.registered': 'relocation requires registered campaign membership',
 'runtime.manage.session_intake.move.set_changed': 'move set differs from preview',
 'runtime.manage.session_intake.path.action': 'select an absolute JSONL transcript in the matching '
                                              'provider session directories or a source beneath a declared '
                                              'root',
 'runtime.manage.session_intake.path.provider_state': 'provider state is restricted to its transcript '
                                                      'directories',
 'runtime.manage.session_intake.path.relative': 'relative source paths are not admitted',
 'runtime.manage.session_intake.path.required': 'an absolute source path is required',
 'runtime.manage.session_intake.path.resolve': 'source or provider home cannot be resolved',
 'runtime.manage.session_intake.prefix.changed': 'the already-imported bytes changed, so an imported fact '
                                                 'would be overwritten; investigate before importing',
 'runtime.manage.session_intake.prefix.shrank': 'the transcript is shorter than its verified prefix, so it '
                                                'was rewritten rather than appended to; investigate before '
                                                'importing',
 'runtime.manage.session_intake.schema.action': 'inspect the provider import schema dependencies; repair '
                                                'only an approved affected object',
 'runtime.manage.session_intake.schema.campaign_columns': 'extra campaign columns',
 'runtime.manage.session_intake.schema.version': 'schema_version row missing or incompatible',
 'runtime.manage.session_intake.source.kind': 'select a provider transcript or workflow journal, not a '
                                              'history or response log',
 'runtime.manage.session_intake.storage.action': 'resolve duplicate source identity across ordinary and '
                                                 'campaign storage before retrying',
 'runtime.manage.session_intake.storage.columns': 'provider storage columns differ',
 'runtime.manage.session_intake.storage.native': 'native identity exists in multiple source rows',
 'runtime.manage.session_intake.storage.repair': 'repair the declared campaign evidence columns before '
                                                 'reading this source',
 'runtime.manage.session_intake.storage.row_id': 'source row ID exists in both storage areas',
 'runtime.manage.session_intake.transcript.unreadable': 'restore the transcript or re-register it at its '
                                                        'current path',
 'runtime.manage.session_intake.value.action': 'inspect the source field and supply a transcript with a '
                                               'supported value',
 'runtime.manage.session_intake.value.finite': 'non-finite number',
 'runtime.manage.session_intake.value.integer': 'integer outside SQLite range',
 'runtime.manage.session_intake.value.scalar': 'non-scalar column value',
 'runtime.manage.session_intake.value.unicode': 'invalid Unicode',
'runtime.manage.session.audit_unavailable': 'restore database access; the failed import could not be '
                                             'recorded',
 'runtime.manage.session.group_apply_boolean': 'apply must be a boolean',
 'runtime.manage.session.group_id_required': 'group_id must name an existing campaign run',
 'runtime.manage.session.group_member_assigned': 'member already belongs to another run',
 'runtime.manage.session.group_member_duplicate': 'duplicate member',
 'runtime.manage.session.group_member_missing': 'member transcript is not registered',
 'runtime.manage.session.group_member_object': 'member must be an object',
 'runtime.manage.session.group_members_bounded': 'members must be a nonempty bounded list',
 'runtime.manage.session.group_metadata_changed': 'existing run metadata differs',
 'runtime.manage.session.group_path_absolute': 'campaign_path must be an absolute source identity',
 'runtime.manage.session.group_prefix_changed': 'member prefix changed',
 'runtime.manage.session.group_prefix_invalid': 'invalid member provider or verified prefix',
 'runtime.manage.session.group_recovery': 'correct the campaign run evidence or member prefix; preview the '
                                          'corrected grouping before applying',
 'runtime.manage.session.group_source_identity': 'imported source identity does not resolve',
 'runtime.manage.session.group_text_invalid': 'missing or invalid text',
 'runtime.manage.session.group_unknown': 'campaign group is unknown',
 'runtime.manage.session.identity_changed': 'restore the registered transcript; register a different '
                                            'session at its own path',
 'runtime.manage.session.identity_missing': 'wait for a complete identity-bearing transcript record, then '
                                            'retry',
 'runtime.manage.session.import_internal_failure': 'inspect the importer or database failure before '
                                                   'retrying; the import transaction rolled back',
 'runtime.manage.session.import_source_refusal': 'inspect the transcript and resolve the reported source '
                                                 'refusal',
 'runtime.manage.session.provider_mismatch': 'this transcript reads as {detected}; register it with '
                                             '{flag_provider} {detected_2} or name a different file',
 'runtime.manage.session.provider_session_missing': 'register the transcript first; reconcile reads only '
                                                    'what register already recorded',
 'runtime.manage.session.provider_unknown': 'name one of {value} with {flag_provider}',
 'runtime.manage.session.recent_limit': 'provide a positive integer recent-session limit',
 'runtime.manage.session.reconcile_target': 'name one session in by_session_id, or sweep every registered '
                                            'session with all set true; naming both, or neither, selects '
                                            'nothing',
 'runtime.manage.session.search_limit': 'provide a positive integer result limit',
 'runtime.manage.session.source_conflict': 'resolve duplicate source identity across ordinary and campaign '
                                           'storage before reconciling',
 'runtime.manage.session.source_path_required': 'name the transcript file in source_path, as an absolute '
                                                'path'
}
