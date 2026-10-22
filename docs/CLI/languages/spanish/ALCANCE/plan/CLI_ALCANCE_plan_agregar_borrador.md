<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py alcance plan agregar_borrador

[Índice del área y verbos disponibles](CLI_ALCANCE_plan.md).

Añade una línea de tarea a un borrador: título, resumen, acción y destino, con cuerpo, ruta_destino y clave opcionales. Cada respuesta termina con el número de tareas del borrador, el número de problemas y la línea del siguiente problema. Úselo para construir la lista de tareas de un plan, o las tareas que insertar, una línea a la vez.

Un borrador es DRAFT.jsonl en una carpeta de trabajo, una tarea por línea, y cualquiera puede escribirlo: estos verbos, una edición a mano o un script. --id nombra la carpeta: el id de asignación que respondió `alcance plan crear --inicializar`, para un plan nuevo, o un id de plan, para las tareas que insertar en ese plan. Cada línea contiene el título, el resumen, el cuerpo, la acción, el destino y la ruta_destino de una tarea, su clave, que la herramienta asigna cuando una línea no la tiene, y tras: la clave de otra línea, un id de tarea del plan, o first. Una línea sin tras sigue a la línea anterior, y la primera línea del archivo va al final del plan.

Uso: `kaizen.py alcance plan agregar_borrador [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--id` | opción | ID del registro que se leerá o modificará |
| `--asignar` | opción | par clave=valor repetible, declarado solo por comandos con efectos cuyo contenido consta únicamente de escalares de texto; mutuamente excluyente con --entrada_json |
| `--entrada_json` | opción | archivo JSON estricto en UTF-8 para entrada estructurada (sin JSON público en línea) |
| `título` | campo obligatorio | nombre de la tarea en una línea |
| `resumen` | campo obligatorio | lo que logra la tarea |
| `acción` | campo obligatorio | uno de create, edit, move, read, query, run, delete: lo que la tarea hace con su destino. Un delete nunca destruye nada: al completarse, la CLI mueve el destino a recycle/ de la carpeta del plan con un registro hermano, una carpeta archivo por archivo antes de eliminar la carpeta vacía, y solo una persona vacía recycle/ |
| `destino` | campo obligatorio | el archivo o la carpeta al que se aplica la acción, o el script o comando que ejecuta un run, en forma de ruta almacenada; texto libre para un query |
| `cuerpo` | campo opcional | el texto de la tarea |
| `ruta_destino` | campo opcional | solo move: adónde va el destino, en forma de ruta almacenada |
| `clave` | campo opcional | la clave de la línea, d seguida de un número; la herramienta asigna la siguiente cuando se omite |

Ejemplo: `kaizen.py alcance plan agregar_borrador --id <wa_... o p_...> --entrada_json request.json --salida_json`
