<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py gestionar flota devolver

[Índice del área y verbos disponibles](CLI_GESTIONAR_flota.md).

Devuelve un nodo de la lista de la flota por id de nodo. Úselo cuando se necesiten el rol, las capacidades o el último latido de un nodo.

Uso: `kaizen.py gestionar flota devolver [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--id` | opción | ID del registro que se leerá o modificará |

Ejemplo: `kaizen.py gestionar flota devolver --id <id-de-nodo> --salida_json`
