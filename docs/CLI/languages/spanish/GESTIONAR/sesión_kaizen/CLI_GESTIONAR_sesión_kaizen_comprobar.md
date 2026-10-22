<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py gestionar sesión_kaizen comprobar

[Índice del área y verbos disponibles](CLI_GESTIONAR_sesi%C3%B3n_kaizen.md).

Lee sesiones de conversación dirigidas por Kaizen sin iniciar ningún proceso: una o varias por id, las vinculadas a una tarea, la más reciente, solo cantidades o la cronología de una sesión, opcionalmente por estado. Úselo al revisar el estado, los registros o el orden de una sesión.

Uso: `kaizen.py gestionar sesión_kaizen comprobar [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--por_id_de_sesión` | opción | id exacto de sesión o una lista separada por comas de hasta 42 |
| `--por_id_de_tarea` | opción | id exacto de tarea; devuelve las sesiones vinculadas a ella |
| `--listar_recientes` | opción | cantidad de sesiones más recientes que se enumerarán, comenzando por la más nueva |
| `--total` | opción | informa solo cantidades |
| `--en_estado` | opción | filtra por estado de sesión; los valores admitidos dependen del plano de sesiones. Valores admitidos: abierto \| cerrado \| cancelado \| fallido. |
| `--cronología` | opción | con --por_id_de_sesión, reconstruye el orden de registros de esa sesión |

Ejemplo: `kaizen.py gestionar sesión_kaizen comprobar --listar_recientes 10 --en_estado abierto --salida_json`
