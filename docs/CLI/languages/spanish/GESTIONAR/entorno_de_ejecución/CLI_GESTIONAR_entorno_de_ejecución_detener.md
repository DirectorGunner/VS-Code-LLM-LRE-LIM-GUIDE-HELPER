<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py gestionar entorno_de_ejecución detener

[Índice del área y verbos disponibles](CLI_GESTIONAR_entorno_de_ejecuci%C3%B3n.md).

Detiene el entorno de ejecución local administrado de ComfyUI e informa que se detuvo solo cuando su proceso ha desaparecido. Úselo cuando termine el trabajo de generación y deba liberarse la memoria del entorno.

Uso: `kaizen.py gestionar entorno_de_ejecución detener [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--entrada_json` | opción | archivo JSON estricto en UTF-8 para entrada estructurada (sin JSON público en línea) |
| `punto_de_conexión` | campo opcional | punto de conexión local de ComfyUI; si se omite, KAIZEN_COMFYUI_URL y luego http://127.0.0.1:8188 |
| `tiempo_límite` | campo opcional | segundos de espera para que responda el entorno de ejecución; 120 si se omite |

Ejemplo: `kaizen.py gestionar entorno_de_ejecución detener --entrada_json request.json --salida_json`
