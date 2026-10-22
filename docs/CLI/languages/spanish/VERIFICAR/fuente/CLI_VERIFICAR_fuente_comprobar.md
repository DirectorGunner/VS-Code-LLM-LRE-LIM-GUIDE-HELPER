<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py verificar fuente comprobar

[Índice del área y verbos disponibles](CLI_VERIFICAR_fuente.md).

Comprueba los hashes del paquete de un candidato de origen preparado y los bytes actuales de sus recursos, y devuelve hallazgos de fidelidad; la fidelidad de la fuente no decide si el material respalda un enunciado de investigación. En desarrollo: cada invocación responde DENIED_UNDER_DEVELOPMENT.

Uso: `kaizen.py verificar fuente comprobar [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |

Ejemplo: `kaizen.py verificar fuente comprobar --salida_json`
