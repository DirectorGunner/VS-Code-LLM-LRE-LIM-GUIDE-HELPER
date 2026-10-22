<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py gestionar sesión_kaizen modificar

[Índice del área y verbos disponibles](CLI_GESTIONAR_sesi%C3%B3n_kaizen.md).

Establece las columnas de una sesión de Kaizen que el propietario puede fijar: su estado en cerrado o cancelado, o su calificación. Úselo cuando el propietario cierre, cancele o califique una sesión.

Uso: `kaizen.py gestionar sesión_kaizen modificar [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--entrada_json` | opción | archivo JSON estricto en UTF-8 para entrada estructurada (sin JSON público en línea) |
| `por_id_de_sesión` | campo obligatorio | la sesión cuyas columnas modificables por el propietario cambian |
| `cambiar_estado` | campo opcional | cerrado\|cancelado; los estados de sesión que puede establecer un comando. Valores admitidos: cerrado \| cancelado. |
| `cambiar_calificación` | campo opcional | insuficiente\|aceptable\|excelente, o limpiar para eliminar la calificación. Valores admitidos: insuficiente \| aceptable \| excelente \| limpiar. |

Ejemplo: `kaizen.py gestionar sesión_kaizen modificar --entrada_json mutate.json --salida_json`
