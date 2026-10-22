<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py mejorar laboratorio registrar

[Índice del área y verbos disponibles](CLI_MEJORAR_laboratorio.md).

Establece juntos el dictamen del propietario, sí o no, y la prioridad de una propuesta del laboratorio, separados de la sugerencia del evaluador. Úselo cuando el propietario decida una propuesta después de leer el juicio orientativo del laboratorio.

Uso: `kaizen.py mejorar laboratorio registrar [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--entrada_json` | opción | archivo JSON estricto en UTF-8 para entrada estructurada (sin JSON público en línea) |
| `id` | campo obligatorio | la propuesta que decide este dictamen, obtenida mediante `mejorar laboratorio buscar` |
| `dictamen` | campo obligatorio | sí o no para la decisión sobre la propuesta de laboratorio. Valores admitidos: sí \| no. |
| `prioridad` | campo obligatorio | baja, normal, alta o crítica: la urgencia de actuar según el dictamen. Valores admitidos: baja \| normal \| alta \| crítica. |

Ejemplo: `kaizen.py mejorar laboratorio registrar --entrada_json request.json --salida_json`
