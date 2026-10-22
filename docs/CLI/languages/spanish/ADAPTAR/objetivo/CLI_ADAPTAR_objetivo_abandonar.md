<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py adaptar objetivo abandonar

[Índice del área y verbos disponibles](CLI_ADAPTAR_objetivo.md).

Abandona solo un objetivo, con el motivo; nada bajo el objetivo se abandona con él. Úselo cuando el propietario descarte el objetivo o este ya no pueda cumplirse.

Uso: `kaizen.py adaptar objetivo abandonar [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--entrada_json` | opción | archivo JSON estricto en UTF-8 para entrada estructurada (sin JSON público en línea) |
| `--id` | opción | ID del registro que se leerá o modificará |
| `id_de_revisión_esperada` | campo obligatorio | el id de la revisión actual del registro, obtenido mediante el verbo `devolver` de esta área. Un valor desactualizado se rechaza en lugar de sobrescribirse |
| `motivo` | campo obligatorio | por qué se abandona el registro; se registra junto con la transición |

Ejemplo: `kaizen.py adaptar objetivo abandonar --id g_... --entrada_json request.json --salida_json`
