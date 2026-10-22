<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py gestionar vector depurar

[Índice del área y verbos disponibles](CLI_GESTIONAR_vector.md).

Elimina las filas de incrustación y de estado de un perfil vectorial inactivo; se rechaza el perfil activo. Úselo cuando los vectores de un perfil de incrustación sustituido ya no se necesiten.

Uso: `kaizen.py gestionar vector depurar [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--entrada_json` | opción | archivo JSON estricto en UTF-8 para entrada estructurada (sin JSON público en línea) |
| `id_de_perfil` | campo obligatorio | el perfil cuyas filas de vectores y estado se eliminan, tal como lo identifica el bloque build de `gestionar vector buscar` o known_profiles de un rechazo; se rechaza el perfil activo |

Ejemplo: `kaizen.py gestionar vector depurar --entrada_json request.json --salida_json`
