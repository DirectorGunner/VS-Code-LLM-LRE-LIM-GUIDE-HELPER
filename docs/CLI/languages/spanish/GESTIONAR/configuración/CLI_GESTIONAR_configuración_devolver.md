<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py gestionar configuración devolver

[Índice del área y verbos disponibles](CLI_GESTIONAR_configuraci%C3%B3n.md).

Devuelve una generación de configuración registrada por id con cada valor que contenía o, dada una clave de ajuste, el valor de esa clave en cada generación. Úselo al comprobar cuál era antes el valor de un ajuste.

Uso: `kaizen.py gestionar configuración devolver [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--id` | opción | ID del registro que se leerá o modificará |

Ejemplo: `kaizen.py gestionar configuración devolver --id <cfs_... o una clave de configuración> --salida_json`
