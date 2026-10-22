<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py alcance anotación agregar

[Índice del área y verbos disponibles](CLI_ALCANCE_anotaci%C3%B3n.md).

Registra una anotación: una observación, hecha durante la definición de alcance, sobre un registro como un objetivo, plan, tarea o pregunta, o sobre un archivo de código o un intervalo de líneas, que queda fuera del plan que se redacta y se conserva para una revisión posterior. Úselo cuando algo digno de recordar surja de paso y escribirlo en el plan actual ampliaría su alcance.

Uso: `kaizen.py alcance anotación agregar [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--entrada_json` | opción | archivo JSON estricto en UTF-8 para entrada estructurada (sin JSON público en línea) |
| `tipo_del_destino` | campo obligatorio | código, objetivo, revisión_de_objetivo, plan, revisión_de_plan, tarea, revisión_de_tarea, pregunta_del_plan, impedimento, precaución, aprendizaje, aprendido, retrospectiva, investigación o turno_de_sesión; investigación permanece no disponible. Valores admitidos: código \| objetivo \| revisión_de_objetivo \| plan \| revisión_de_plan \| tarea \| revisión_de_tarea \| pregunta_del_plan \| impedimento \| precaución \| aprendizaje \| aprendido \| retrospectiva \| investigación \| turno_de_sesión. |
| `id_del_destino` | campo obligatorio | el id del registro; para un destino de código, una ruta relativa a la carpeta del proyecto |
| `cuerpo` | campo obligatorio | la nota: una observación dentro del límite de caracteres del resumen |
| `capa_responsable` | campo opcional | la capa propia de la familia que escribe, que es lo que se registra cuando se omite el valor; se rechaza cualquier otro valor |
| `línea_inicial` | campo opcional | primera línea de un destino de código, dentro del archivo |
| `línea_final` | campo opcional | última línea de un destino de código, igual o posterior a línea_inicial y dentro del archivo |
| `id_de_anotación_reemplazada` | campo opcional | una nota anterior que esta reemplaza |

Ejemplo: `kaizen.py alcance anotación agregar --entrada_json request.json --salida_json`
