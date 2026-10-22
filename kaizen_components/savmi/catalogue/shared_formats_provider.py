"""Explicit formatted consumers under the provider.* message keys."""

SHARED_PROVIDER_FORMAT_KEYS = frozenset({
    'provider.executable.absolute_pin',
    'provider.executable.missing_executable',
    'provider.executable.no_installation',
    'provider.executable.probe_warning',
    'provider.executable.unavailable',
    'provider.executable.version_bound',
    'provider.executable.version_brand',
    'provider.executable.warning_join',
})
