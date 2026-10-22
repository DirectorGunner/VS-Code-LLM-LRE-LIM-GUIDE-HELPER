<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py gestionar habilidades inscribir

[Índice del área y verbos disponibles](CLI_GESTIONAR_habilidades.md).

Planifica, o aplica sobre el hash del plan confirmado, los enlaces que exponen las habilidades del almacén a Codex, a Claude Code o a ambos, para una habilidad o para todas, o con acción estado informa los enlaces actuales. Úselo cuando una habilidad deba quedar disponible para un anfitrión.

Uso: `kaizen.py gestionar habilidades inscribir [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--entrada_json` | opción | archivo JSON estricto en UTF-8 para entrada estructurada (sin JSON público en línea) |
| `acción` | campo opcional | acción sobre las habilidades; planificar si se omite. Valores admitidos: estado \| planificar \| aplicar. |
| `habilidad` | campo opcional | una habilidad sobre la que actuar; todas las habilidades si se omite |
| `raíz_del_almacén` | campo opcional | la raíz del almacén de habilidades |
| `anfitrión` | campo opcional | lista de anfitriones cuyos enlaces se administran: codex, claude o ambos. Valores admitidos: codex \| claude \| ambos. |
| `confirmar_plan` | campo opcional | aplicar: el hash del plan informado en el paso de planificación |

Ejemplo: `kaizen.py gestionar habilidades inscribir --entrada_json request.json --salida_json`
