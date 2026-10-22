<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py gestionar flujo_de_trabajo inscribir

[Índice del área y verbos disponibles](CLI_GESTIONAR_flujo_de_trabajo.md).

Registra un archivo JSON de grafo de prompt de ComfyUI como artefacto de flujo de trabajo con hash después de comprobar que se analiza correctamente, opcionalmente vinculado a una tarea. Úselo cuando un nuevo flujo de trabajo de imagen o de medios deba poder ejecutarse.

Uso: `kaizen.py gestionar flujo_de_trabajo inscribir [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--entrada_json` | opción | archivo JSON estricto en UTF-8 para entrada estructurada (sin JSON público en línea) |
| `ruta` | campo obligatorio | ruta del repositorio al JSON de instrucciones de ComfyUI, que debe ser un objeto JSON |
| `resumen` | campo opcional | lo que produce el grafo; se registra una línea de referencia si se omite |
| `cuerpo` | campo opcional | notas más extensas almacenadas con el artefacto |
| `id_de_tarea` | campo opcional | la tarea a la que pertenece este grafo |

Ejemplo: `kaizen.py gestionar flujo_de_trabajo inscribir --entrada_json request.json --salida_json`
