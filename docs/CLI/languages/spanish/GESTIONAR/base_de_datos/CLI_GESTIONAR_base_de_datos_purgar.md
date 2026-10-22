<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py gestionar base_de_datos purgar

[Índice del área y verbos disponibles](CLI_GESTIONAR_base_de_datos.md).

Planifica la eliminación de los registros raíz indicados, o aplica exactamente ese plan guardado una vez confirmado su plan_sha256. Úselo cuando el propietario pida eliminar registros concretos de la base de datos de control.

Uso: `kaizen.py gestionar base_de_datos purgar [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--entrada_json` | opción | archivo JSON estricto en UTF-8 para entrada estructurada (sin JSON público en línea) |
| `acción` | campo obligatorio | planificar\|aplicar. planificar lee los destinos y devuelve un plan guardado; aplicar acepta ese plan guardado completo con confirmar_plan igual a su plan_sha256. Valores admitidos: planificar \| aplicar. |
| `destinos` | campo opcional | planificar: una lista de objetos con table y record_ids que identifican los registros raíz comunes que se purgarán |
| `confirmar_plan` | campo opcional | aplicar: el plan_sha256 del plan guardado que se aplica |

Ejemplo: `kaizen.py gestionar base_de_datos purgar --entrada_json request.json --salida_json`
