<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py gestionar reglas editar

Lea el [flujo de trabajo del área y los requisitos previos compartidos](CLI_GESTIONAR_reglas.md) antes de utilizar este comando.

Guarda como borrador para su revisión mediante Alcance una revisión de una regla que conserva sus campos, o una asignación de número, orden o traslado, o con --aplicar publica la selección aprobada. Úselo cuando deban cambiar la redacción, el número o la posición de una regla publicada.

Los cambios de elementos requieren entity_id y id_de_revisión_esperada. --aplicar acepta id_de_solicitud y aplicación; las ediciones de documentos son operaciones aprobadas en Alcance.

Uso: `kaizen.py gestionar reglas editar [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--repositorio` | opción | carpeta que contiene las fuentes de doctrina sobre las que se trabajará; por defecto, la carpeta de Kaizen del proyecto seleccionado, que es $KAIZEN para Kaizen; el alcance máquina utiliza $KAIZEN, la instalación actual de Kaizen |
| `--alcance` | opción | proyecto (predeterminado) o máquina; máquina se aplica solo a reglas. Valores admitidos: proyecto \| máquina. |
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
| `id_del_archivo_a_retirar` | campo opcional | edición de reglas de máquina con --aplicar: archivo exacto de instrucciones conservadas que se retirará después de verificar su reemplazo publicado |
| `id_del_archivo_de_conversión` | campo opcional | archivo verificado de conversión individual vinculado a id_del_archivo_a_retirar |
| `disposiciones` | campo opcional | un source_id, action (published o archive para registros inactivos) y una lista revision_ids por instrucción conservada |
| `migración` | campo opcional | reglas de proyecto editar --aplicar: aplicación mixta exacta con una transición de configuración o plantilla; la plantilla especifica docs/BOOTSTRAP.md, content, expected_sha256 y su propia autorización de Scope; todas las selecciones requieren autorización de Scope existente |

Combinaciones obligatorias:
1. Editar un elemento: id_de_solicitud, destino=elemento, elemento, ruta y documento. Elemento requiere entity_id, expected_revision_id y los campos que se cambiarán. Se conservan los campos redactados que se omitan.
2. Cambiar numeración, orden o ubicación: id_de_solicitud, destino=número/orden/mover, asignaciones y documentos.
3. Publicar con --aplicar: id_de_solicitud y aplicación.
4. Conversión de proyecto con --aplicar: id_de_solicitud y migración.
5. Retirar un archivo convertido de instrucciones de máquina con --aplicar: id_de_solicitud, id_del_archivo_a_retirar, id_del_archivo_de_conversión y disposiciones; se requiere --alcance máquina.

Ejemplo: `kaizen.py gestionar reglas editar --entrada_json request.json --salida_json`
