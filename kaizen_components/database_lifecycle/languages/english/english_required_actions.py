# kaizen-language-pack {"kind":"language_pack","language":"english","schema_version":1,"role":"messages"}
"""English required actions owned by kaizen_components/database_lifecycle."""

PACK = {
    'runtime.database_lifecycle.required_action.declared_object_shape_engine': 'a declared object has a '
                                                                               'shape this engine did not '
                                                                               'declare; repair or migrate '
                                                                               'it, restamping would '
                                                                               'record a shape this database '
                                                                               'does not have',
    'runtime.database_lifecycle.required_action.repair_record_plane_integrity': 'repair the record-plane '
                                                                                'integrity failures before '
                                                                                'restamping the additive '
                                                                                'schema; the derived vector '
                                                                                'plane does not gate this stamp',
    'runtime.database_lifecycle.required_action.run_manage_database_reconcile': 'run `manage database '
                                                                                'reconcile` to initialize '
                                                                                'the DB first',
    'runtime.database_lifecycle.required_action.use_typed_session_turns': 'use typed session turns, model '
                                                                          'executions, approvals, or program '
                                                                          'checkpoints; generic agent events '
                                                                          'are not replaced',
    'runtime.database_lifecycle.required_action.version_migration_change_additive': 'this is a '
                                                                                    'version/migration '
                                                                                    'change, not additive '
                                                                                    'drift; migrate the '
                                                                                    'schema instead of '
                                                                                    'restamping',
}
