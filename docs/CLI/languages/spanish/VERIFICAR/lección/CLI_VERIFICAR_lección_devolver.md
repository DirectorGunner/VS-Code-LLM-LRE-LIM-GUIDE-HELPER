<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py verificar lección devolver

[Índice del área y verbos disponibles](CLI_VERIFICAR_lecci%C3%B3n.md).

Devuelve una LECCIÓN por id con su causa raíz, la alternativa descartada, su evidencia y su estatus. Úselo cuando una fila de búsqueda, una traza o un informe mencione una lección y se necesite su detalle.

Uso: `kaizen.py verificar lección devolver [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--id` | opción | ID del registro que se leerá o modificará |

Ejemplo: `kaizen.py verificar lección devolver --id ld_... --salida_json`
