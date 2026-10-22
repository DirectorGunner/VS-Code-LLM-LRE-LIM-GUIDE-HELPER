<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py gestionar modelo buscar

[Índice del área y verbos disponibles](CLI_GESTIONAR_modelo.md).

Enumera los puntos de conexión de modelos registrados, o los que coinciden con un texto. Úselo al buscar un id de punto de conexión o revisar qué puntos de conexión sirven cada carril.

Uso: `kaizen.py gestionar modelo buscar [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--consulta` | opción | texto de búsqueda; sin él, la búsqueda enumera todos los registros admisibles en orden determinista |
| `--límite` | opción | máximo de filas devueltas; al omitirlo se utiliza el valor predeterminado de cada comando |

Ejemplo: `kaizen.py gestionar modelo buscar --consulta "tema" --salida_json`
