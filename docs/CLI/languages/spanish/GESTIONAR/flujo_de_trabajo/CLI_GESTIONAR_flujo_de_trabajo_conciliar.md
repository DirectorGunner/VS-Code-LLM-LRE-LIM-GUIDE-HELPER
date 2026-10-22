<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py gestionar flujo_de_trabajo conciliar

[Índice del área y verbos disponibles](CLI_GESTIONAR_flujo_de_trabajo.md).

Sondea el punto de conexión de ComfyUI y valida cada grafo de flujo de trabajo registrado contra su inventario de nodos activo, e informa cada grafo que el servidor rechaza. Úselo después de actualizar ComfyUI o sus nodos personalizados.

Uso: `kaizen.py gestionar flujo_de_trabajo conciliar [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--entrada_json` | opción | archivo JSON estricto en UTF-8 para entrada estructurada (sin JSON público en línea) |
| `punto_de_conexión` | campo opcional | punto de conexión local de ComfyUI; si se omite, KAIZEN_COMFYUI_URL y luego http://127.0.0.1:8188 |
| `tiempo_límite_del_sondeo` | campo opcional | segundos de espera para el sondeo del punto de conexión |

Ejemplo: `kaizen.py gestionar flujo_de_trabajo conciliar --entrada_json request.json --salida_json`
