# kaizen-language-pack {"kind":"language_pack","language":"english","schema_version":1,"role":"messages"}
"""Fresh availability display owned by kaizen_components/orchestration/adapters."""

PACK = {
    'daemon.availability.schema_failed': 'Codex schema probe failed ({error_type})',
    'daemon.availability.missing_methods': 'Codex app-server is missing required methods: {methods}',
    'daemon.availability.bounded_reads': 'Installed Codex cannot boundary-gate outside-workspace reads; readOnly.access and workspaceWrite.readOnlyAccess are required',
    'daemon.availability.schema_passed': 'Schema safety passed; runtime model/config and sandbox readiness validate at start',
}
