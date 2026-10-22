# kaizen-language-pack {"kind":"language_pack","language":"english","schema_version":1,"role":"messages"}
"""English reprose settings for kaizen_components/reprose_engine."""

PACK = {'reprose.settings.action': 'set {field} in configuration.toml to {requirement}',
 'reprose.settings.error': '{field} must be {requirement}; {action}',
 'reprose.settings.requirement.boolean': 'true or false',
 'reprose.settings.requirement.configuration': 'readable from valid configuration.toml',
 'reprose.settings.requirement.declared': 'declared',
 'reprose.settings.requirement.enabled': 'true before starting that provider',
 'reprose.settings.requirement.integer_minimum': 'an integer >= {minimum}',
 'reprose.settings.requirement.integer_range': 'an integer >= {minimum} and <= {maximum}',
 'reprose.settings.requirement.provider': 'codex or claude',
 'reprose.settings.requirement.seconds': 'a finite positive number of seconds',
 'reprose.settings.requirement.stale': 'greater than heartbeat_seconds',
 'reprose.settings.requirement.string': 'a nonempty string without control characters',
 'reprose.settings.requirement.table': 'a table containing {fields}',
 'reprose.settings.requirement.unsupported': 'removed; the field is unsupported',
 'reprose.settings.runner': 'pass --{option} as {requirement}, or omit the override to use '
                            'configuration.toml',
 'reprose.settings.workers': 'pass {flag} as {requirement}, or update the matching provider and total caps '
                             'in configuration.toml'}
