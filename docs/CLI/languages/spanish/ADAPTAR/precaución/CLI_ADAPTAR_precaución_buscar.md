<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py adaptar precaución buscar

[Índice del área y verbos disponibles](CLI_ADAPTAR_precauci%C3%B3n.md).

Busca lecciones de PRECAUCIÓN por texto o estado, donde se realiza el trabajo; toda escritura de PRECAUCIÓN es un verbo de `gestionar precaución`. Úselo antes de trabajar en un área donde pueda repetirse un problema conocido de ejecución del modelo, para leer las lecciones que se aplican.

Uso: `kaizen.py adaptar precaución buscar [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--consulta` | opción | texto de búsqueda; sin él, la búsqueda enumera todos los registros admisibles en orden determinista |
| `--estatus` | opción | conserva únicamente las filas cuyo estado coincide exactamente con este valor |
| `--límite` | opción | máximo de filas devueltas; al omitirlo se utiliza el valor predeterminado de cada comando |

Ejemplo: `kaizen.py adaptar precaución buscar --consulta "tema" --salida_json`
