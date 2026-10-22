<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py alcance investigación buscar

[Índice del área y verbos disponibles](CLI_ALCANCE_investigaci%C3%B3n.md).

Busca registros de investigación por texto o enumera todos en orden. Úselo para localizar investigación existente antes de crear más.

Uso: `kaizen.py alcance investigación buscar [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--consulta` | opción | texto de búsqueda; sin él, la búsqueda enumera todos los registros admisibles en orden determinista |
| `--estatus` | opción | conserva únicamente las filas cuyo estado coincide exactamente con este valor. Valores admitidos: listo \| en_curso \| implementado \| completado \| abandonado. |
| `--límite` | opción | máximo de filas devueltas; al omitirlo se utiliza el valor predeterminado de cada comando |

Ejemplo: `kaizen.py alcance investigación buscar --consulta "tema" --salida_json`
