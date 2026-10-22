<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py adaptar plan buscar

[Índice del área y verbos disponibles](CLI_ADAPTAR_plan.md).

Busca planes por texto o enumera todos en orden. Úselo para localizar el plan al que pertenece un trabajo.

Uso: `kaizen.py adaptar plan buscar [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--consulta` | opción | texto de búsqueda; sin él, la búsqueda enumera todos los registros admisibles en orden determinista |
| `--estatus` | opción | conserva únicamente las filas cuyo estado coincide exactamente con este valor. Valores admitidos: listo \| en_curso \| implementado \| completado \| abandonado. |
| `--límite` | opción | máximo de filas devueltas; al omitirlo se utiliza el valor predeterminado de cada comando |

Ejemplo: `kaizen.py adaptar plan buscar --consulta "tema" --salida_json`
