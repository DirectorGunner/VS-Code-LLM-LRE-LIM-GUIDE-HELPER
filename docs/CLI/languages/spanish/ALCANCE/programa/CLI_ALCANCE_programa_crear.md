<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py alcance programa crear

[Índice del área y verbos disponibles](CLI_ALCANCE_programa.md).

Crea un programa: el manifiesto ordenado de ejecución de los registros de plan e investigación de un grupo de planes, cada uno fijado en una revisión exacta. Úselo cuando varios planes o registros de investigación deban ejecutarse en un orden establecido como un solo conjunto de trabajo.

Uso: `kaizen.py alcance programa crear [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--entrada_json` | opción | archivo JSON estricto en UTF-8 para entrada estructurada (sin JSON público en línea) |
| `id_del_grupo_de_planes` | campo obligatorio | el grupo de planes cuyos registros de plan e investigación ordena este programa. Un grupo contiene un programa, que se admite automáticamente cuando se crea el segundo registro de plan o investigación del grupo |
| `título` | campo obligatorio | nombre del programa en una línea |
| `resumen` | campo obligatorio | lo que logra el programa |
| `cuerpo` | campo opcional | el texto del programa |
| `miembros` | campo opcional | los registros que ejecuta el programa, como un arreglo ordenado de objetos con id_del_plan y id_de_revisión_del_plan, una revisión exacta de un plan o registro de investigación del grupo del programa; al revisar, se utiliza el manifiesto actual si se omite. El execution_order de cada miembro es su posición en la lista, asignada en cada escritura y rechazada como entrada; un plan o registro de investigación creado en el grupo se incorpora como último miembro y `alcance programa reordenar` los mueve |

Ejemplo: `kaizen.py alcance programa crear --entrada_json request.json --salida_json`
