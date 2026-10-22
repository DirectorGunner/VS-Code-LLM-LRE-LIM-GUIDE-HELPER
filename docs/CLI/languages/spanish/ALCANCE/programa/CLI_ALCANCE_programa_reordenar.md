<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py alcance programa reordenar

[Índice del área y verbos disponibles](CLI_ALCANCE_programa.md).

Establece un nuevo orden de ejecución para todos los miembros de un programa, dado cada id de plan miembro una vez, y cada miembro conserva su revisión fijada. Úselo cuando los planes del programa deban ejecutarse en un orden distinto.

Uso: `kaizen.py alcance programa reordenar [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--entrada_json` | opción | archivo JSON estricto en UTF-8 para entrada estructurada (sin JSON público en línea) |
| `--id` | opción | ID del registro que se leerá o modificará |
| `id_de_revisión_esperada` | campo obligatorio | el id de la revisión actual del registro, obtenido mediante el verbo `devolver` de esta área. Un valor desactualizado se rechaza en lugar de sobrescribirse |
| `ids_de_planes` | campo obligatorio | todos los ids de planes miembros del programa, cada uno una sola vez, en el orden de ejecución; cada uno conserva su revisión fijada y toma su posición en la lista como execution_order. `alcance programa devolver` los enumera en su orden actual |

Ejemplo: `kaizen.py alcance programa reordenar --id prg_... --entrada_json request.json --salida_json`
