<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py gestionar precaución purgar

[Índice del área y verbos disponibles](CLI_GESTIONAR_precauci%C3%B3n.md).

Elimina las PRECAUCIONES indicadas con sus revisiones y sus vínculos con sesiones, sin copia de seguridad. Úselo solo cuando el propietario pida eliminar esas PRECAUCIONES.

Uso: `kaizen.py gestionar precaución purgar [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--entrada_json` | opción | archivo JSON estricto en UTF-8 para entrada estructurada (sin JSON público en línea) |
| `ids_de_precauciones` | campo obligatorio | las PRECAUCIONES que se eliminarán junto con sus revisiones y adjuntos de sesión, como una lista no vacía de ids |

Ejemplo: `kaizen.py gestionar precaución purgar --entrada_json request.json --salida_json`
