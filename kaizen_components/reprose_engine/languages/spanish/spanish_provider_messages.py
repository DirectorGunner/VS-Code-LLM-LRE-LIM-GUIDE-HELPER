# kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"messages"}
"""Spanish provider diagnostics and recovery messages for kaizen_components/reprose_engine."""

PACK = {'provider.executable.absolute_pin': '{variable} debe indicar una ruta absoluta al ejecutable de Claude',
 'provider.executable.missing_executable': '{path}: el ejecutable no existe',
 'provider.executable.no_installation': 'no se encontró ninguna instalación',
 'provider.executable.probe_warning': '{path}: {error_class}: {error}',
 'provider.executable.unavailable': 'El ejecutable de Claude no está disponible: {detail}. Instala o '
                                    'repara Claude Code; {variable} permite seleccionar un ejecutable '
                                    'existente mediante su ruta absoluta.',
 'provider.executable.version_bound': '--version falló o superó su límite de salida',
 'provider.executable.version_brand': '--version no identificó a Claude Code',
 'provider.executable.warning_join': '{left}; {right}'}
