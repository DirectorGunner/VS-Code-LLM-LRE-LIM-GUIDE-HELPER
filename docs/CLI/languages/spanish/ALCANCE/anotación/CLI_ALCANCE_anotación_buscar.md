<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py alcance anotación buscar

[Índice del área y verbos disponibles](CLI_ALCANCE_anotaci%C3%B3n.md).

Busca anotaciones por texto, o devuelve las notas más cercanas a un id de objetivo, plan o tarea subiendo por la jerarquía de trabajo, o a una posición de código dada como ruta o ruta:línea. Úselo antes de definir el alcance del trabajo sobre un registro o un archivo, para ver qué se observó allí antes.

Uso: `kaizen.py alcance anotación buscar [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--consulta` | opción | texto de búsqueda; sin él, la búsqueda enumera todos los registros admisibles en orden determinista |
| `--límite` | opción | máximo de filas devueltas; al omitirlo se utiliza el valor predeterminado de cada comando |
| `--id` | opción | un id de objetivo, plan o tarea; se devuelven las notas más cercanas a esa posición al ascender por la jerarquía de trabajo |
| `--coincidencia` | opción | una posición de código como ruta o ruta:línea; se devuelven las notas más cercanas a esa posición |

Ejemplo: `kaizen.py alcance anotación buscar --consulta "tema" --salida_json`
