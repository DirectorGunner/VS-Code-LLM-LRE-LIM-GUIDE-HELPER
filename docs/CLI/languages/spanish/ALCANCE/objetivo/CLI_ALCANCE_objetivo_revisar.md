<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py alcance objetivo revisar

[Índice del área y verbos disponibles](CLI_ALCANCE_objetivo.md).

Revisa el texto, el alcance, los supuestos, los criterios de aceptación o el trabajo enumerado de un objetivo, protegido por su id de revisión actual. Úselo cuando cambie la intención del usuario o nuevos planes, programas o registros de investigación se sumen al objetivo.

Uso: `kaizen.py alcance objetivo revisar [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--entrada_json` | opción | archivo JSON estricto en UTF-8 para entrada estructurada (sin JSON público en línea) |
| `--id` | opción | ID del registro que se leerá o modificará |
| `id_de_revisión_esperada` | campo obligatorio | el id de la revisión actual del registro, obtenido mediante el verbo `devolver` de esta área. Un valor desactualizado se rechaza en lugar de sobrescribirse |
| `título` | campo opcional | nombre del objetivo en una línea |
| `resumen` | campo opcional | lo que logra el objetivo |
| `texto_del_objetivo` | campo opcional | la declaración de intención |
| `texto_del_alcance` | campo opcional | lo que abarca y excluye el objetivo |
| `supuestos` | campo opcional | los supuestos en los que se basa el objetivo |
| `criterios_de_aceptación` | campo opcional | los criterios verificables que completan el objetivo |
| `ids_de_trabajos` | campo opcional | los ids de los planes, programas y registros de investigación que componen el trabajo del objetivo, como un arreglo; todos deben existir. Al revisar, se utiliza la lista actual si se omite |

Ejemplo: `kaizen.py alcance objetivo revisar --id g_... --entrada_json request.json --salida_json`
