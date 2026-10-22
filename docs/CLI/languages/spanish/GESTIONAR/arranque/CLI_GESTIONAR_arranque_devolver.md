<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py gestionar arranque devolver

[Índice del área y verbos disponibles](CLI_GESTIONAR_arranque.md).

Devuelve una generación de arranque registrada por id con sus secciones de plantilla y las salidas en las que se genera cada una. Úselo al inspeccionar lo que registró una sincronización de arranque.

Uso: `kaizen.py gestionar arranque devolver [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--id` | opción | ID del registro que se leerá o modificará |

Ejemplo: `kaizen.py gestionar arranque devolver --id ID --salida_json`
