<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py verificar investigación registrar

[Índice del área y verbos disponibles](CLI_VERIFICAR_investigaci%C3%B3n.md).

Registra evidencia perteneciente a una revisión exacta de un plan de investigación: referencias de fuentes o archivos de evidencia, con un resumen, una conclusión, hallazgos y soluciones; se rechaza la revisión de cualquier otro plan. Úselo cuando la investigación establezca un hallazgo que deba quedar unido a la revisión de investigación a la que responde.

Uso: `kaizen.py verificar investigación registrar [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--entrada_json` | opción | archivo JSON estricto en UTF-8 para entrada estructurada (sin JSON público en línea) |
| `id_de_revisión_de_investigación` | campo obligatorio | la revisión exacta del plan de investigación al que pertenece esta evidencia |
| `resumen` | campo obligatorio | una descripción concisa de la evidencia registrada |
| `evidencia` | campo opcional | referencias de fuentes no vacías o evidencia de investigación estructurada; obligatorio salvo que rutas_de_evidencia no esté vacío |
| `conclusión` | campo opcional | la decisión sobre la evidencia; EVIDENCE_RECORDED si se omite |
| `cuerpo` | campo opcional | detalle que respalda el registro |
| `hallazgos` | campo opcional | los hallazgos respaldados por la evidencia |
| `soluciones` | campo opcional | acciones que atienden los hallazgos |
| `rutas_de_evidencia` | campo opcional | rutas del repositorio de los archivos en que se apoya la decisión, cada uno leído, con su hash calculado y registrado al escribir el comprobante |

Ejemplo: `kaizen.py verificar investigación registrar --entrada_json request.json --salida_json`
