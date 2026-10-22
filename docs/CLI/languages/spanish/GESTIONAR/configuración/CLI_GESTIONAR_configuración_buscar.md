<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py gestionar configuración buscar

[Índice del área y verbos disponibles](CLI_GESTIONAR_configuraci%C3%B3n.md).

Enumera las generaciones de configuración registradas, primero la más reciente. Úselo al elegir una generación para leer o comparar.

Uso: `kaizen.py gestionar configuración buscar [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--consulta` | opción | texto de búsqueda; sin él, la búsqueda enumera todos los registros admisibles en orden determinista |
| `--límite` | opción | máximo de filas devueltas; al omitirlo se utiliza el valor predeterminado de cada comando |

Ejemplo: `kaizen.py gestionar configuración buscar --consulta "tema" --salida_json`
