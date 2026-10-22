# kaizen-language-pack {"kind":"language_pack","language":"english","schema_version":1,"role":"messages"}
"""English database diagnostics and recovery messages for kaizen_components/database_lifecycle."""

PACK = {'core.manage.database.backup_collision': 'prune existing backups for this timestamp and rerun '
                                          '`{backup_command}`',
 'core.manage.database.classification': 'inspect with `{check_command}`; do not write until the live '
                                        'schema can be classified',
 'core.manage.database.connect_retry': 'standby for user or retry later; do not rewrite schema',
 'core.manage.database.create_deliberately': 'run `{reconcile_command}` to create a database here '
                                             'deliberately; if a database existed at this path, treat its '
                                             'absence as a fault and confirm the workspace root and volume '
                                             'before creating an empty replacement',
 'core.manage.database.divergent': 'a declared object has a divergent live shape; inspect with '
                                   '`{check_command}`, then repair or migrate it before writing',
 'core.manage.database.fence': 'this session is owned by another node/epoch; attach and bump the epoch '
                               'through cross-machine steer before mutating it, a stale owner is '
                               'split-brain control',
 'core.manage.database.journal_held': 'a rollback journal beside this database must be rolled back before '
                                      'anything can read it, and another process is holding the database '
                                      'open; stop every process that has it open, then rerun',
 'core.manage.database.journal_unrecovered': 'a rollback journal beside this database could not be rolled '
                                             'back; copy the database and its -journal aside together, as '
                                             'a pair, before anything else opens them',
 'core.manage.database.lineage_unknown': 'use an empty database or a database stamped with the v1 identity',
 'core.manage.database.lineage_unsupported': 'do not restamp or mutate this database; supply the exact '
                                             'supported lineage',
 'core.manage.database.missing': 'run `{reconcile_command}` to apply the missing declared schema objects '
                                 'before writing',
 'core.manage.database.read_absent': 'run `kaizen.py {reconcile_command}` to create a database here '
                                     'deliberately. If a database existed at this path, treat its absence '
                                     'as a fault and confirm the workspace root and volume before creating '
                                     'an empty replacement',
 'core.manage.database.read_missing': 'run `kaizen.py {reconcile_command}` to apply the missing declared '
                                      'schema objects, then retry the read',
 'core.manage.database.read_retry': 'standby for user or retry later; do not rewrite schema',
 'core.manage.database.readable': 'confirm the existing control database is readable; do not create or '
                                  'rewrite it',
 'core.manage.database.retired_shape': 'this database predates the planning shape, so rebuild it from the '
                                       'durable sources rather than migrating in place',
 'core.manage.database.snapshot_absent': 'there is nothing to back up at this path; confirm the workspace '
                                         'root and volume before creating a database here with '
                                         '`{reconcile_command}`',
 'core.manage.database.snapshot_fault': 'resolve the read fault on the source database and rerun '
                                        '`{backup_command}`',
 'core.manage.database.specification_copy': 'specification backup copy did not verify',
 'core.manage.database.specification_restore': "restore the specification's pinned bytes before backing up",
 'core.manage.database.status': 'inspect with `{check_command}`; run `{reconcile_command}` only after '
                                'reviewing any required migration',
 'core.manage.database.status_reason': 'schema_version row missing or incompatible'}
