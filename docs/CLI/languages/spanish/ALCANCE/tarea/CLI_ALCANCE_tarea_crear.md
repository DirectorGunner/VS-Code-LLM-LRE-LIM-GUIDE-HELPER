<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py alcance tarea crear

[Índice del área y verbos disponibles](CLI_ALCANCE_tarea.md).

Agrega una tarea al final de un plan o registro de investigación a partir de un archivo TASK_CREATE en su carpeta de trabajo: título, resumen, acción, destino y, para un traslado, ruta de destino. Úselo cuando un plan necesite trabajo que aún no enumera, antes de realizar ese trabajo.

La tarea se lee de TASK_CREATE_<yyyyMMddHHmmss>.json situado directamente en la carpeta de trabajo del plan que indica; se rechaza un archivo en cualquier otro lugar, y cada nombre se usa una sola vez por plan. La tarea se agrega al final de la lista de tareas e incluye título, resumen, acción y destino, con ruta_destino para un move.

Uso: `kaizen.py alcance tarea crear [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--entrada_json` | opción | archivo JSON estricto en UTF-8 para entrada estructurada (sin JSON público en línea) |
| `id_del_plan` | campo obligatorio | el plan al que pertenecerá la tarea |
| `id_de_revisión_del_plan_esperada` | campo obligatorio | el id de la revisión actual del plan al que pertenece, obtenido mediante `alcance plan devolver` |
| `título` | campo obligatorio | nombre de la tarea en una línea |
| `resumen` | campo obligatorio | lo que logra la tarea |
| `cuerpo` | campo opcional | el texto de la tarea |
| `acción` | campo opcional | uno de create, edit, move, read, query, run, delete: lo que la tarea hace con su destino. Un delete nunca destruye nada: al completarse, la CLI mueve el destino a recycle/ de la carpeta del plan con un registro hermano, una carpeta archivo por archivo antes de eliminar la carpeta vacía, y solo una persona vacía recycle/ |
| `destino` | campo opcional | el archivo o la carpeta al que se aplica la acción, o el script o comando que ejecuta un run, en forma de ruta almacenada; texto libre para un query |
| `ruta_destino` | campo opcional | solo move: adónde va el destino, en forma de ruta almacenada |
| `vínculos_de_habilidades` | campo opcional | entradas de direcciones de habilidades, como máximo 32 y de hasta 512 bytes JSON cada una: objetos con habilidad, ruta relativo al almacén de habilidades, sha256_del_contenido, el sha256 hexadecimal de 64 caracteres en minúsculas del archivo o de su intervalo de líneas, y motivo, además de línea_inicial y línea_final opcionales indicados juntos, y fuente_de_descubrimiento opcional, donde se encontró el vínculo |

Ejemplo: `kaizen.py alcance tarea crear --entrada_json request.json --salida_json`
