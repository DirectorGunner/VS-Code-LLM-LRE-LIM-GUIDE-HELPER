# kaizen-language-pack {"kind":"language_pack","language":"english","schema_version":1,"role":"messages"}
"""English help, diagnostic and recovery sentences for kaizen_components/db_recovery."""

PACK = {
'core.manage.restore_display.bytes': 'the installed bytes are not the bytes that were verified',
 'core.manage.restore_display.cutover': 'the cutover could not be undone: {code}',
 'core.manage.restore_display.integrity': 'SQLite integrity_check did not return ok',
 'core.manage.restore_display.invalid': 'the restored database failed validation',
 'core.manage.restore_display.missing': 'no database is at the path the restore installed it to',
 'core.manage.restore_display.no_rescue': '{reason}; no rescue copy was available to restore',
 'core.manage.restore_display.rescue_failed': '{reason}; restoring the rescue copy failed with {code}',
 'core.manage.restore_display.rescue_invalid': '{reason}; the restored rescue copy failed validation',
 'core.manage.restore_display.schema': 'the restored control schema is {classification}',
 'core.manage.restore_display.specification.action': 'restore from a complete verified specification '
                                                     'backup and retain conflicting destination bytes',
 'core.manage.restore_display.specification.changed': 'specification changed before installation',
 'core.manage.restore_display.specification.cleanup_failed': 'owned cleanup did not remove its directory',
 'core.manage.restore_display.specification.cleanup_outside': 'cleanup path is outside its owned root',
 'core.manage.restore_display.specification.cleanup_reparse': 'cleanup path contains a reparse entry',
 'core.manage.restore_display.specification.installed': 'installed specification differs',
'core.manage.restore.apply.blocked': 'clear every blocker above, then re-plan and confirm the new hash',
 'core.manage.restore.apply.confirmation': 'run `{command_restore}` with {field_action} {choice_plan} '
                                           'first and pass its plan_sha256 back as {field_confirm_plan}',
 'core.manage.restore.apply.no_rescue': 'a control database exists at the target and no rollback copy of '
                                        'it could be taken, so this restore would be one-way. Clear the '
                                        'fault the rescue reports and re-plan, or set '
                                        '{field_accept_missing_rescue}=true in the {flag_input_json} '
                                        'payload to replace the live database knowing there is nothing to '
                                        'roll back to',
 'core.manage.restore.apply.rolled_back': 'the pre-restore database is back in place and validated; '
                                          'investigate the preserved artefacts before attempting another '
                                          'restore from this backup',
 'core.manage.restore.apply.staging_invalid': 'the staged copy of the backup is not what the plan '
                                              'verified; the target database is untouched. Re-plan and '
                                              'investigate the backup before retrying',
 'core.manage.restore.apply.stale': 'something changed since the plan was taken; rerun `{command_restore}` '
                                    'with {field_action} {choice_plan}, read it, and confirm the hash it '
                                    'reports now',
 'core.manage.restore.backup_root.backup_first': 'run `{command_backup}` and restore from the directory it '
                                                 'reports',
 'core.manage.restore.backup_root.escape': 'restore only from a directory inside the workspace backup root',
 'core.manage.restore.backup_root.missing': 'list the backup root and name a directory that exists',
 'core.manage.restore.backup_root.reparse': 'name the real backup directory; a link can be re-aimed '
                                            'between plan and apply',
 'core.manage.restore.backup_root.required': 'name the backup directory to restore from',
 'core.manage.restore.backup_root.root_absent': 'this workspace has no backup root; take a backup first',
 'core.manage.restore.backup_root.root_itself': 'name one backup directory inside the backup root, not the '
                                                'root itself',
 'core.manage.restore.planning.control_absent': 'the manifest lists no control database',
 'core.manage.restore.planning.manifest_control': 'restore from a backup whose manifest names its control '
                                                  'database',
 'core.manage.restore.rescue.terminal': 'stop automated recovery here. Every artefact above is preserved '
                                        'exactly as it was left; copy the whole set aside before any '
                                        'further attempt, then restore by hand from the rescue snapshot or '
                                        'from another backup',
 'core.manage.restore.staging.directory': 'create the workspace data directory, or restore into the right '
                                          'root',
 'core.manage.restore.staging.swap_failed': 'close every process holding this database and rerun '
                                            '`{command_restore}` with {field_action} {choice_plan}; a '
                                            'failed swap is never retried automatically',
 'core.manage.restore.staging.swap_rolled_back': 'close every process holding this database and rerun '
                                                 '`{command_restore}` with {field_action} {choice_plan}; a '
                                                 'failed swap is never retried automatically',
 'core.manage.restore.staging.target_reparse': 'the target is a link and could be re-aimed between plan '
                                               'and apply; restore onto the real database path',
 'core.manage.restore.staging.unwind_failed': 'the original is intact under the retired name; move it back '
                                              'by hand once nothing holds the target, and delete nothing '
                                              'until you have',
 'core.manage.restore.verification.manifest_changed': 'the manifest does not match its own hash; preserve '
                                                      'this backup as evidence and restore from another '
                                                      'one',
 'core.manage.restore.verification.manifest_missing': 'restore only from a directory `{command_backup}` '
                                                      'produced',
 'core.manage.restore.verification.manifest_parse': 'restore from a backup whose manifest parses',
 'core.manage.restore.verification.manifest_shape': 'restore only from a hash-manifested backup carrying a '
                                                    'files inventory; a backup without one cannot be '
                                                    'verified',
 'core.manage.restore.verification.manifest_unhashed': 'a manifest with no detached hash cannot be '
                                                       'trusted; use a backup taken by the current engine',
 'core.manage.restore.verification.schema_newer': 'this backup was written by a newer engine; upgrade the '
                                                  'engine before restoring, and never downgrade a database '
                                                  'by restoring it into an older one',
'runtime.manage.database.restore_action': 'restore action must be plan or apply',
 'runtime.manage.database.restore_sequence': 'resubmit with action plan, then apply with the plan hash'
}
