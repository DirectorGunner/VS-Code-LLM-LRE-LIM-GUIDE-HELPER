# kaizen-language-pack {"kind":"language_pack","language":"english","schema_version":1,"role":"messages"}
"""English help, validation and result messages for setup."""

PACK = {'runtime.manage.setup.alias_collision': 'setup options {first} and {second} have colliding aliases; give '
                                         'them distinct language-pack spellings before running setup',
 'runtime.manage.setup.alias_invalid': 'invalid setup option spelling: {flag}; correct its language-pack '
                                       'declaration before running setup',
 'runtime.manage.setup.arguments': 'positional arguments',
 'runtime.manage.setup.cleared': '  cleared {name}',
 'runtime.manage.setup.current': 'current declaration:',
 'runtime.manage.setup.current_invalid': 'current declaration is not usable:',
 'runtime.manage.setup.declaration': 'declaration:',
 'runtime.manage.setup.fixture_description': 'Provision the reusable outside-file sentinel and this '
                                             "checkout's directory link.",
 'runtime.manage.setup.help': 'show this help message and exit',
 'runtime.manage.setup.language_duplicate': 'specify the language selector once; remove the repeated '
                                            '{flag}',
 'runtime.manage.setup.language_invalid': 'cannot select language pack {value}; pass {flag} with a valid '
                                          'installed name such as english or spanish',
 'runtime.manage.setup.language_missing': '{flag} requires one installed language-pack name, such as '
                                          'english or spanish',
 'runtime.manage.setup.options': 'options',
 'runtime.manage.setup.posix_instructions': '\n'
                                            'this platform has no user-scope environment store; add these '
                                            'to your shell profile:',
 'runtime.manage.setup.refused': 'refused: {code}',
 'runtime.manage.setup.restart': '\nthis persists for new terminals; already-open ones need a restart.',
 'runtime.manage.setup.roots_description': 'Declare where local model assets live, as the ascending '
                                           'DEVMODELS<n> variables.\n'
                                           '\n'
                                           'Kaizen finds a model by searching the declared roots in '
                                           'ascending numeric order. The declarations\n'
                                           'are ordinary environment variables rather than '
                                           'configuration.toml settings, because a path that\n'
                                           'must change when a disk fills belongs to the machine, not to a '
                                           'file that travels with the\n'
                                           'repository.\n'
                                           '\n'
                                           'With no directories named, the current declaration is reported '
                                           'and nothing is written. With\n'
                                           'directories named, the assignment is checked against the same '
                                           'enumeration Kaizen itself uses, and\n'
                                           'is only written when ``{apply}`` is given.\n'
                                           '\n'
                                           'Writes user-scope variables only, and only on ``{apply}``. '
                                           'Machine scope and PATH are never\n'
                                           'touched.\n',
 'runtime.manage.setup.set': '  set {name} = {value}',
 'runtime.manage.setup.unwritten': '\nnothing was written. Pass {apply} to write these to user scope.',
 'runtime.manage.setup.usage': 'usage:',
 'runtime.manage.setup.usage_error': '{command}: invalid arguments: {detail}; run {help} to inspect the '
                                     'admitted options and values.',
 'runtime.manage.setup.writing': '\nwriting to user scope:'}
