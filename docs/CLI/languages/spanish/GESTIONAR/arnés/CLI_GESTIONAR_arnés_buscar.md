<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py gestionar arnés buscar

[Índice del área y verbos disponibles](CLI_GESTIONAR_arn%C3%A9s.md).

Busca arneses registrados por texto o los enumera en orden. Úselo al consultar qué arneses están registrados.

Uso: `kaizen.py gestionar arnés buscar [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--consulta` | opción | texto de búsqueda; sin él, la búsqueda enumera todos los registros admisibles en orden determinista |
| `--límite` | opción | máximo de filas devueltas; al omitirlo se utiliza el valor predeterminado de cada comando |

Ejemplo: `kaizen.py gestionar arnés buscar --consulta "tema" --salida_json`
