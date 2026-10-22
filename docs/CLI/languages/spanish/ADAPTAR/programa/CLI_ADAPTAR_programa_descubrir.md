<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py adaptar programa descubrir

[Índice del área y verbos disponibles](CLI_ADAPTAR_programa.md).

Enumera los registros de plan e investigación de un grupo de planes y el programa que los contiene. Úselo cuando se conozca el id de un grupo de planes y se necesiten su programa o sus registros hermanos.

Uso: `kaizen.py adaptar programa descubrir [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--entrada_json` | opción | archivo JSON estricto en UTF-8 para entrada estructurada (sin JSON público en línea) |
| `id_del_grupo_de_planes` | campo obligatorio | el grupo de planes cuyos registros de plan e investigación y programa se enumerarán |

Ejemplo: `kaizen.py adaptar programa descubrir --entrada_json request.json --salida_json`
