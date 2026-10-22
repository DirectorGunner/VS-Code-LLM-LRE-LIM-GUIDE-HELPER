<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py gestionar perfil buscar

[Índice del área y verbos disponibles](CLI_GESTIONAR_perfil.md).

Enumera los perfiles de modo del propietario con sus modos de permisos y sus raíces de escritura, o los que coinciden con un texto. Úselo al elegir o revisar perfiles.

Uso: `kaizen.py gestionar perfil buscar [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--consulta` | opción | texto de búsqueda; sin él, la búsqueda enumera todos los registros admisibles en orden determinista |
| `--límite` | opción | máximo de filas devueltas; al omitirlo se utiliza el valor predeterminado de cada comando |

Ejemplo: `kaizen.py gestionar perfil buscar --consulta "tema" --salida_json`
