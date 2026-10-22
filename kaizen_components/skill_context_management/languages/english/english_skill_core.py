# kaizen-language-pack {"kind":"language_pack","language":"english","schema_version":1,"role":"messages"}
"""English skill core for kaizen_components/skill_context_management."""

PACK = {'core.manage.skills.integrity.context': 'context content hash mismatch for {name}',
 'core.manage.skills.integrity.counts': 'snapshot counts do not match child rows',
 'core.manage.skills.integrity.hosts': 'invalid hosts_json',
 'core.manage.skills.integrity.inventory': 'snapshot inventory hash does not match child rows',
 'core.manage.skills.integrity.plan_hash': 'invalid snapshot plan or inventory hash',
 'core.manage.skills.integrity.publication': 'invalid or legacy publication state for {name}',
 'core.manage.skills.integrity.snapshot': 'snapshot content hash mismatch',
 'core.manage.skills.integrity.surface': 'surface content hash mismatch for {context_id}/{host}',
 'core.manage.skills.inventory.discovery': 're-run package discovery',
 'core.manage.skills.inventory.entrypoint': 're-run package discovery; SKILL.md must be the package-root '
                                            'entrypoint',
 'core.manage.skills.inventory.hash': 're-run package discovery and validation',
 'core.manage.skills.inventory.host': 'name {host} as {codex}, {claude} or {both} in the {input_json} '
                                      'payload',
 'core.manage.skills.inventory.names': 'repair duplicate or unsafe package directory names before syncing',
 'core.manage.skills.inventory.orphan_object': 're-run package discovery; every orphan surface must be an '
                                               'object',
 'core.manage.skills.inventory.orphan_shape': 'repair malformed or duplicate orphan-surface diagnostics '
                                              'and retry',
 'core.manage.skills.inventory.orphans_list': 're-run package discovery; orphan_surfaces must be a list',
 'core.manage.skills.inventory.path': 're-run validation with a store-relative skill path',
 'core.manage.skills.inventory.publication': 're-run package discovery with validated non-sensitive '
                                             'publication metadata',
 'core.manage.skills.inventory.retry': 'repair the skill inventory scan and retry',
 'core.manage.skills.inventory.scan': 'repair the scan failure and re-run package discovery with the '
                                      'supported schema',
 'core.manage.skills.inventory.skill_object': 're-run package discovery; every skill record must be an '
                                              'object',
 'core.manage.skills.inventory.store': 'set DEVSKILLS, or name {store_root} in the {input_json} payload '
                                       'pointing at the skills library root',
 'core.manage.skills.planning.columns': 'run `{manage} {database} {reconcile}` to install the additive '
                                        'schema-v1 skill context tables and columns',
 'core.manage.skills.planning.database': 'run `{manage} {database} {reconcile}` before querying skill '
                                         'context',
 'core.manage.skills.planning.integrity': 'inspect DB integrity, then reapply a freshly reviewed '
                                          '`kaizen.py {manage} {skills} {reconcile}` plan',
 'core.manage.skills.planning.schema': 'inspect with `{verify} {database} {check}` and initialize or '
                                       'repair schema v1 with `{manage} {database} {reconcile}`',
 'core.manage.skills.planning.surfaces': 'remove or explicitly reconcile unsafe host skill surfaces '
                                         'against the authoritative store'}
