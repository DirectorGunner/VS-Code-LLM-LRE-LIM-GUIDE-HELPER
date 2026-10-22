<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py adaptar objetivo implementar

[Índice del área y verbos disponibles](CLI_ADAPTAR_objetivo.md).

Registra que cada registro que enumera un objetivo está completado o abandonado, lo que pasa el objetivo a implemented. Úselo cuando haya terminado el último programa, plan o registro de investigación que enumera el objetivo.

Uso: `kaizen.py adaptar objetivo implementar [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--entrada_json` | opción | archivo JSON estricto en UTF-8 para entrada estructurada (sin JSON público en línea) |
| `--id` | opción | ID del registro que se leerá o modificará |
| `id_de_revisión_esperada` | campo obligatorio | el id de la revisión actual del registro, obtenido mediante el verbo `devolver` de esta área. Un valor desactualizado se rechaza en lugar de sobrescribirse |

Ejemplo: `kaizen.py adaptar objetivo implementar --id g_... --entrada_json request.json --salida_json`
