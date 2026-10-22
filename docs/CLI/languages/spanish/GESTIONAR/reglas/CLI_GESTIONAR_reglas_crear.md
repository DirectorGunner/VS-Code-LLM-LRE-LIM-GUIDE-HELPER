<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py gestionar reglas crear

Lea el [flujo de trabajo del área y los requisitos previos compartidos](CLI_GESTIONAR_reglas.md) antes de utilizar este comando.

Guarda el contenido exacto redactado de una regla como borrador para su revisión mediante Alcance, o con --aplicar publica las revisiones aprobadas de elementos y documentos. Úselo al agregar una regla a un documento de reglas.

Uso: `kaizen.py gestionar reglas crear [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--repositorio` | opción | carpeta que contiene las fuentes de doctrina sobre las que se trabajará; por defecto, la carpeta de Kaizen del proyecto seleccionado, que es $KAIZEN para Kaizen; el alcance máquina utiliza $KAIZEN, la instalación actual de Kaizen |
| `--alcance` | opción | proyecto (predeterminado) o máquina; máquina se aplica solo a reglas. Valores admitidos: proyecto \| máquina. |
| `--entrada_json` | opción | archivo JSON estricto en UTF-8 para entrada estructurada (sin JSON público en línea) |
| `--aplicar` | opción | publica la selección exacta aprobada descrita por application |
| `id_de_solicitud` | campo obligatorio | ID de solicitud estable y no vacío; las entradas modificadas requieren un ID nuevo |
| `destino` | campo opcional | destino de borrador: elemento; editar también acepta número, orden o mover. Valores admitidos: elemento. |
| `elemento` | campo opcional | crear: body exacto, term opcional, metadata y placement; editar: entity_id, expected_revision_id y los campos modificados |
| `ruta` | campo opcional | ruta de destino relativa al repositorio seleccionado; en reglas sincronizar con solo id_de_solicitud, una ruta de fuente configurada cuyos fragmentos exactos actuales se registran como borradores encadenados a la cabecera de cada elemento sin modificar el archivo |
| `documento` | campo opcional | metadatos completos y versionados del documento de destino, incluidos document_id, kind, edit_ownership y coverage; load_when es opcional para un documento del proyecto y, si se omite, el documento no aparece en la lista de divulgación progresiva |
| `aplicación` | campo opcional | items, documents, expected_heads y authorization exactos, con deletions opcionales; cada autorización es qa_id más content_hash, y cada eliminación es el entity_id y el expected_revision_id de un elemento publicado que los documentos ya no enumeran |

Combinaciones obligatorias:
1. Guardar un borrador: id_de_solicitud, destino=elemento, elemento, ruta y documento.
2. Publicar con --aplicar: id_de_solicitud y aplicación. No se aceptan campos de borrador.

Ejemplo: `kaizen.py gestionar reglas crear --entrada_json request.json --salida_json`
