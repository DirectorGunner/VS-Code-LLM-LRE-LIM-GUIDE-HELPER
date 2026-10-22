<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py gestionar sesión_del_proveedor conciliar

[Índice del área y verbos disponibles](CLI_GESTIONAR_sesi%C3%B3n_del_proveedor.md).

Importa los bytes agregados a una transcripción registrada, o a cada una de las registradas, opcionalmente de un solo proveedor. Úselo después de que una sesión registrada haya continuado, para actualizar su registro.

Uso: `kaizen.py gestionar sesión_del_proveedor conciliar [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--entrada_json` | opción | archivo JSON estricto en UTF-8 para entrada estructurada (sin JSON público en línea) |
| `por_id_de_sesión` | campo opcional | una sesión registrada cuya cola agregada se importa; mutuamente excluyente con todos |
| `todos` | campo opcional | true para importar la cola agregada de cada sesión registrada; mutuamente excluyente con por_id_de_sesión |
| `proveedor` | campo opcional | claude\|codex; limita el barrido al plano de un proveedor |

Ejemplo: `kaizen.py gestionar sesión_del_proveedor conciliar --entrada_json reconcile.json --salida_json`
