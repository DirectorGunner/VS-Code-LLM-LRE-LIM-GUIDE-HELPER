<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py gestionar entorno_de_ejecución iniciar

[Índice del área y verbos disponibles](CLI_GESTIONAR_entorno_de_ejecuci%C3%B3n.md).

Inicia el entorno de ejecución local administrado de ComfyUI como un único proceso desacoplado de bucle local, registra su id de proceso y su archivo de registro, y espera hasta el tiempo límite a que responda; se rechaza un entorno que ya está en ejecución. Úselo antes de ejecutar un flujo de trabajo de ComfyUI cuando el entorno no esté activo.

Uso: `kaizen.py gestionar entorno_de_ejecución iniciar [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--entrada_json` | opción | archivo JSON estricto en UTF-8 para entrada estructurada (sin JSON público en línea) |
| `punto_de_conexión` | campo opcional | punto de conexión local de ComfyUI; si se omite, KAIZEN_COMFYUI_URL y luego http://127.0.0.1:8188 |
| `tiempo_límite` | campo opcional | segundos de espera para que responda el entorno de ejecución; 120 si se omite |

Ejemplo: `kaizen.py gestionar entorno_de_ejecución iniciar --entrada_json request.json --salida_json`
