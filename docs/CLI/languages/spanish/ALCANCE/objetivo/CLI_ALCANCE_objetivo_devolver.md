<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py alcance objetivo devolver

[Índice del área y verbos disponibles](CLI_ALCANCE_objetivo.md).

Devuelve un objetivo por id con su declaración, su alcance, sus supuestos, sus criterios de aceptación, el trabajo que enumera y su id de revisión actual. Úselo cuando se necesite la intención exacta del objetivo o su id de revisión.

Uso: `kaizen.py alcance objetivo devolver [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--id` | opción | ID del registro que se leerá o modificará |

Ejemplo: `kaizen.py alcance objetivo devolver --id g_... --salida_json`
