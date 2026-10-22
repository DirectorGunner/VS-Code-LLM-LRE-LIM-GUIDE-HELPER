<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py gestionar modelo devolver

[Índice del área y verbos disponibles](CLI_GESTIONAR_modelo.md).

Devuelve un punto de conexión de modelo registrado por id con sus carriles, su modelo, su prioridad, su salud y su último sondeo. Úselo al comprobar la configuración o la salud de un punto de conexión.

Uso: `kaizen.py gestionar modelo devolver [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--id` | opción | ID del registro que se leerá o modificará |

Ejemplo: `kaizen.py gestionar modelo devolver --id be_... --salida_json`
