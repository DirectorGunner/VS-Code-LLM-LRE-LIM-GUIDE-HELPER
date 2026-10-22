<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py adaptar impedimento devolver

[Índice del área y verbos disponibles](CLI_ADAPTAR_impedimento.md).

Devuelve un impedimento por id con su tarea, su categoría, su estado y sus eventos. Úselo cuando una fila de búsqueda, un informe de situación o una tarea mencione un impedimento y se necesite su detalle.

Uso: `kaizen.py adaptar impedimento devolver [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--id` | opción | ID del registro que se leerá o modificará |

Ejemplo: `kaizen.py adaptar impedimento devolver --id blk_... --salida_json`
