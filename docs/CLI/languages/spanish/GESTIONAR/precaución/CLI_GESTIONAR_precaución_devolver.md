<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py gestionar precaución devolver

[Índice del área y verbos disponibles](CLI_GESTIONAR_precauci%C3%B3n.md).

Devuelve una PRECAUCIÓN por id con su lección y su estatus. Úselo cuando una fila de búsqueda o un informe mencione una PRECAUCIÓN y se necesite su texto completo.

Uso: `kaizen.py gestionar precaución devolver [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--id` | opción | ID del registro que se leerá o modificará |

Ejemplo: `kaizen.py gestionar precaución devolver --id got_... --salida_json`
