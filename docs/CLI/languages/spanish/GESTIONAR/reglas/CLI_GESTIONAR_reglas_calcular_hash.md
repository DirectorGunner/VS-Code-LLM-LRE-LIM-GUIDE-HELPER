<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py gestionar reglas calcular_hash

Lea el [flujo de trabajo del área y los requisitos previos compartidos](CLI_GESTIONAR_reglas.md) antes de utilizar este comando.

Comprueba sin escribir los hashes de redacción, de revisión, de linaje y de archivo publicado de las reglas; con --aplicar, ejecuta una aplicación aprobada o los modos de recuperación y reparación. Úselo cuando un documento de reglas pueda haberse desviado de sus revisiones publicadas.

--aplicar requiere una aplicación aprobada exacta, o id_de_solicitud más recuperación reanudar o restaurar. Las escrituras de borradores calculan los hashes automáticamente.

Uso: `kaizen.py gestionar reglas calcular_hash [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--repositorio` | opción | carpeta que contiene las fuentes de doctrina sobre las que se trabajará; por defecto, la carpeta de Kaizen del proyecto seleccionado, que es $KAIZEN para Kaizen; el alcance máquina utiliza $KAIZEN, la instalación actual de Kaizen |
| `--alcance` | opción | proyecto (predeterminado) o máquina; máquina se aplica solo a reglas. Valores admitidos: proyecto \| máquina. |
| `--estado` | opción | publicado (predeterminado), borrador o historial; los IDs exactos de revisión pueden seleccionar contenido histórico. Valores admitidos: publicado \| borrador \| historial. |
| `--entrada_json` | opción | archivo JSON estricto en UTF-8 para entrada estructurada (sin JSON público en línea) |
| `--aplicar` | opción | ejecuta una aplicación aprobada o el modo documentado de recuperación o reparación |
| `id_de_solicitud` | campo obligatorio | ID de solicitud estable y no vacío; las entradas modificadas requieren un ID nuevo |
| `aplicación` | campo opcional | items, documents, expected_heads y authorization exactos, con deletions opcionales; cada autorización es qa_id más content_hash, y cada eliminación es el entity_id y el expected_revision_id de un elemento publicado que los documentos ya no enumeran |
| `recuperación` | campo opcional | solo calcular_hash --aplicar: reanudar o restaurar la publicación identificada por id_de_solicitud. Valores admitidos: reanudar \| restaurar. |
| `reparación` | campo opcional | calcular_hash --aplicar: lista de document_id, revision_id publicado exacto y observed_sha256; restaura los bytes publicados y archiva las ediciones observadas |

Combinaciones obligatorias:
1. Comprobar: omita --entrada_json y --aplicar; los selectores eligen la fuente y el estado.
2. Publicar con --aplicar: id_de_solicitud y aplicación.
3. Recuperar con --aplicar: id_de_solicitud y recuperación=reanudar/restaurar.
4. Restaurar bytes publicados con --aplicar: id_de_solicitud y reparación.
Aplicación, recuperación y reparación son modos de contenido separados.

Ejemplo: `kaizen.py gestionar reglas calcular_hash --salida_json`
