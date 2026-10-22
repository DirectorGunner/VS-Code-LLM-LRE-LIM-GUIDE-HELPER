<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py alcance fuente buscar

[Índice del área y verbos disponibles](CLI_ALCANCE_fuente.md).

Busca evaluaciones de fuentes por texto o enumera todas en orden. Úselo antes de evaluar una fuente, para ver si ella o una versión anterior ya está registrada.

Uso: `kaizen.py alcance fuente buscar [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--consulta` | opción | texto de búsqueda; sin él, la búsqueda enumera todos los registros admisibles en orden determinista |
| `--límite` | opción | máximo de filas devueltas; al omitirlo se utiliza el valor predeterminado de cada comando |

Ejemplo: `kaizen.py alcance fuente buscar --consulta "tema" --salida_json`
