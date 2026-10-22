<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py verificar habilidad comprobar

[Índice del área y verbos disponibles](CLI_VERIFICAR_habilidad.md).

Compara la instantánea de habilidades aplicada con una lectura nueva del almacén de habilidades e informa si está vigente y cada habilidad como fresh, stale, missing o invalid. Úselo después de agregar o cambiar una habilidad, o cuando una habilidad no se ofrezca como se espera.

Uso: `kaizen.py verificar habilidad comprobar [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |

Ejemplo: `kaizen.py verificar habilidad comprobar --salida_json`
