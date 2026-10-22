<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py gestionar sesión_del_proveedor agrupar

[Índice del área y verbos disponibles](CLI_GESTIONAR_sesi%C3%B3n_del_proveedor.md).

Previsualiza, o con aplicar true escribe en una sola transacción, una sesión lógica de campaña que agrupa transcripciones ya importadas, incluidos los reinicios, bajo una campaña como evidencia exclusiva de campañas. Úselo cuando varias transcripciones pertenezcan a la ejecución de una campaña.

Uso: `kaizen.py gestionar sesión_del_proveedor agrupar [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--entrada_json` | opción | archivo JSON estricto en UTF-8 para entrada estructurada (sin JSON público en línea) |
| `ruta_de_campaña` | campo obligatorio | ruta absoluta de campaña; los reinicios pertenecen a la misma campaña; no se leen ni cambian archivos de campaña |
| `título` | campo obligatorio | título visible de la sesión lógica de campaña |
| `referencia_de_evidencia` | campo obligatorio | evidencia que identifica esta campaña y la pertenencia de sus transcripciones |
| `miembros` | campo obligatorio | arreglo de objetos con provider, native_session_id, verified_prefix_bytes y verified_prefix_sha256; cada uno identifica una transcripción ya importada y su prefijo verificado |
| `aplicar` | campo opcional | booleano; false u omisión previsualiza sin escrituras, true aplica el grupo de forma atómica |

Ejemplo: `kaizen.py gestionar sesión_del_proveedor agrupar --entrada_json group.json --salida_json`
