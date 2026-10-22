<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py alcance investigación devolver

[Índice del área y verbos disponibles](CLI_ALCANCE_investigaci%C3%B3n.md).

Devuelve un registro de investigación por id con su cuerpo, sus tareas en orden, su id de revisión actual y sus ids de doctrina, mostrados como ids visibles o, con --ids_permanentes, como ids permanentes. Úselo al leer lo que establece la investigación o su id de revisión antes de revisarla.

Uso: `kaizen.py alcance investigación devolver [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--id` | opción | ID del registro que se leerá o modificará |
| `--ids_permanentes` | opción | usa identificadores permanentes de doctrina en lugar de identificadores visibles: los indicados al crear y revisar, y los mostrados al devolver |

Ejemplo: `kaizen.py alcance investigación devolver --id p_... --salida_json`
