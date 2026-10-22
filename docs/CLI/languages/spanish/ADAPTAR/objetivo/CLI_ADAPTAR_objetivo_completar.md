<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py adaptar objetivo completar

[Índice del área y verbos disponibles](CLI_ADAPTAR_objetivo.md).

Pasa un objetivo de implemented a completed, con la aprobación registrada del propietario cuando el interruptor del objetivo lo exige. Úselo cuando cada registro que enumera el objetivo esté terminado y se acepte su resultado.

Uso: `kaizen.py adaptar objetivo completar [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--entrada_json` | opción | archivo JSON estricto en UTF-8 para entrada estructurada (sin JSON público en línea) |
| `--id` | opción | ID del registro que se leerá o modificará |
| `id_de_revisión_esperada` | campo obligatorio | el id de la revisión actual del registro, obtenido mediante el verbo `devolver` de esta área. Un valor desactualizado se rechaza en lugar de sobrescribirse |

Ejemplo: `kaizen.py adaptar objetivo completar --id g_... --entrada_json request.json --salida_json`
