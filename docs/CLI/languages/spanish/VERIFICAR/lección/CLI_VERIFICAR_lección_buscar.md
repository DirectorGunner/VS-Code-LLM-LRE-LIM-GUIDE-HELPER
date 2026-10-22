<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py verificar lección buscar

[Índice del área y verbos disponibles](CLI_VERIFICAR_lecci%C3%B3n.md).

Busca LECCIONES por texto o estado exacto, o enumera todas en orden. Úselo antes de promover un APRENDIZAJE, para encontrar una lección que repita, o al revisar las lecciones que esperan al propietario.

Uso: `kaizen.py verificar lección buscar [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--consulta` | opción | texto de búsqueda; sin él, la búsqueda enumera todos los registros admisibles en orden determinista |
| `--estatus` | opción | conserva únicamente las filas cuyo estado coincide exactamente con este valor |
| `--límite` | opción | máximo de filas devueltas; al omitirlo se utiliza el valor predeterminado de cada comando |

Ejemplo: `kaizen.py verificar lección buscar --consulta "tema" --salida_json`
