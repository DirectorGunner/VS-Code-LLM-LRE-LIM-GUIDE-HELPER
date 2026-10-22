<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py gestionar habilidades buscar

[Índice del área y verbos disponibles](CLI_GESTIONAR_habilidades.md).

Informa el estado de validación y de enlaces de cada habilidad del almacén en los anfitriones, o solo de las habilidades indicadas. Úselo al comprobar qué habilidades son válidas y están enlazadas.

Uso: `kaizen.py gestionar habilidades buscar [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--consulta` | opción | texto de búsqueda; sin él, la búsqueda enumera todos los registros admisibles en orden determinista |
| `--límite` | opción | máximo de filas devueltas; al omitirlo se utiliza el valor predeterminado de cada comando |

Ejemplo: `kaizen.py gestionar habilidades buscar --consulta "tema" --salida_json`
