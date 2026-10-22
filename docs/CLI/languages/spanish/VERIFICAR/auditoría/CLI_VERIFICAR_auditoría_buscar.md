<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py verificar auditoría buscar

[Índice del área y verbos disponibles](CLI_VERIFICAR_auditor%C3%ADa.md).

Enumera las comprobaciones de auditoría e identifica la ejecución de análisis registrada activa y la última completada, cuyos ids lee `verificar auditoría devolver`. Úselo al buscar la ejecución de análisis más reciente de todo el código para leer sus hallazgos.

Uso: `kaizen.py verificar auditoría buscar [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--consulta` | opción | texto de búsqueda; sin él, la búsqueda enumera todos los registros admisibles en orden determinista |
| `--límite` | opción | máximo de filas devueltas; al omitirlo se utiliza el valor predeterminado de cada comando |

Ejemplo: `kaizen.py verificar auditoría buscar --consulta "tema" --salida_json`
