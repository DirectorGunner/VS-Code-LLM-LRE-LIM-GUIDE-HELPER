<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py alcance plan insertar_borrador

[Índice del área y verbos disponibles](CLI_ALCANCE_plan.md).

Agrega una línea de tarea a un borrador colocada tras la clave de otra línea, una tarea del plan, o first. Úselo cuando la tarea debe ejecutarse en un lugar fijo y no tras la línea anterior.

Uso: `kaizen.py alcance plan insertar_borrador [opciones]`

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
| `tras` | campo obligatorio | dónde va la línea: la clave de otra línea, un id de tarea del plan, o first |
| `cuerpo` | campo opcional | el texto de la tarea |
| `ruta_destino` | campo opcional | solo move: adónde va el destino, en forma de ruta almacenada |
| `clave` | campo opcional | la clave de la línea, d seguida de un número; la herramienta asigna la siguiente cuando se omite |

Ejemplo: `kaizen.py alcance plan insertar_borrador --id <wa_... o p_...> --entrada_json request.json --salida_json`
