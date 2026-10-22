<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py mejorar retrospectiva purgar

[Índice del área y verbos disponibles](CLI_MEJORAR_retrospectiva.md).

Elimina las retrospectivas indicadas sin copia de seguridad; se rechaza una versión cuyo reemplazo no se indique también, de modo que una cadena se purga entera desde la versión indicada en adelante. Úselo solo cuando el propietario pida eliminar esas retrospectivas.

Uso: `kaizen.py mejorar retrospectiva purgar [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--entrada_json` | opción | archivo JSON estricto en UTF-8 para entrada estructurada (sin JSON público en línea) |
| `ids_de_retrospectivas` | campo obligatorio | las retrospectivas que se eliminarán, como una lista no vacía de ids; también debe indicarse el reemplazo de cada retrospectiva nombrada |

Ejemplo: `kaizen.py mejorar retrospectiva purgar --entrada_json request.json --salida_json`
