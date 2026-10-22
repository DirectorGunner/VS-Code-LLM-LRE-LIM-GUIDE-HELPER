<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py adaptar objetivo buscar

[Índice del área y verbos disponibles](CLI_ADAPTAR_objetivo.md).

Busca objetivos por texto o enumera todos en orden. Úselo para localizar el objetivo al que pertenece un trabajo.

Uso: `kaizen.py adaptar objetivo buscar [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--consulta` | opción | texto de búsqueda; sin él, la búsqueda enumera todos los registros admisibles en orden determinista |
| `--límite` | opción | máximo de filas devueltas; al omitirlo se utiliza el valor predeterminado de cada comando |

Ejemplo: `kaizen.py adaptar objetivo buscar --consulta "tema" --salida_json`
