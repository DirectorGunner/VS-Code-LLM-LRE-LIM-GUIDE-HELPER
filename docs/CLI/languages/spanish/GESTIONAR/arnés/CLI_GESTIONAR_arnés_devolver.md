<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py gestionar arnés devolver

[Índice del área y verbos disponibles](CLI_GESTIONAR_arn%C3%A9s.md).

Devuelve un arnés registrado por id con sus datos medidos. Úselo cuando se necesiten la versión o las capacidades registradas de un arnés.

Uso: `kaizen.py gestionar arnés devolver [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--id` | opción | ID del registro que se leerá o modificará |

Ejemplo: `kaizen.py gestionar arnés devolver --id codex --salida_json`
