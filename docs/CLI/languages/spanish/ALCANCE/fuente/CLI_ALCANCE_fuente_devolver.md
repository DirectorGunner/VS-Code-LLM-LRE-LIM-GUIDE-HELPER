<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py alcance fuente devolver

[Índice del área y verbos disponibles](CLI_ALCANCE_fuente.md).

Devuelve una evaluación de fuente por id con su ubicación, su versión, su licencia, su hash y sus notas. Úselo cuando el trabajo cite una fuente y se necesite su evaluación registrada.

Uso: `kaizen.py alcance fuente devolver [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--id` | opción | ID del registro que se leerá o modificará |

Ejemplo: `kaizen.py alcance fuente devolver --id s_... --salida_json`
