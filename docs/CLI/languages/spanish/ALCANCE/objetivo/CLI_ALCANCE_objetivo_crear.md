<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py alcance objetivo crear

[Índice del área y verbos disponibles](CLI_ALCANCE_objetivo.md).

Crea un objetivo: una declaración duradera de la intención del usuario, con alcance, supuestos y criterios de aceptación opcionales, que enumera los planes, programas y registros de investigación que componen su trabajo. Úselo cuando el usuario declare un resultado que abarque uno o más planes y deba sobrevivir a cualquier sesión.

Uso: `kaizen.py alcance objetivo crear [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--entrada_json` | opción | archivo JSON estricto en UTF-8 para entrada estructurada (sin JSON público en línea) |
| `título` | campo obligatorio | nombre del objetivo en una línea |
| `resumen` | campo obligatorio | lo que logra el objetivo |
| `texto_del_objetivo` | campo obligatorio | la declaración de intención |
| `texto_del_alcance` | campo opcional | lo que abarca y excluye el objetivo |
| `supuestos` | campo opcional | los supuestos en los que se basa el objetivo |
| `criterios_de_aceptación` | campo opcional | los criterios verificables que completan el objetivo |
| `ids_de_trabajos` | campo opcional | los ids de los planes, programas y registros de investigación que componen el trabajo del objetivo, como un arreglo; todos deben existir. Al revisar, se utiliza la lista actual si se omite |

Ejemplo: `kaizen.py alcance objetivo crear --entrada_json request.json --salida_json`
