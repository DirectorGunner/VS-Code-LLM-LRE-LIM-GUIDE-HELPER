<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py gestionar evidencia buscar

[Índice del área y verbos disponibles](CLI_GESTIONAR_evidencia.md).

Enumera la evidencia conservada, primero la más reciente: comprobantes, casos y ejecuciones, opcionalmente de una sola clase o que coincida con un texto. Úselo al buscar la evidencia detrás de una comprobación, una revisión o una investigación.

Uso: `kaizen.py gestionar evidencia buscar [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--consulta` | opción | texto de búsqueda; sin él, la búsqueda enumera todos los registros admisibles en orden determinista |
| `--clase` | opción | limita la evidencia conservada a receipt, case o run |
| `--límite` | opción | máximo de filas devueltas; al omitirlo se utiliza el valor predeterminado de cada comando |

Ejemplo: `kaizen.py gestionar evidencia buscar --consulta "tema" --salida_json`
