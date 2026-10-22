<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py verificar delegación registrar

[Índice del área y verbos disponibles](CLI_VERIFICAR_delegaci%C3%B3n.md).

Registra la revisión del agente principal sobre un resultado delegado, vinculada a la solicitud, el resultado y los archivos comprobados exactos, con su conclusión, sus hallazgos y sus soluciones; el comando no ejecuta las comprobaciones indicadas. Úselo después de ejecutar las comprobaciones requeridas de una delegación y guardar sus archivos de evidencia, para que `verificar delegación comprobar` pueda aprobar el resultado.

Uso: `kaizen.py verificar delegación registrar [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--entrada_json` | opción | archivo JSON estricto en UTF-8 para entrada estructurada (sin JSON público en línea) |
| `resumen` | campo obligatorio | una descripción concisa de la evidencia registrada |
| `revisión` | campo obligatorio | el objeto exacto de revisión estructurada de delegación, con los vínculos de asignación y evidencia |
| `conclusión` | campo opcional | la decisión sobre la evidencia; EVIDENCE_RECORDED si se omite |
| `cuerpo` | campo opcional | detalle que respalda el registro |
| `hallazgos` | campo opcional | los hallazgos respaldados por la evidencia |
| `soluciones` | campo opcional | acciones que atienden los hallazgos |
| `rutas_de_evidencia` | campo opcional | rutas del repositorio de los archivos en que se apoya la decisión, cada uno leído, con su hash calculado y registrado al escribir el comprobante |

Ejemplo: `kaizen.py verificar delegación registrar --entrada_json request.json --salida_json`
