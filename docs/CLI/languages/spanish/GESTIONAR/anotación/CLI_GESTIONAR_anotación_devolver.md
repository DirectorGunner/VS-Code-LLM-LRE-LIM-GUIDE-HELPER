<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py gestionar anotación devolver

[Índice del área y verbos disponibles](CLI_GESTIONAR_anotaci%C3%B3n.md).

Devuelve una anotación por id con su destino, su nota, su capa propietaria y sus líneas de código. Úselo cuando una fila de búsqueda, un informe u otro registro mencione una anotación y se necesite su nota completa.

Uso: `kaizen.py gestionar anotación devolver [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--id` | opción | ID del registro que se leerá o modificará |

Ejemplo: `kaizen.py gestionar anotación devolver --id ann_... --salida_json`
