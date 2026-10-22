# kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"messages"}
"""Spanish rule and definition authoring vocabulary for kaizen_components/manage."""

PACK = {'rules.field.application': 'items, documents, expected_heads y authorization exactos, con deletions opcionales; '
                            'cada autorización es qa_id más content_hash, y cada eliminación es el entity_id y el '
                            'expected_revision_id de un elemento publicado que los documentos ya no enumeran',
 'rules.field.assignments': 'cambios completos de ubicación: entity_id, expected_revision_id y '
                            'display_id/order/document_id para el destino',
 'rules.field.conversion_archive_id': 'archivo verificado de conversión individual vinculado a '
                                      'id_del_archivo_a_retirar',
 'rules.field.convert_archive_id': 'solo sincronización de reglas de máquina: prepara candidatos separados '
                                   'no publicados y disposiciones explícitas a partir de un archivo de '
                                   'instrucciones verificado',
 'rules.field.dispositions': 'un source_id, action (published o archive para registros inactivos) y una '
                             'lista revision_ids por instrucción conservada',
 'rules.field.document': (
    'metadatos completos y versionados del documento de destino, incluidos document_id, kind, edit_ownership '
    'y coverage; load_when es opcional para un documento del proyecto y, si se omite, el documento no '
    'aparece en la lista de divulgación progresiva'),
 'rules.field.documents': 'destinos de disposición indexados por document_id, cada uno con path y metadata',
 'rules.field.first_order': 'posición del primer elemento de destino, valor predeterminado 1',
 'rules.field.item': 'crear: body exacto, term opcional, metadata y placement; editar: entity_id, '
                     'expected_revision_id y los campos modificados',
 'rules.field.migrate_sources': 'sincronización de proyecto: declaraciones explícitas de path, '
                                'expected_sha256 y metadatos versionados; conserva los originales sin '
                                'procesar y prepara borradores individuales sin publicar',
 'rules.field.migration': (
    'reglas de proyecto editar --aplicar: aplicación mixta exacta con una transición de configuración o '
    'plantilla; la plantilla especifica docs/BOOTSTRAP.md, content, expected_sha256 y su propia autorización '
    'de Scope; todas las selecciones requieren autorización de Scope existente'),
 'rules.field.path': 'ruta de destino relativa al repositorio seleccionado; en reglas sincronizar con solo '
                     'id_de_solicitud, una ruta de fuente configurada cuyos fragmentos exactos actuales se '
                     'registran como borradores encadenados a la cabecera de cada elemento sin modificar '
                     'el archivo',
 'rules.field.preserve_stored_instructions': 'solo sincronización de reglas de máquina: conserva '
                                             'instrucciones operativas almacenadas, historiales, espejos y '
                                             'rutas protegidas efectivas sin conversión ni retiro',
 'rules.field.published_snapshot': 'true para importar explícitamente en la primera instalación los '
                                   'archivos de fuentes publicados de este sustantivo; verifica hashes y '
                                   'registra con veracidad la ascendencia o revisión desconocidas',
 'rules.field.recovery': 'solo calcular_hash --aplicar: reanudar o restaurar la publicación identificada '
                         'por id_de_solicitud',
 'rules.field.repair': 'calcular_hash --aplicar: lista de document_id, revision_id publicado exacto y '
                       'observed_sha256; restaura los bytes publicados y archiva las ediciones observadas',
 'rules.field.request_id': 'ID de solicitud estable y no vacío; las entradas modificadas requieren un ID '
                           'nuevo',
 'rules.field.retire_archive_id': 'edición de reglas de máquina con --aplicar: archivo exacto de '
                                  'instrucciones conservadas que se retirará después de verificar su '
                                  'reemplazo publicado',
 'rules.field.source_path': 'ruta del archivo proporcionado; los bytes originales y las ubicaciones '
                            'individuales de elementos se conservan antes de crear borradores',
 'rules.field.target': 'destino de borrador: elemento; editar también acepta número, orden o mover'}
