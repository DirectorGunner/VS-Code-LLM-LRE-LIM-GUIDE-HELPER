<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py gestionar flota inscribir

[Índice del área y verbos disponibles](CLI_GESTIONAR_flota.md).

Registra esta máquina como nodo de la flota con su rol, su nombre visible y sus capacidades. Úselo cuando una máquina se una a la flota como coordinador, trabajador, concentrador o servidor_de_modelos.

Uso: `kaizen.py gestionar flota inscribir [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--entrada_json` | opción | archivo JSON estricto en UTF-8 para entrada estructurada (sin JSON público en línea) |
| `rol` | campo obligatorio | coordinador, trabajador, concentrador o servidor_de_modelos: el rol de este nodo en la flota. Valores admitidos: coordinador \| trabajador \| concentrador \| servidor_de_modelos. |
| `nombre_de_tailnet` | campo opcional | nombre visible de este nodo; el nombre visible de la propia máquina si se omite |
| `capacidades` | campo opcional | un objeto JSON que describe lo que puede ejecutar este nodo |
| `resumen` | campo opcional | por qué se registra el nodo; se registra una línea de referencia si se omite |

Ejemplo: `kaizen.py gestionar flota inscribir --entrada_json request.json --salida_json`
