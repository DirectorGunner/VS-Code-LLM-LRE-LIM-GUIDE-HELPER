<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py gestionar modelo purgar

[Índice del área y verbos disponibles](CLI_GESTIONAR_modelo.md).

Elimina por id un punto de conexión remoto de modelo registrado. Úselo cuando se retire un punto de conexión.

Uso: `kaizen.py gestionar modelo purgar [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--id` | opción | ID del registro que se leerá o modificará |

Ejemplo: `kaizen.py gestionar modelo purgar --id be_... --salida_json`
