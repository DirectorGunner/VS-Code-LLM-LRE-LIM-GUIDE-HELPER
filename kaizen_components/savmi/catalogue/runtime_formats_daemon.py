"""Explicit formatted consumers under the daemon.* runtime message keys."""

DAEMON_FORMAT_KEYS = frozenset({
    'daemon.availability.schema_failed',
    'daemon.availability.missing_methods',
    'daemon.availability.bounded_reads',
    'daemon.availability.schema_passed',
    'daemon.availability.pending',
    'daemon.availability.discovery_failed',
})
