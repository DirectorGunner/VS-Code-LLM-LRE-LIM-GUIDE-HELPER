<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py alcance objetivo buscar

[Índice del área y verbos disponibles](CLI_ALCANCE_objetivo.md).

Busca objetivos por texto o enumera todos en orden. Úselo para localizar un objetivo existente antes de crear uno o de vincularle trabajo.

Uso: `kaizen.py alcance objetivo buscar [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--consulta` | opción | texto de búsqueda; sin él, la búsqueda enumera todos los registros admisibles en orden determinista |
| `--límite` | opción | máximo de filas devueltas; al omitirlo se utiliza el valor predeterminado de cada comando |

Ejemplo: `kaizen.py alcance objetivo buscar --consulta "tema" --salida_json`
