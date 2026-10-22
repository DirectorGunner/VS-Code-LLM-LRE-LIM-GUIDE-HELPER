<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py alcance investigación revisar

[Índice del área y verbos disponibles](CLI_ALCANCE_investigaci%C3%B3n.md).

Revisa un registro de investigación a partir de un archivo PLAN_REVISION, o su lista completa de tareas a partir de un archivo TASKLIST_REVISION, en su carpeta de trabajo, o reemplaza sus ids de doctrina con --ids_doctrinales. Úselo cuando deban cambiar el texto de la investigación, su grupo, sus vínculos, su especificación de diseño, las reglas que sigue o su lista de tareas.

Una revisión se lee de un archivo situado directamente en la carpeta de trabajo propia del registro, nombrado según lo que cambia. PLAN_REVISION_<yyyyMMddHHmmss>.json revisa el registro. TASKLIST_REVISION_<yyyyMMddHHmmss>.json revisa la lista de tareas en una sola llamada: una entrada que nombra un id de tarea existente conserva o revisa esa tarea, una entrada sin id agrega una tarea, una tarea ready omitida se elimina y el orden de la lista es el nuevo orden de las tareas. Cada nombre se usa una sola vez por registro; la marca de tiempo, en UTC con segundos, forma el siguiente.

Un registro creado antes de que se registraran las carpetas de trabajo no tiene work_path, y su primer archivo de revisión es PLAN_BIND_<yyyyMMddHHmmss>.json, situado directamente en cualquier carpeta de trabajo y con expected_revision_id y work_path; work_path nombra la carpeta que se registra, una sola vez.

Para cambiar las reglas y definiciones que sigue el registro de investigación, proporciona ids_doctrinales en el archivo JSON junto con expected_revision_id, o usa --id con --ids_doctrinales, por ejemplo --ids_doctrinales KAI-001,EXT-001, sin archivo JSON. La forma con indicadores reemplaza la lista de la revisión actual del registro de investigación y no cambia ningún otro campo. Las dos formas no pueden combinarse. La lista indicada reemplaza la guardada y se rechaza una lista vacía; un registro de investigación sin lista guardada sigue sin ella hasta que una revisión la indique. Agrega --ids_permanentes para indicar identificadores permanentes en lugar de visibles.

Uso: `kaizen.py alcance investigación revisar [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--entrada_json` | opción | archivo JSON estricto en UTF-8 para entrada estructurada (sin JSON público en línea) |
| `--id` | opción | ID del registro que se leerá o modificará |
| `--ids_doctrinales` | opción | identificadores visibles de las reglas y definiciones publicadas que sigue el registro, separados por comas, como KAI-001,EXT-001,DIC-001, o identificadores permanentes con --ids_permanentes; junto con --id reemplaza la lista sin archivo JSON y se rechaza si también se indica --entrada_json |
| `--ids_permanentes` | opción | usa identificadores permanentes de doctrina en lugar de identificadores visibles: los indicados al crear y revisar, y los mostrados al devolver |
| `id_de_revisión_esperada` | campo obligatorio | el id de la revisión actual del registro, obtenido mediante el verbo `devolver` de esta área. Un valor desactualizado se rechaza en lugar de sobrescribirse |
| `título` | campo opcional | nombre de la investigación en una línea |
| `resumen` | campo opcional | lo que establece la investigación |
| `cuerpo` | campo opcional | el texto de investigación: la parte de la especificación que define, sus preguntas, fuentes e incorporación, y los cambios de pruebas o ensayos que incluye |
| `id_del_grupo_de_planes` | campo opcional | el grupo al que pertenece este registro de investigación. Un grupo contiene un programa, admitido cuando se crea el segundo registro de plan o investigación del grupo; los registros del grupo son sus miembros |
| `ejecutor` | campo opcional | propietario\|modelo\|cualquiera; sin asignar si se omite. Valores admitidos: propietario \| modelo \| cualquiera. |
| `ids_doctrinales` | campo opcional | las reglas y definiciones publicadas que sigue el trabajo del registro, como una matriz de identificadores visibles, por ejemplo KAI-001, o permanentes con --ids_permanentes. Cada elemento debe estar publicado. Para crear el registro se requiere al menos uno. Al revisar se conserva la lista si se omite el campo y se rechaza una lista vacía |
| `vínculos_de_habilidades` | campo opcional | entradas de direcciones de habilidades, como máximo 32 y de hasta 512 bytes JSON cada una: objetos con habilidad, ruta relativo al almacén de habilidades, sha256_del_contenido, el sha256 hexadecimal de 64 caracteres en minúsculas del archivo o de su intervalo de líneas, y motivo, además de línea_inicial y línea_final opcionales indicados juntos, y fuente_de_descubrimiento opcional, donde se encontró el vínculo |
| `ruta_de_especificación_de_diseño` | campo opcional | ruta a un manifiesto de especificación; la omisión hereda el vínculo de la revisión y null lo elimina |
| `tareas` | campo opcional | las tareas del registro, que se ejecutan en el orden de la lista, leídas de TASKLIST.json junto a PLAN_INITIALIZE.json al crearse, o de un archivo TASKLIST_REVISION_<yyyyMMddHHmmss>.json en una revisión, donde una entrada que nombra un id de tarea existente revisa esa tarea; al menos una tarea, cada una un objeto con título, resumen, acción, destino, cuerpo opcional y ruta_destino para un move |
| `ruta_de_trabajo` | campo opcional | la carpeta de trabajo del registro como work/<folder name>, aceptada una sola vez desde un archivo PLAN_BIND_<yyyyMMddHHmmss>.json situado directamente en cualquier carpeta de trabajo, mientras el registro no tiene ninguna |

Ejemplo: `kaizen.py alcance investigación revisar --id p_... --entrada_json request.json --salida_json`
