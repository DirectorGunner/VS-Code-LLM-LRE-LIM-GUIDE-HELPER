<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py gestionar flota buscar

[Índice del área y verbos disponibles](CLI_GESTIONAR_flota.md).

Enumera la lista de nodos de la flota, o los nodos que coinciden con un texto. Úselo al buscar un id de nodo o comprobar qué máquinas están registradas.

Uso: `kaizen.py gestionar flota buscar [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--consulta` | opción | texto de búsqueda; sin él, la búsqueda enumera todos los registros admisibles en orden determinista |
| `--límite` | opción | máximo de filas devueltas; al omitirlo se utiliza el valor predeterminado de cada comando |

Ejemplo: `kaizen.py gestionar flota buscar --consulta "tema" --salida_json`
