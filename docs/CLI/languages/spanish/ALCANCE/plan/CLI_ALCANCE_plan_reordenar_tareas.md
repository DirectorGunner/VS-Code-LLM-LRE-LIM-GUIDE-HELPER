<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py alcance plan reordenar_tareas

[Índice del área y verbos disponibles](CLI_ALCANCE_plan.md).

Mueve tareas ready de un plan o registro de investigación tras una tarea nombrada o al principio, y cada tarea conserva su número. Úselo cuando las tareas deban ejecutarse en un orden distinto del de su creación.

Uso: `kaizen.py alcance plan reordenar_tareas [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--entrada_json` | opción | archivo JSON estricto en UTF-8 para entrada estructurada (sin JSON público en línea) |
| `--id` | opción | ID del registro que se leerá o modificará |
| `id_de_revisión_esperada` | campo obligatorio | el id de la revisión actual del registro, obtenido mediante el verbo `devolver` de esta área. Un valor desactualizado se rechaza en lugar de sobrescribirse |
| `ids_de_tareas` | campo obligatorio | las tareas ready que se mueven, cada id una sola vez, en el orden en que se ejecutan entre sí; `alcance plan devolver` enumera las tareas del plan en su orden actual |
| `id_de_tarea_anterior` | campo opcional | la tarea tras la que van las tareas movidas, una tarea del plan que no esté entre ids_de_tareas; déjalo fuera para moverlas al principio |

Ejemplo: `kaizen.py alcance plan reordenar_tareas --id p_... --entrada_json request.json --salida_json`
