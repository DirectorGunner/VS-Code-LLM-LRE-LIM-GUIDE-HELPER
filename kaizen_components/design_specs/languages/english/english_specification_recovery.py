# kaizen-language-pack {"kind":"language_pack","language":"english","schema_version":1,"role":"messages"}
"""English specification recovery instructions for kaizen_components/design_specs."""

PACK = {'core.scope.specification.integrity': 'inspect the registered design specification and restore its exact '
                                       'managed bytes; do not substitute a newer specification',
 'core.scope.specification.invalid': 'correct the design specification manifest and its declared files, '
                                     'then retry',
 'core.scope.specification.missing': 'establish the agreed design and bind its manifest with '
                                     '{command_plan} or {command_research}',
 'core.scope.specification.recovery': 'run {command_reconcile} and inspect the design specification import '
                                      'receipt; retain files whose ownership is unproven',
 'core.scope.specification.referenced': 'retain the specification artifact while a plan revision or '
                                        'delegation references it',
 'core.scope.specification.source': 'read the cited question and record its exact current identity; '
                                    'binding sources require an answered owner or joint answer'}
