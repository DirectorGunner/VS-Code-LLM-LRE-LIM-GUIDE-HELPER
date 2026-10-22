<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py adaptar impedimento buscar

[Índice del área y verbos disponibles](CLI_ADAPTAR_impedimento.md).

Busca impedimentos por texto o enumera todos en orden. Úselo antes de abrir un impedimento, para comprobar si el problema del código ya está registrado, o al retomar trabajo bloqueado.

Uso: `kaizen.py adaptar impedimento buscar [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--consulta` | opción | texto de búsqueda; sin él, la búsqueda enumera todos los registros admisibles en orden determinista |
| `--estatus` | opción | conserva únicamente las filas cuyo estado coincide exactamente con este valor. Valores admitidos: abierto \| resuelto \| sustituido. |
| `--límite` | opción | máximo de filas devueltas; al omitirlo se utiliza el valor predeterminado de cada comando |

Ejemplo: `kaizen.py adaptar impedimento buscar --consulta "tema" --salida_json`
