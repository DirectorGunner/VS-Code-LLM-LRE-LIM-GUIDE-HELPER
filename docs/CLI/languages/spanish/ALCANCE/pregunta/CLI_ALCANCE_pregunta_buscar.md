<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py alcance pregunta buscar

[Índice del área y verbos disponibles](CLI_ALCANCE_pregunta.md).

Enumera las preguntas formuladas a un objetivo, programa, plan o registro de investigación, o busca preguntas por texto o estado. Úselo al revisar lo que sigue abierto en un registro antes de seguir definiendo el alcance.

Uso: `kaizen.py alcance pregunta buscar [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--consulta` | opción | texto de búsqueda; sin él, la búsqueda enumera todos los registros admisibles en orden determinista |
| `--estatus` | opción | conserva únicamente las filas cuyo estado coincide exactamente con este valor |
| `--id` | opción | id exacto de objetivo, programa, plan o investigación; enumera las preguntas formuladas a ese registro |
| `--límite` | opción | máximo de filas devueltas; al omitirlo se utiliza el valor predeterminado de cada comando |

Ejemplo: `kaizen.py alcance pregunta buscar --id <g_..., prg_... o p_...> --salida_json`
