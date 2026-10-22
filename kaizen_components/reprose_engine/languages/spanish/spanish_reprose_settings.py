# kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"messages"}
"""Spanish reprose settings for kaizen_components/reprose_engine."""

PACK = {'reprose.settings.action': 'establece {field} en configuration.toml como {requirement}',
 'reprose.settings.error': '{field} debe ser {requirement}; {action}',
 'reprose.settings.requirement.boolean': 'true o false',
 'reprose.settings.requirement.configuration': 'legible desde un archivo configuration.toml válido',
 'reprose.settings.requirement.declared': 'declarado',
 'reprose.settings.requirement.enabled': 'true antes de iniciar ese proveedor',
 'reprose.settings.requirement.integer_minimum': 'un entero >= {minimum}',
 'reprose.settings.requirement.integer_range': 'un entero >= {minimum} y <= {maximum}',
 'reprose.settings.requirement.provider': 'codex o claude',
 'reprose.settings.requirement.seconds': 'un número finito y positivo de segundos',
 'reprose.settings.requirement.stale': 'mayor que heartbeat_seconds',
 'reprose.settings.requirement.string': 'una cadena no vacía sin caracteres de control',
 'reprose.settings.requirement.table': 'una tabla que contenga {fields}',
 'reprose.settings.requirement.unsupported': 'eliminado; el campo no es compatible',
 'reprose.settings.runner': 'pasa --{option} como {requirement}, u omite la opción para usar '
                            'configuration.toml',
 'reprose.settings.workers': 'pasa {flag} como {requirement}, o actualiza los límites del proveedor '
                             'correspondiente y el límite total en configuration.toml'}
