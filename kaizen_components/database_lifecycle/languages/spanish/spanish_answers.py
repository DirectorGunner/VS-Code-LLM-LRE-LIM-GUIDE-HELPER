# kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"messages"}
"""Textos de respuesta en español propios de kaizen_components/database_lifecycle."""

PACK = {
    'runtime.database_lifecycle.answer.manifest_already_matches_nothing': 'el manifiesto ya coincide; nada que hacer',
    'runtime.database_lifecycle.answer.read_reference_invariant_scan': 'escaneo de solo lectura de referencias e '
                                                                       'invariantes; las referencias opcionales NULL '
                                                                       'son válidas; no se distribuye ninguna '
                                                                       'restricción FK.',
    'runtime.database_lifecycle.answer.schema_version_row_missing': 'falta la fila de schema_version',
}
