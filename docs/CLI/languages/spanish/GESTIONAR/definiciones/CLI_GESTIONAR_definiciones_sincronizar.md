<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py gestionar definiciones sincronizar

Lea el [flujo de trabajo del área y los requisitos previos compartidos](CLI_GESTIONAR_definiciones.md) antes de utilizar este comando.

Conserva un archivo de definiciones suministrado y redacta como borrador cada uno de sus elementos por separado para su revisión mediante Alcance, o con --aplicar reconstruye los documentos a partir de los elementos aprobados. Úselo cuando un documento de definiciones se haya editado fuera de la CLI o se importe por primera vez.

Uso: `kaizen.py gestionar definiciones sincronizar [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--repositorio` | opción | carpeta que contiene las fuentes de doctrina sobre las que se trabajará; por defecto, la carpeta de Kaizen del proyecto seleccionado, que es $KAIZEN para Kaizen |
| `--alcance` | opción | proyecto (predeterminado); las definiciones utilizan alcance de proyecto. Valores admitidos: proyecto. |
| `--entrada_json` | opción | archivo JSON estricto en UTF-8 para entrada estructurada (sin JSON público en línea) |
| `--aplicar` | opción | publica la selección exacta aprobada descrita por application |
| `id_de_solicitud` | campo obligatorio | ID de solicitud estable y no vacío; las entradas modificadas requieren un ID nuevo |
| `ruta_de_fuente` | campo opcional | ruta del archivo proporcionado; los bytes originales y las ubicaciones individuales de elementos se conservan antes de crear borradores |
| `ruta` | campo opcional | ruta de destino relativa al repositorio seleccionado; en reglas sincronizar con solo id_de_solicitud, una ruta de fuente configurada cuyos fragmentos exactos actuales se registran como borradores encadenados a la cabecera de cada elemento sin modificar el archivo |
| `documento` | campo opcional | metadatos completos y versionados del documento de destino, incluidos document_id, kind, edit_ownership y coverage; load_when es opcional para un documento del proyecto y, si se omite, el documento no aparece en la lista de divulgación progresiva |
| `primer_orden` | campo opcional | posición del primer elemento de destino, valor predeterminado 1 |
| `aplicación` | campo opcional | items, documents, expected_heads y authorization exactos, con deletions opcionales; cada autorización es qa_id más content_hash, y cada eliminación es el entity_id y el expected_revision_id de un elemento publicado que los documentos ya no enumeran |
| `instantánea_publicada` | campo opcional | true para importar explícitamente en la primera instalación los archivos de fuentes publicados de este sustantivo; verifica hashes y registra con veracidad la ascendencia o revisión desconocidas |
| `migrar_fuentes` | campo opcional | sincronización de proyecto: declaraciones explícitas de path, expected_sha256 y metadatos versionados; conserva los originales sin procesar y prepara borradores individuales sin publicar |

Combinaciones obligatorias:
1. Crear borradores de elementos Markdown proporcionados: id_de_solicitud, ruta_de_fuente, ruta y documento; primer_orden es opcional (valor predeterminado 1).
2. Registrar el corpus publicado existente: id_de_solicitud y instantánea_publicada=true, sin --aplicar.
3. Preparar la conversión de fuentes del proyecto: id_de_solicitud y migrar_fuentes, sin --aplicar.
4. Publicar elementos aprobados con --aplicar: id_de_solicitud y aplicación.

Ejemplo: `kaizen.py gestionar definiciones sincronizar --entrada_json request.json --salida_json`
