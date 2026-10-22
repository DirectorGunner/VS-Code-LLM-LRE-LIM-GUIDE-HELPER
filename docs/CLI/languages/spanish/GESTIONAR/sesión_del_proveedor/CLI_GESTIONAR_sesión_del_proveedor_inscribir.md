<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py gestionar sesión_del_proveedor inscribir

[Índice del área y verbos disponibles](CLI_GESTIONAR_sesi%C3%B3n_del_proveedor.md).

Importa un archivo de transcripción de Claude Code o Codex, la única forma en que una transcripción entra en los registros, opcionalmente en un grupo de campaña existente. Úselo cuando una sesión de un proveedor deba conservarse como evidencia.

Uso: `kaizen.py gestionar sesión_del_proveedor inscribir [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--entrada_json` | opción | archivo JSON estricto en UTF-8 para entrada estructurada (sin JSON público en línea) |
| `ruta_de_fuente` | campo obligatorio | ruta absoluta del archivo de transcripción que se registrará |
| `proveedor` | campo obligatorio | claude\|codex; el plano de proveedor al que pertenece la transcripción |
| `id_del_grupo` | campo opcional | grupo lógico de campaña existente con el que se asociará esta transcripción |

Ejemplo: `kaizen.py gestionar sesión_del_proveedor inscribir --entrada_json register.json --salida_json`
