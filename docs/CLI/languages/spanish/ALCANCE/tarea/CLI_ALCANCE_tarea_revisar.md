<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py alcance tarea revisar

[Índice del área y verbos disponibles](CLI_ALCANCE_tarea.md).

Escribe la revisión siguiente de una tarea a partir de un archivo TASK_REVISION en la carpeta de trabajo de su plan y devuelve la tarea a ready, sea cual sea su estado; el plan sigue entonces a sus tareas. Úselo cuando deban cambiar el texto, la acción, el destino o la ruta de destino de una tarea, o deba rehacerse trabajo completado. Con --lote revisa muchas tareas a partir de un archivo TASK_REVISION_<yyyyMMddHHmmss>.jsonl situado directamente en la carpeta de trabajo del plan que contiene la tarea de cada línea, una solicitud por línea con su id_de_tarea, que se usa una sola vez como un archivo de solicitud individual.

La revisión se lee de TASK_REVISION_<yyyyMMddHHmmss>.json situado directamente en la carpeta de trabajo del plan de la tarea; se rechaza un archivo en cualquier otro lugar, y cada nombre se usa una sola vez por plan. `revisar` escribe la siguiente revisión de la tarea y la devuelve a ready, ya estuviera en ready, completed o abandoned. Su plan conserva su propia revisión y pasa a progressing cuando estaba en implemented, completed o abandoned, y en otro caso toma el estado que le dan sus tareas, y el programa superior al plan lo sigue.

Uso: `kaizen.py alcance tarea revisar [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--entrada_json` | opción | archivo JSON estricto en UTF-8 para entrada estructurada (sin JSON público en línea) |
| `--id` | opción | ID del registro que se leerá o modificará |
| `--lote` | opción | archivo JSON Lines estricto en UTF-8 con solicitudes, una por línea, cada una con los datos que admite una llamada y el campo de id del registro; todas las líneas se comprueban antes de aplicar ninguna, cada línea es su propia escritura y el lote se detiene en la primera línea rechazada; se rechaza junto con --id, --entrada_json y --asignar |
| `id_de_revisión_esperada` | campo obligatorio | el id de la revisión actual del registro, obtenido mediante el verbo `devolver` de esta área. Un valor desactualizado se rechaza en lugar de sobrescribirse |
| `id_de_revisión_del_plan_esperada` | campo obligatorio | el id de la revisión actual del plan al que pertenece, obtenido mediante `alcance plan devolver` |
| `título` | campo opcional | nombre de la tarea en una línea |
| `resumen` | campo opcional | lo que logra la tarea |
| `cuerpo` | campo opcional | el texto de la tarea |
| `acción` | campo opcional | uno de create, edit, move, read, query, run, delete: lo que la tarea hace con su destino. Un delete nunca destruye nada: al completarse, la CLI mueve el destino a recycle/ de la carpeta del plan con un registro hermano, una carpeta archivo por archivo antes de eliminar la carpeta vacía, y solo una persona vacía recycle/ |
| `destino` | campo opcional | el archivo o la carpeta al que se aplica la acción, o el script o comando que ejecuta un run, en forma de ruta almacenada; texto libre para un query |
| `ruta_destino` | campo opcional | solo move: adónde va el destino, en forma de ruta almacenada |
| `vínculos_de_habilidades` | campo opcional | entradas de direcciones de habilidades, como máximo 32 y de hasta 512 bytes JSON cada una: objetos con habilidad, ruta relativo al almacén de habilidades, sha256_del_contenido, el sha256 hexadecimal de 64 caracteres en minúsculas del archivo o de su intervalo de líneas, y motivo, además de línea_inicial y línea_final opcionales indicados juntos, y fuente_de_descubrimiento opcional, donde se encontró el vínculo |

Ejemplo: `kaizen.py alcance tarea revisar --id t_... --entrada_json request.json --salida_json`
