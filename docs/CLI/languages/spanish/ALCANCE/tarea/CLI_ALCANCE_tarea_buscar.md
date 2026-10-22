<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py alcance tarea buscar

[Índice del área y verbos disponibles](CLI_ALCANCE_tarea.md).

Busca tareas por texto o enumera las tareas de un plan o registro de investigación con --plan. Úselo para localizar una tarea antes de revisarla, eliminarla o reordenarla.

Uso: `kaizen.py alcance tarea buscar [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--consulta` | opción | texto de búsqueda; sin él, la búsqueda enumera todos los registros admisibles en orden determinista |
| `--plan` | opción | id exacto del plan o registro de investigación al que pertenece; limita la búsqueda a sus elementos |
| `--límite` | opción | máximo de filas devueltas; al omitirlo se utiliza el valor predeterminado de cada comando |

Ejemplo: `kaizen.py alcance tarea buscar --consulta "tema" --salida_json`
