<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py adaptar investigación devolver

[Índice del área y verbos disponibles](CLI_ADAPTAR_investigaci%C3%B3n.md).

Devuelve un registro de investigación por id con su estado, su id de revisión actual, sus tareas y sus ids de doctrina, mostrados como ids visibles o, con --ids_permanentes, como ids permanentes. Úselo cuando se necesite el registro de investigación completo o su id de revisión.

Uso: `kaizen.py adaptar investigación devolver [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--id` | opción | ID del registro que se leerá o modificará |
| `--ids_permanentes` | opción | usa identificadores permanentes de doctrina en lugar de identificadores visibles: los indicados al crear y revisar, y los mostrados al devolver |

Ejemplo: `kaizen.py adaptar investigación devolver --id p_... --salida_json`
