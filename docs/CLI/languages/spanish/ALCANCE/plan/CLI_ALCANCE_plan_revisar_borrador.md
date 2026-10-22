<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py alcance plan revisar_borrador

[Índice del área y verbos disponibles](CLI_ALCANCE_plan.md).

Cambia los campos nombrados de una línea del borrador por su clave; un cuerpo o una ruta_destino vacíos los quitan. Úselo para corregir una línea antes de promover.

Uso: `kaizen.py alcance plan revisar_borrador [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--id` | opción | ID del registro que se leerá o modificará |
| `--asignar` | opción | par clave=valor repetible, declarado solo por comandos con efectos cuyo contenido consta únicamente de escalares de texto; mutuamente excluyente con --entrada_json |
| `--entrada_json` | opción | archivo JSON estricto en UTF-8 para entrada estructurada (sin JSON público en línea) |
| `clave` | campo obligatorio | la clave de la línea, d seguida de un número; la herramienta asigna la siguiente cuando se omite |
| `título` | campo opcional | nombre de la tarea en una línea |
| `resumen` | campo opcional | lo que logra la tarea |
| `cuerpo` | campo opcional | el texto de la tarea |
| `acción` | campo opcional | uno de create, edit, move, read, query, run, delete: lo que la tarea hace con su destino. Un delete nunca destruye nada: al completarse, la CLI mueve el destino a recycle/ de la carpeta del plan con un registro hermano, una carpeta archivo por archivo antes de eliminar la carpeta vacía, y solo una persona vacía recycle/ |
| `destino` | campo opcional | el archivo o la carpeta al que se aplica la acción, o el script o comando que ejecuta un run, en forma de ruta almacenada; texto libre para un query |
| `ruta_destino` | campo opcional | solo move: adónde va el destino, en forma de ruta almacenada |

Ejemplo: `kaizen.py alcance plan revisar_borrador --id <wa_... o p_...> --entrada_json request.json --salida_json`
