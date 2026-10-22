<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py adaptar aprendizaje devolver

[Índice del área y verbos disponibles](CLI_ADAPTAR_aprendizaje.md).

Devuelve un APRENDIZAJE por id con su evidencia, su categoría, su prioridad y su estatus. Úselo cuando una fila de búsqueda o un informe mencione un APRENDIZAJE y se necesite su detalle.

Uso: `kaizen.py adaptar aprendizaje devolver [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--id` | opción | ID del registro que se leerá o modificará |

Ejemplo: `kaizen.py adaptar aprendizaje devolver --id l_... --salida_json`
