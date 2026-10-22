<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py gestionar sesión_del_proveedor comprobar

[Índice del área y verbos disponibles](CLI_GESTIONAR_sesi%C3%B3n_del_proveedor.md).

Informa las transcripciones de proveedores importadas y las sesiones lógicas de campaña: una o varias por id, la más reciente, totales, desviaciones entre la base de datos de control y las transcripciones, o la cronología de una sesión. Úselo al revisar lo que registró una sesión de Claude Code o Codex.

Uso: `kaizen.py gestionar sesión_del_proveedor comprobar [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--por_id_de_sesión` | opción | id exacto de sesión de origen o de grupo lógico, o una lista separada por comas de hasta 42 |
| `--listar_recientes` | opción | cantidad de sesiones más recientes que se enumerarán, comenzando por la más nueva |
| `--proveedor` | opción | claude\|codex; selecciona el plano de proveedor en el que lee o escribe el comando |
| `--desviación` | opción | informa dónde difieren la base de datos de control y las transcripciones de proveedores |
| `--total` | opción | informa totales de sesiones lógicas y transcript_totals por separado |
| `--en_estado` | opción | filtra por estado de sesión; los valores admitidos dependen del plano de sesiones. Valores admitidos: activo \| sellado. |
| `--cronología` | opción | con --por_id_de_sesión, reconstruye el orden de registros de esa sesión |

Ejemplo: `kaizen.py gestionar sesión_del_proveedor comprobar --desviación --proveedor codex --salida_json`
