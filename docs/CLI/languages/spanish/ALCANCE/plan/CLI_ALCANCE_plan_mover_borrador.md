<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py alcance plan mover_borrador

[Índice del área y verbos disponibles](CLI_ALCANCE_plan.md).

Fija el ancla tras la que va una línea del borrador: la clave de otra línea, una tarea del plan, o first. Úselo para cambiar dónde se ejecuta una tarea redactada.

Uso: `kaizen.py alcance plan mover_borrador [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--id` | opción | ID del registro que se leerá o modificará |
| `--asignar` | opción | par clave=valor repetible, declarado solo por comandos con efectos cuyo contenido consta únicamente de escalares de texto; mutuamente excluyente con --entrada_json |
| `--entrada_json` | opción | archivo JSON estricto en UTF-8 para entrada estructurada (sin JSON público en línea) |
| `clave` | campo obligatorio | la clave de la línea, d seguida de un número; la herramienta asigna la siguiente cuando se omite |
| `tras` | campo obligatorio | dónde va la línea: la clave de otra línea, un id de tarea del plan, o first |

Ejemplo: `kaizen.py alcance plan mover_borrador --id <wa_... o p_...> --entrada_json request.json --salida_json`
