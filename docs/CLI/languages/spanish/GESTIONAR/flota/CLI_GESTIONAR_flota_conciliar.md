<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py gestionar flota conciliar

[Índice del área y verbos disponibles](CLI_GESTIONAR_flota.md).

Obtiene los registros de flota del concentrador y los concilia con los de esta máquina, o con acción depurar determina qué nodos quedaron obsoletos por la antigüedad de su latido, o con acción estado informa el estado de la flota sin escribir. Úselo después de que cambie el concentrador o cuando una máquina deje de responder.

Uso: `kaizen.py gestionar flota conciliar [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--entrada_json` | opción | archivo JSON estricto en UTF-8 para entrada estructurada (sin JSON público en línea) |
| `acción` | campo opcional | conciliar, depurar o estado; conciliar si se omite. Valores admitidos: conciliar \| depurar \| estado. |
| `remoto_del_nodo_central` | campo opcional | remoto de Git del que se obtiene contenido durante una conciliación; el remoto del entorno si se omite |
| `caduca_tras_s` | campo opcional | segundos sin latido antes de que sweep considere desactualizado un nodo |
| `margen_de_desfase_s` | campo opcional | segundos de desfase de reloj que sweep permite antes de considerar desactualizado un latido |
| `resumen` | campo opcional | por qué se ejecuta la conciliación; se registra una línea de referencia si se omite |

Ejemplo: `kaizen.py gestionar flota conciliar --entrada_json request.json --salida_json`
