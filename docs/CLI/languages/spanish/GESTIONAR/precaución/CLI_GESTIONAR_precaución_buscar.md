<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py gestionar precaución buscar

[Índice del área y verbos disponibles](CLI_GESTIONAR_precauci%C3%B3n.md).

Busca PRECAUCIONES por texto o estado exacto, o enumera todas en orden. Úselo al revisar las lecciones que protegen el trabajo o al buscar una que revisar.

Uso: `kaizen.py gestionar precaución buscar [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--consulta` | opción | texto de búsqueda; sin él, la búsqueda enumera todos los registros admisibles en orden determinista |
| `--estatus` | opción | conserva únicamente las filas cuyo estado coincide exactamente con este valor |
| `--límite` | opción | máximo de filas devueltas; al omitirlo se utiliza el valor predeterminado de cada comando |

Ejemplo: `kaizen.py gestionar precaución buscar --consulta "tema" --salida_json`
