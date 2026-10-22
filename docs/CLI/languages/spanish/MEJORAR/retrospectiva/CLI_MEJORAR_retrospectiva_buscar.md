<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py mejorar retrospectiva buscar

[Índice del área y verbos disponibles](CLI_MEJORAR_retrospectiva.md).

Busca retrospectivas por texto o las enumera en orden. Úselo antes de abrir una retrospectiva sobre un registro, para continuar una existente en lugar de comenzar otra.

Uso: `kaizen.py mejorar retrospectiva buscar [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--consulta` | opción | texto de búsqueda; sin él, la búsqueda enumera todos los registros admisibles en orden determinista |
| `--límite` | opción | máximo de filas devueltas; al omitirlo se utiliza el valor predeterminado de cada comando |

Ejemplo: `kaizen.py mejorar retrospectiva buscar --consulta "tema" --salida_json`
