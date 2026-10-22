<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py gestionar flujo_de_trabajo devolver

[Índice del área y verbos disponibles](CLI_GESTIONAR_flujo_de_trabajo.md).

Devuelve un flujo de trabajo registrado por id con su ruta, su hash y sus notas. Úselo al inspeccionar un flujo de trabajo antes de ejecutarlo.

Uso: `kaizen.py gestionar flujo_de_trabajo devolver [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--id` | opción | ID del registro que se leerá o modificará |

Ejemplo: `kaizen.py gestionar flujo_de_trabajo devolver --id gen_... --salida_json`
