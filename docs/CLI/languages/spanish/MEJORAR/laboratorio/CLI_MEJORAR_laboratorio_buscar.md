<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py mejorar laboratorio buscar

[Índice del área y verbos disponibles](CLI_MEJORAR_laboratorio.md).

Enumera las propuestas del laboratorio, primero las de mayor prioridad y luego las más antiguas, con los dictámenes del propietario y del evaluador, o las que coinciden con un texto o un estatus exacto. Úselo al elegir qué propuesta evaluar, decidir o promover.

Uso: `kaizen.py mejorar laboratorio buscar [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--consulta` | opción | texto de búsqueda; sin él, la búsqueda enumera todos los registros admisibles en orden determinista |
| `--estatus` | opción | conserva únicamente las filas cuyo estado coincide exactamente con este valor |
| `--límite` | opción | máximo de filas devueltas; al omitirlo se utiliza el valor predeterminado de cada comando |

Ejemplo: `kaizen.py mejorar laboratorio buscar --consulta "tema" --salida_json`
