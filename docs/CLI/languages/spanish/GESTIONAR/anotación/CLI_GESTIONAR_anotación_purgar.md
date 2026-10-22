<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py gestionar anotación purgar

[Índice del área y verbos disponibles](CLI_GESTIONAR_anotaci%C3%B3n.md).

Elimina las anotaciones indicadas, dadas como una lista de ids; es la única forma de eliminar una nota. Úselo solo cuando el propietario pida eliminar esas notas.

Uso: `kaizen.py gestionar anotación purgar [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--entrada_json` | opción | archivo JSON estricto en UTF-8 para entrada estructurada (sin JSON público en línea) |
| `ids_de_anotaciones` | campo obligatorio | las notas que se eliminarán, como una lista no vacía de ids |

Ejemplo: `kaizen.py gestionar anotación purgar --entrada_json request.json --salida_json`
