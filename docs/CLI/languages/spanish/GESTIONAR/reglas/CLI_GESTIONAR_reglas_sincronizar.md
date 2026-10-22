<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py gestionar reglas sincronizar

Lea el [flujo de trabajo del área y los requisitos previos compartidos](CLI_GESTIONAR_reglas.md) antes de utilizar este comando.

Conserva un archivo de reglas suministrado y redacta como borrador cada uno de sus elementos por separado para su revisión mediante Alcance, o con --aplicar reconstruye los documentos a partir de los elementos aprobados. Úselo cuando un documento de reglas se haya editado fuera de la CLI o se importe por primera vez.

El HTML de diseño marcado utiliza una aplicación de documento aprobada.

Uso: `kaizen.py gestionar reglas sincronizar [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--repositorio` | opción | carpeta que contiene las fuentes de doctrina sobre las que se trabajará; por defecto, la carpeta de Kaizen del proyecto seleccionado, que es $KAIZEN para Kaizen; el alcance máquina utiliza $KAIZEN, la instalación actual de Kaizen |
| `--alcance` | opción | proyecto (predeterminado) o máquina; máquina se aplica solo a reglas. Valores admitidos: proyecto \| máquina. |
| `--entrada_json` | opción | archivo JSON estricto en UTF-8 para entrada estructurada (sin JSON público en línea) |
| `--aplicar` | opción | publica la selección exacta aprobada descrita por application |
| `id_de_solicitud` | campo obligatorio | ID de solicitud estable y no vacío; las entradas modificadas requieren un ID nuevo |
| `ruta_de_fuente` | campo opcional | ruta del archivo proporcionado; los bytes originales y las ubicaciones individuales de elementos se conservan antes de crear borradores |
| `ruta` | campo opcional | ruta de destino relativa al repositorio seleccionado; en reglas sincronizar con solo id_de_solicitud, una ruta de fuente configurada cuyos fragmentos exactos actuales se registran como borradores encadenados a la cabecera de cada elemento sin modificar el archivo |
| `documento` | campo opcional | metadatos completos y versionados del documento de destino, incluidos document_id, kind, edit_ownership y coverage; load_when es opcional para un documento del proyecto y, si se omite, el documento no aparece en la lista de divulgación progresiva |
| `primer_orden` | campo opcional | posición del primer elemento de destino, valor predeterminado 1 |
| `aplicación` | campo opcional | items, documents, expected_heads y authorization exactos, con deletions opcionales; cada autorización es qa_id más content_hash, y cada eliminación es el entity_id y el expected_revision_id de un elemento publicado que los documentos ya no enumeran |
| `instantánea_publicada` | campo opcional | true para importar explícitamente en la primera instalación los archivos de fuentes publicados de este sustantivo; verifica hashes y registra con veracidad la ascendencia o revisión desconocidas |
| `conservar_instrucciones_almacenadas` | campo opcional | solo sincronización de reglas de máquina: conserva instrucciones operativas almacenadas, historiales, espejos y rutas protegidas efectivas sin conversión ni retiro |
| `id_del_archivo_a_convertir` | campo opcional | solo sincronización de reglas de máquina: prepara candidatos separados no publicados y disposiciones explícitas a partir de un archivo de instrucciones verificado |
| `migrar_fuentes` | campo opcional | sincronización de proyecto: declaraciones explícitas de path, expected_sha256 y metadatos versionados; conserva los originales sin procesar y prepara borradores individuales sin publicar |

Combinaciones obligatorias:
1. Crear borradores de elementos Markdown proporcionados: id_de_solicitud, ruta_de_fuente, ruta y documento; primer_orden es opcional (valor predeterminado 1).
2. Registrar el corpus publicado existente: id_de_solicitud y instantánea_publicada=true, sin --aplicar.
3. Preparar la conversión de fuentes del proyecto: id_de_solicitud y migrar_fuentes, sin --aplicar.
4. Publicar elementos aprobados con --aplicar: id_de_solicitud y aplicación.
5. Aplicar HTML de diseño: --aplicar con id_de_solicitud, ruta_de_fuente y aplicación.
6. Conservar evidencia de instrucciones de máquina: --alcance máquina con id_de_solicitud y conservar_instrucciones_almacenadas=true, sin --aplicar.
7. Crear borradores de instrucciones de máquina conservadas: --alcance máquina con id_de_solicitud y id_del_archivo_a_convertir, sin --aplicar.
8. Registrar los fragmentos actuales de una fuente configurada como borradores encadenados a la cabecera de cada elemento: solo id_de_solicitud y ruta, sin --aplicar.

Ejemplo: `kaizen.py gestionar reglas sincronizar --entrada_json request.json --salida_json`
