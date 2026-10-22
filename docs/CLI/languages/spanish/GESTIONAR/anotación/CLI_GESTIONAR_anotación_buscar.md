<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py gestionar anotación buscar

[Índice del área y verbos disponibles](CLI_GESTIONAR_anotaci%C3%B3n.md).

Busca anotaciones por texto o enumera todas en orden. Úselo antes de administrar un registro o un archivo, para ver qué se observó allí antes.

Uso: `kaizen.py gestionar anotación buscar [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--consulta` | opción | texto de búsqueda; sin él, la búsqueda enumera todos los registros admisibles en orden determinista |
| `--límite` | opción | máximo de filas devueltas; al omitirlo se utiliza el valor predeterminado de cada comando |

Ejemplo: `kaizen.py gestionar anotación buscar --consulta "tema" --salida_json`
