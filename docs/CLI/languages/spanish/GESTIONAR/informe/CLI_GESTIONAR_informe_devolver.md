<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py gestionar informe devolver

[Índice del área y verbos disponibles](CLI_GESTIONAR_informe.md).

Devuelve el id, la clase, el alcance, la ruta, el resumen y el hash de un informe guardado; su contenido está en el archivo de esa ruta. Úselo cuando se cite un informe por id.

Uso: `kaizen.py gestionar informe devolver [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--id` | opción | ID del registro que se leerá o modificará |

Ejemplo: `kaizen.py gestionar informe devolver --id <id-de-informe-generado> --salida_json`
