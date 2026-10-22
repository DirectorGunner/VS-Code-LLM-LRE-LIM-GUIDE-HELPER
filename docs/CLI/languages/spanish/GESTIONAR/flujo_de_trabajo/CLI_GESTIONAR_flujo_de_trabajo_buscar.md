<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py gestionar flujo_de_trabajo buscar

[Índice del área y verbos disponibles](CLI_GESTIONAR_flujo_de_trabajo.md).

Enumera los flujos de trabajo registrados, o los que coinciden con un texto. Úselo al buscar un id de flujo de trabajo para ejecutar o inspeccionar.

Uso: `kaizen.py gestionar flujo_de_trabajo buscar [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--consulta` | opción | texto de búsqueda; sin él, la búsqueda enumera todos los registros admisibles en orden determinista |
| `--límite` | opción | máximo de filas devueltas; al omitirlo se utiliza el valor predeterminado de cada comando |

Ejemplo: `kaizen.py gestionar flujo_de_trabajo buscar --consulta "tema" --salida_json`
