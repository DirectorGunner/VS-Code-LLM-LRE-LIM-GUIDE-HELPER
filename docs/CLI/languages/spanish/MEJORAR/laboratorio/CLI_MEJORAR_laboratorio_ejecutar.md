<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py mejorar laboratorio ejecutar

[Índice del área y verbos disponibles](CLI_MEJORAR_laboratorio.md).

Pide al backend de texto configurado que evalúe las propuestas de un contrato contra sus casos del laboratorio, 50 como máximo o el límite indicado, opcionalmente de una sola categoría, y guarda un sí o no orientativo por propuesta con la prioridad más fuerte que sugirió algún caso. Nunca cambia el estatus de una propuesta ni el dictamen del propietario. Úselo después de proponer variantes para un contrato, para obtener la opinión del evaluador antes de que decida el propietario.

Uso: `kaizen.py mejorar laboratorio ejecutar [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--entrada_json` | opción | archivo JSON estricto en UTF-8 para entrada estructurada (sin JSON público en línea) |
| `--límite` | opción | cantidad de casos de laboratorio con los que evaluar; 50 si se omite |
| `contrato` | campo obligatorio | el contrato de tarea (la firma) al que sirve este trabajo |
| `categoría` | campo opcional | evalúa únicamente con casos de laboratorio de esta categoría |
| `límite` | campo opcional | cantidad de casos de laboratorio con los que evaluar; el mismo límite que --límite, nunca ambos |

Ejemplo: `kaizen.py mejorar laboratorio ejecutar --entrada_json request.json --salida_json`
