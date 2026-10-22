<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py gestionar habilidades conciliar

[Índice del área y verbos disponibles](CLI_GESTIONAR_habilidades.md).

Planifica, o aplica sobre el hash del plan confirmado, la instantánea validada del contexto de habilidades del almacén en la base de datos de control, e informa si cada interfaz de anfitrión contiene el mismo conjunto de enlaces. Úselo después de que cambien las habilidades, cuando `verificar habilidad comprobar` informe que la instantánea no está vigente.

Uso: `kaizen.py gestionar habilidades conciliar [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--entrada_json` | opción | archivo JSON estricto en UTF-8 para entrada estructurada (sin JSON público en línea) |
| `acción` | campo opcional | acción de conciliación; planificar si se omite. Valores admitidos: planificar \| aplicar. |
| `raíz_del_almacén` | campo opcional | la raíz del almacén de habilidades |
| `anfitrión` | campo opcional | codex\|claude\|ambos, o una lista de ellos; los anfitriones cuyas interfaces de habilidades registra la instantánea; ambos si se omite. Valores admitidos: codex \| claude \| ambos. |
| `confirmar_plan` | campo opcional | aplicar: el hash del plan informado en el paso de planificación |

Ejemplo: `kaizen.py gestionar habilidades conciliar --entrada_json request.json --salida_json`
