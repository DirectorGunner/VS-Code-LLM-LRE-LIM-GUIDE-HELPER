<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py alcance plan devolver

[Índice del área y verbos disponibles](CLI_ALCANCE_plan.md).

Devuelve un plan por id con su cuerpo, sus tareas en orden, su id de revisión actual y sus ids de doctrina, mostrados como ids visibles o, con --ids_permanentes, como ids permanentes. Úselo al leer la especificación de un plan o su id de revisión antes de revisar el plan o sus tareas.

Uso: `kaizen.py alcance plan devolver [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--id` | opción | ID del registro que se leerá o modificará |
| `--ids_permanentes` | opción | usa identificadores permanentes de doctrina en lugar de identificadores visibles: los indicados al crear y revisar, y los mostrados al devolver |

Ejemplo: `kaizen.py alcance plan devolver --id p_... --salida_json`
