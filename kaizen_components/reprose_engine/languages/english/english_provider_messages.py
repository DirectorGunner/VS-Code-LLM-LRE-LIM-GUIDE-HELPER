# kaizen-language-pack {"kind":"language_pack","language":"english","schema_version":1,"role":"messages"}
"""English provider diagnostics and recovery messages for kaizen_components/reprose_engine."""

PACK = {'provider.executable.absolute_pin': '{variable} must name an absolute Claude executable',
 'provider.executable.missing_executable': '{path}: executable does not exist',
 'provider.executable.no_installation': 'no installation was found',
 'provider.executable.probe_warning': '{path}: {error_class}: {error}',
 'provider.executable.unavailable': 'Claude executable unavailable: {detail}. Install or repair Claude '
                                    'Code; {variable} can select an existing executable by absolute path.',
 'provider.executable.version_bound': '--version failed or exceeded its output bound',
 'provider.executable.version_brand': '--version did not identify Claude Code',
 'provider.executable.warning_join': '{left}; {right}'}
