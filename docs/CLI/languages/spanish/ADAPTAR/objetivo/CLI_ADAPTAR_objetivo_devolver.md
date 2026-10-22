<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py adaptar objetivo devolver

[Índice del área y verbos disponibles](CLI_ADAPTAR_objetivo.md).

Devuelve un objetivo por id con su estado, sus registros enumerados y su id de revisión actual. Úselo cuando se necesite el objetivo completo, o su id de revisión antes de implementarlo, completarlo o abandonarlo.

Uso: `kaizen.py adaptar objetivo devolver [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--id` | opción | ID del registro que se leerá o modificará |

Ejemplo: `kaizen.py adaptar objetivo devolver --id g_... --salida_json`
