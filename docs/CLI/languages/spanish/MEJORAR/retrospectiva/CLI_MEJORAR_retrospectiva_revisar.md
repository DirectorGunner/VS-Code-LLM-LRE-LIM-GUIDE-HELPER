<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py mejorar retrospectiva revisar

[Índice del área y verbos disponibles](CLI_MEJORAR_retrospectiva.md).

Agrega la versión siguiente de una retrospectiva con nuevas notas, hipótesis o cambios propuestos, dejando una sola versión vigente. Úselo cuando el razonamiento de una retrospectiva avance.

Uso: `kaizen.py mejorar retrospectiva revisar [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--entrada_json` | opción | archivo JSON estricto en UTF-8 para entrada estructurada (sin JSON público en línea) |
| `--id` | opción | ID del registro que se leerá o modificará |
| `notas` | campo obligatorio | lo que la retrospectiva ha determinado hasta ahora |
| `hipótesis` | campo opcional | una lista de enunciados, cada uno sin verificar y sin dictamen; omítala mientras no se haya formulado ninguno |
| `cambios_propuestos` | campo opcional | una lista de cambios que conviene considerar; omítala mientras no se haya formulado ninguno |

Ejemplo: `kaizen.py mejorar retrospectiva revisar --id ret_... --entrada_json request.json --salida_json`
