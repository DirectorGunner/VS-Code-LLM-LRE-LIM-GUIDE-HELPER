<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py verificar auditoría analizar_contratos

[Índice del área y verbos disponibles](CLI_VERIFICAR_auditor%C3%ADa.md).

Comprueba prosa, dada como texto o como archivo, en busca de relleno, expresiones evasivas y oraciones repetidas, y responde con los hallazgos y sus cantidades, o los escribe en un informe bajo work/ cuando son muchos o lo pide --informe. Úselo antes de registrar prosa de reglas, contratos o diseño, para quitar la redacción que no aporta nada.

Uso: `kaizen.py verificar auditoría analizar_contratos [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--entrada_json` | opción | archivo JSON estricto en UTF-8 para entrada estructurada (sin JSON público en línea) |
| `--informe` | opción | escribe la respuesta completa en un archivo de informe bajo work/, cualquiera sea su longitud, y devuelve las cantidades y su ruta |
| `cuerpo` | campo opcional | la prosa que se comprobará |
| `ruta` | campo opcional | un archivo con la prosa que se comprobará, leído cuando cuerpo no está presente |

Ejemplo: `kaizen.py verificar auditoría analizar_contratos --entrada_json request.json --salida_json`
