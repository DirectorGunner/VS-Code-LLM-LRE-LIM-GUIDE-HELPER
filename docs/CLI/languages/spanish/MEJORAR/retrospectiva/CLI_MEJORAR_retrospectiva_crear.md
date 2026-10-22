<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py mejorar retrospectiva crear

[Índice del área y verbos disponibles](CLI_MEJORAR_retrospectiva.md).

Abre una retrospectiva sobre el registro al que se refiere: notas sobre lo que se ha comprendido hasta ahora, con hipótesis sin verificar y cambios propuestos opcionales. Úselo al averiguar por qué ocurrió algo o cómo podría mejorar un proceso; un informe de lo realizado corresponde a `gestionar informe`.

Uso: `kaizen.py mejorar retrospectiva crear [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--entrada_json` | opción | archivo JSON estricto en UTF-8 para entrada estructurada (sin JSON público en línea) |
| `anclaje` | campo obligatorio | el registro al que se refiere la retrospectiva |
| `notas` | campo obligatorio | lo que la retrospectiva ha determinado hasta ahora |
| `hipótesis` | campo opcional | una lista de enunciados, cada uno sin verificar y sin dictamen; omítala mientras no se haya formulado ninguno |
| `cambios_propuestos` | campo opcional | una lista de cambios que conviene considerar; omítala mientras no se haya formulado ninguno |

Ejemplo: `kaizen.py mejorar retrospectiva crear --entrada_json request.json --salida_json`
