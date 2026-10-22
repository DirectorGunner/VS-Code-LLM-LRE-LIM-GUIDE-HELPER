<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py gestionar arranque sincronizar

[Índice del área y verbos disponibles](CLI_GESTIONAR_arranque.md).

Registra docs/BOOTSTRAP.md como una generación inmutable de secciones de plantilla, cada una identificando las salidas en las que se genera: por defecto un plan, que se aplica con --aplicar sobre el hash --confirmar_plan del plan o sobre una respuesta del propietario en Alcance que contenga el bloque de selección del plan. Úselo después de editar docs/BOOTSTRAP.md, antes de generar los archivos de instrucciones.

Uso: `kaizen.py gestionar arranque sincronizar [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--aplicar` | opción | registra la generación planificada y actualiza las salidas; acepta --confirmar_plan o autorización mediante --entrada_json, una de las dos |
| `--confirmar_plan` | opción | el hash confirm_plan informado en el paso de planificación; con --aplicar, registra ese plan exacto por confirmación directa del propietario |
| `--entrada_json` | opción | archivo JSON estricto en UTF-8 para entrada estructurada (sin JSON público en línea) |
| `autorización` | campo opcional | aplicar: una lista de exactamente una respuesta de Alcance del propietario o conjunta como qa_id más content_hash, cuya pregunta o respuesta contenga el bloque kaizen-selection del plan; la alternativa a --confirmar_plan |

Ejemplo: `kaizen.py gestionar arranque sincronizar --salida_json`
