<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py alcance programa revisar

[Índice del área y verbos disponibles](CLI_ALCANCE_programa.md).

Revisa el texto de un programa o el manifiesto de sus miembros, protegido por su id de revisión actual. Úselo cuando cambie la descripción del programa o un miembro deba fijarse a una revisión más reciente de su plan.

Uso: `kaizen.py alcance programa revisar [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--entrada_json` | opción | archivo JSON estricto en UTF-8 para entrada estructurada (sin JSON público en línea) |
| `--id` | opción | ID del registro que se leerá o modificará |
| `id_de_revisión_esperada` | campo obligatorio | el id de la revisión actual del registro, obtenido mediante el verbo `devolver` de esta área. Un valor desactualizado se rechaza en lugar de sobrescribirse |
| `título` | campo opcional | nombre del programa en una línea |
| `resumen` | campo opcional | lo que logra el programa |
| `cuerpo` | campo opcional | el texto del programa |
| `miembros` | campo opcional | los registros que ejecuta el programa, como un arreglo ordenado de objetos con id_del_plan y id_de_revisión_del_plan, una revisión exacta de un plan o registro de investigación del grupo del programa; al revisar, se utiliza el manifiesto actual si se omite. El execution_order de cada miembro es su posición en la lista, asignada en cada escritura y rechazada como entrada; un plan o registro de investigación creado en el grupo se incorpora como último miembro y `alcance programa reordenar` los mueve |

Ejemplo: `kaizen.py alcance programa revisar --id prg_... --entrada_json request.json --salida_json`
