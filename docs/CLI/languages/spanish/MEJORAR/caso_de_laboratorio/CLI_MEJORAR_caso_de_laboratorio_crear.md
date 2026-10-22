<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py mejorar caso_de_laboratorio crear

[Índice del área y verbos disponibles](CLI_MEJORAR_caso_de_laboratorio.md).

Registra un caso del laboratorio: un título y un resumen con una categoría, un alcance, un estatus, una ruta de datos de prueba y un comportamiento esperado en JSON opcionales, contra el que `mejorar laboratorio ejecutar` evalúa las propuestas. Úselo cuando un contrato de tarea necesite un caso concreto que sus variantes deban resolver.

Uso: `kaizen.py mejorar caso_de_laboratorio crear [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--entrada_json` | opción | archivo JSON estricto en UTF-8 para entrada estructurada (sin JSON público en línea) |
| `título` | campo obligatorio | el título del caso de laboratorio |
| `resumen` | campo obligatorio | una descripción concisa de la evidencia registrada |
| `cuerpo` | campo opcional | detalle que respalda el registro |
| `categoría` | campo opcional | la categoría del caso de laboratorio |
| `alcance` | campo opcional | el alcance del caso |
| `estatus` | campo opcional | el estado del caso |
| `ruta` | campo opcional | la ruta del conjunto de datos de prueba |
| `json_esperado` | campo opcional | una cadena codificada en JSON que describe el comportamiento esperado del caso de laboratorio |

Ejemplo: `kaizen.py mejorar caso_de_laboratorio crear --entrada_json request.json --salida_json`
