<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py adaptar tarea buscar

[Índice del área y verbos disponibles](CLI_ADAPTAR_tarea.md).

Busca tareas por texto o enumera las tareas de un plan o registro de investigación con --plan, en su orden; --estatus conserva las tareas de un estado, como las siguientes listas, filtradas antes de que --límite las cuente. Úselo para localizar una tarea, encontrar las siguientes tareas listas o revisar la lista de tareas de un plan.

Uso: `kaizen.py adaptar tarea buscar [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--consulta` | opción | texto de búsqueda; sin él, la búsqueda enumera todos los registros admisibles en orden determinista |
| `--plan` | opción | id exacto del plan o registro de investigación al que pertenece; limita la búsqueda a sus elementos |
| `--estatus` | opción | conserva únicamente las filas cuyo estado coincide exactamente con este valor. Valores admitidos: listo \| completado \| abandonado. |
| `--límite` | opción | máximo de filas devueltas; al omitirlo se utiliza el valor predeterminado de cada comando |

Ejemplo: `kaizen.py adaptar tarea buscar --consulta "tema" --salida_json`
