# kaizen-language-pack {"kind":"language_pack","language":"english","schema_version":1,"role":"messages"}
"""English rule and definition authoring vocabulary for kaizen_components/doctrine."""

PACK = {'rules.reason.application': '--apply requires an application with exact selected revisions and Scope '
                             'authorization',
 'rules.reason.apply_required': 'hash with input_json requires --apply; a check takes only selectors',
 'rules.reason.apply_state': '--apply selects exact application revisions and cannot also select a read '
                             'state',
 'rules.reason.archive_scope': 'instruction preservation and private archive return require rules with '
                               'machine scope and no application/read-state selectors',
 'rules.reason.design_sync': 'design HTML uses rules sync --apply with an approved document operation; '
                             'definitions accepts Markdown items',
 'rules.reason.destination': 'path and document metadata must identify the destination',
 'rules.reason.fields': 'payload fields do not match the selected operation',
 'rules.reason.io': 'publication encountered an I/O failure; inspect and resume or restore its request_id',
 'rules.reason.item': 'item must be an object without a nested request_id',
 'rules.reason.machine_location': 'machine rules belong to the installed repository; project-location '
                                  'flags do not apply',
 'rules.reason.machine_project': 'machine rules are set only from the Kaizen installation, and every project '
                                 'works under them',
 'rules.reason.migration': 'source conversion requires rules edit --apply with project scope',
 'rules.reason.recovery': 'hash --apply recovery is resume or restore with request_id and no application',
 'rules.reason.repair': 'hash --apply repair requires request_id and exact published document selections '
                        'only',
 'rules.reason.repository': 'the selected repository directory does not exist',
 'rules.reason.request': 'request_id must be a nonblank stable request identifier',
 'rules.reason.scope': 'scope is project or machine; only rules accepts machine scope',
 'rules.reason.snapshot': 'initial published sync uses request_id and published_snapshot=true without '
                          '--apply; it records source provenance and never invents owner review',
 'rules.reason.source': 'source_path must identify an existing supplied file',
 'rules.reason.source_sync': 'source sync uses rules with project scope, request_id and path alone, '
                             'without --apply; the configured source is read through its adapter and never '
                             'written',
 'rules.reason.target': 'draft target is item; edit also accepts number, order or move; document '
                        'operations use --apply',
 'rules.required_action': "use this noun's verb --help and submit the documented selectors or structured "
                          'input file',
 'rules.required_action_machine_project': 'run kaizen.py manage rules --scope machine from inside KAIZEN',
 'rules.sync_workflow': 'Original bytes are retained. Each valid item is a separate database draft. Return '
                        'and approve each exact revision through Scope; apply the selected items to '
                        'rebuild the document.'}
