<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py gestionar definiciones editar

Lea el [flujo de trabajo del área y los requisitos previos compartidos](CLI_GESTIONAR_definiciones.md) antes de utilizar este comando.

Guarda como borrador para su revisión mediante Alcance una revisión de una definición que conserva sus campos, o una asignación de número, orden o traslado, o con --aplicar publica la selección aprobada. Úselo cuando deban cambiar la redacción, el número o la posición de una definición publicada.

Los cambios de elementos requieren entity_id y id_de_revisión_esperada. --aplicar acepta id_de_solicitud y aplicación; las ediciones de documentos son operaciones aprobadas en Alcance.

Uso: `kaizen.py gestionar definiciones editar [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--repositorio` | opción | carpeta que contiene las fuentes de doctrina sobre las que se trabajará; por defecto, la carpeta de Kaizen del proyecto seleccionado, que es $KAIZEN para Kaizen |
| `--alcance` | opción | proyecto (predeterminado); las definiciones utilizan alcance de proyecto. Valores admitidos: proyecto. |
| `--entrada_json` | opción | archivo JSON estricto en UTF-8 para entrada estructurada (sin JSON público en línea) |
| `--aplicar` | opción | publica la selección exacta aprobada descrita por application |
| `id_de_solicitud` | campo obligatorio | ID de solicitud estable y no vacío; las entradas modificadas requieren un ID nuevo |
| `destino` | campo opcional | destino de borrador: elemento; editar también acepta número, orden o mover. Valores admitidos: elemento \| número \| orden \| mover. |
| `elemento` | campo opcional | crear: body exacto, term opcional, metadata y placement; editar: entity_id, expected_revision_id y los campos modificados |
| `ruta` | campo opcional | ruta de destino relativa al repositorio seleccionado; en reglas sincronizar con solo id_de_solicitud, una ruta de fuente configurada cuyos fragmentos exactos actuales se registran como borradores encadenados a la cabecera de cada elemento sin modificar el archivo |
| `documento` | campo opcional | metadatos completos y versionados del documento de destino, incluidos document_id, kind, edit_ownership y coverage; load_when es opcional para un documento del proyecto y, si se omite, el documento no aparece en la lista de divulgación progresiva |
| `asignaciones` | campo opcional | cambios completos de ubicación: entity_id, expected_revision_id y display_id/order/document_id para el destino |
| `documentos` | campo opcional | destinos de disposición indexados por document_id, cada uno con path y metadata |
| `aplicación` | campo opcional | items, documents, expected_heads y authorization exactos, con deletions opcionales; cada autorización es qa_id más content_hash, y cada eliminación es el entity_id y el expected_revision_id de un elemento publicado que los documentos ya no enumeran |

Combinaciones obligatorias:
1. Editar un elemento: id_de_solicitud, destino=elemento, elemento, ruta y documento. Elemento requiere entity_id, expected_revision_id y los campos que se cambiarán. Se conservan los campos redactados que se omitan.
2. Cambiar numeración, orden o ubicación: id_de_solicitud, destino=número/orden/mover, asignaciones y documentos.
3. Publicar con --aplicar: id_de_solicitud y aplicación.

Ejemplo: `kaizen.py gestionar definiciones editar --entrada_json request.json --salida_json`
