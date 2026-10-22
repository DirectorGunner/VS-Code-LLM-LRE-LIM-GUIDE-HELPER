<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py mejorar laboratorio proponer

[Índice del área y verbos disponibles](CLI_MEJORAR_laboratorio.md).

Registra una variante candidata de un contrato de tarea como propuesta de mejora, con estatus proposed y sin dictamen ni prioridad; no se aplica nada. Úselo cuando una idea para realizar mejor la tarea de un contrato deba evaluarse contra los casos del laboratorio.

Uso: `kaizen.py mejorar laboratorio proponer [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--entrada_json` | opción | archivo JSON estricto en UTF-8 para entrada estructurada (sin JSON público en línea) |
| `contrato` | campo obligatorio | el contrato de tarea (la firma) al que sirve este trabajo |
| `título` | campo obligatorio | nombre de una línea para la variante candidata |
| `resumen` | campo obligatorio | lo que modifica la variante |
| `cuerpo` | campo opcional | el texto de la variante que lee el evaluador |

Ejemplo: `kaizen.py mejorar laboratorio proponer --entrada_json request.json --salida_json`
