<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py gestionar vector buscar

[Índice del área y verbos disponibles](CLI_GESTIONAR_vector.md).

Informa el estado de construcción, perfil y capacidad del almacén de vectores de código con sus advertencias, o las filas que coinciden con un texto; no busca en el código. Úselo al comprobar la cobertura vectorial antes de confiar en la búsqueda de vectores de código.

Uso: `kaizen.py gestionar vector buscar [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--consulta` | opción | texto de búsqueda; sin él, la búsqueda enumera todos los registros admisibles en orden determinista |
| `--límite` | opción | máximo de filas devueltas; al omitirlo se utiliza el valor predeterminado de cada comando |

Ejemplo: `kaizen.py gestionar vector buscar --consulta "tema" --salida_json`
