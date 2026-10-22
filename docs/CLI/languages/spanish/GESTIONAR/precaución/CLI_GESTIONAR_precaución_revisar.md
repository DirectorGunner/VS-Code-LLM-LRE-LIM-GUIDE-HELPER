<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py gestionar precaución revisar

[Índice del área y verbos disponibles](CLI_GESTIONAR_precauci%C3%B3n.md).

Cambia el estatus, el resumen, el cuerpo o el plan de corrección de una PRECAUCIÓN, solo después de que el propietario confirme el permiso ante una pregunta. Úselo cuando el propietario resuelva, sustituya o reformule una PRECAUCIÓN.

Uso: `kaizen.py gestionar precaución revisar [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--entrada_json` | opción | archivo JSON estricto en UTF-8 para entrada estructurada (sin JSON público en línea) |
| `--id` | opción | ID del registro que se leerá o modificará |
| `estatus` | campo opcional | activo\|resuelto\|sustituido. Valores admitidos: activo \| resuelto \| sustituido. |
| `resumen` | campo opcional | el resumen de reemplazo |
| `cuerpo` | campo opcional | el cuerpo de reemplazo |
| `id_del_plan_de_corrección` | campo opcional | el plan que contiene la corrección |

Ejemplo: `kaizen.py gestionar precaución revisar --id got_... --entrada_json request.json --salida_json`
