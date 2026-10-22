# kaizen-language-pack {"kind":"language_pack","language":"english","schema_version":1,"role":"messages"}
"""Operational runtime guidance owned by manage."""

PACK = {'operation.manage.configuration.record_unknown': 'resubmit with a generation id from '
                                                  '`{command_manage_configuration_search}` or a setting key '
                                                  'declared in configuration.toml',
 'operation.manage.harness.empty': 'the registry is empty; run `kaizen.py {command_manage_harness_reconcile}` to '
                                   'probe and record the known harnesses',
 'operation.manage.harness.id_required': 'pass {flag_id} with a harness id, e.g. {flag_id} codex',
 'operation.manage.harness.unknown': 'pass a registered harness id, or run `kaizen.py '
                                     '{command_manage_harness_reconcile}` first',
 'operation.manage.report.filter_kind': '{field} filters the {_FILTERED_KIND} kind only',
 'operation.manage.report.kind': 'use one of: {value}',
 'operation.manage.report.kind_filter': 'select a generated report kind or omit {flag_kind} to list all generated '
                                        'reports',
 'operation.manage.report.record_unknown': 'select a generated report ID from {command_manage_report_search}',
 'operation.manage.report.speculation': 'develop hypotheses and proposed changes through '
                                        '{command_improve_retrospective_create}',
 'operation.manage.report.topic_query': 'pass query for a topic report'}
