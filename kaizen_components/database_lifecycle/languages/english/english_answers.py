# kaizen-language-pack {"kind":"language_pack","language":"english","schema_version":1,"role":"messages"}
"""English answer texts owned by kaizen_components/database_lifecycle."""

PACK = {
    'runtime.database_lifecycle.answer.manifest_already_matches_nothing': 'manifest already matches; nothing '
                                                                          'to do',
    'runtime.database_lifecycle.answer.read_reference_invariant_scan': 'read-only reference and invariant '
                                                                       'scan; NULL optional references are '
                                                                       'valid; no FK constraints ship.',
    'runtime.database_lifecycle.answer.schema_version_row_missing': 'schema_version row missing',
}
