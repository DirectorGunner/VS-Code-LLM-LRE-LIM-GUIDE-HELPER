<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py alcance tarea eliminar

[Índice del área y verbos disponibles](CLI_ALCANCE_tarea.md).

Elimina de su plan una tarea que no está completada ni abandonada, protegido por el id de revisión actual del plan. Úselo cuando una tarea ready se haya creado por error; una tarea cuyo trabajo ya no se necesita se abandona en cambio con `adaptar tarea abandonar`.

Uso: `kaizen.py alcance tarea eliminar [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--entrada_json` | opción | archivo JSON estricto en UTF-8 para entrada estructurada (sin JSON público en línea) |
| `--id` | opción | ID del registro que se leerá o modificará |
| `id_de_revisión_del_plan_esperada` | campo obligatorio | el id de la revisión actual del plan al que pertenece, obtenido mediante `alcance plan devolver` |

Ejemplo: `kaizen.py alcance tarea eliminar --id t_... --entrada_json request.json --salida_json`
