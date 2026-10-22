<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py mejorar caso_de_laboratorio buscar

[Índice del área y verbos disponibles](CLI_MEJORAR_caso_de_laboratorio.md).

Busca casos del laboratorio por texto o estatus exacto, o enumera todos en orden. Úselo antes de crear un caso, para encontrar uno existente, o al elegir los casos que deben cumplir las variantes de un contrato.

Uso: `kaizen.py mejorar caso_de_laboratorio buscar [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--consulta` | opción | texto de búsqueda; sin él, la búsqueda enumera todos los registros admisibles en orden determinista |
| `--estatus` | opción | conserva únicamente las filas cuyo estado coincide exactamente con este valor |
| `--límite` | opción | máximo de filas devueltas; al omitirlo se utiliza el valor predeterminado de cada comando |

Ejemplo: `kaizen.py mejorar caso_de_laboratorio buscar --consulta "tema" --salida_json`
