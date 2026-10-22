<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py adaptar aprendizaje buscar

[Índice del área y verbos disponibles](CLI_ADAPTAR_aprendizaje.md).

Busca registros de APRENDIZAJE por texto o estatus. Úselo antes de registrar un problema de desempeño del modelo, para encontrar un registro existente que repita, o al revisar las lecciones abiertas.

Uso: `kaizen.py adaptar aprendizaje buscar [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--consulta` | opción | texto de búsqueda; sin él, la búsqueda enumera todos los registros admisibles en orden determinista |
| `--estatus` | opción | conserva únicamente las filas cuyo estado coincide exactamente con este valor |
| `--límite` | opción | máximo de filas devueltas; al omitirlo se utiliza el valor predeterminado de cada comando |

Ejemplo: `kaizen.py adaptar aprendizaje buscar --consulta "tema" --salida_json`
