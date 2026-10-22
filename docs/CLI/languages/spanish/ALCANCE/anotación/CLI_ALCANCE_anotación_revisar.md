<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py alcance anotación revisar

[Índice del área y verbos disponibles](CLI_ALCANCE_anotaci%C3%B3n.md).

Registra una nota corregida que reemplaza una anotación anterior sobre el mismo registro o archivo, que queda archivada. Úselo cuando una observación registrada durante la definición de alcance resulte errónea o incompleta; una observación sobre otro registro u otro archivo es una anotación nueva.

Uso: `kaizen.py alcance anotación revisar [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--entrada_json` | opción | archivo JSON estricto en UTF-8 para entrada estructurada (sin JSON público en línea) |
| `--id` | opción | ID del registro que se leerá o modificará |
| `tipo_del_destino` | campo obligatorio | código, objetivo, revisión_de_objetivo, plan, revisión_de_plan, tarea, revisión_de_tarea, pregunta_del_plan, impedimento, precaución, aprendizaje, aprendido, retrospectiva, investigación o turno_de_sesión; investigación permanece no disponible. Valores admitidos: código \| objetivo \| revisión_de_objetivo \| plan \| revisión_de_plan \| tarea \| revisión_de_tarea \| pregunta_del_plan \| impedimento \| precaución \| aprendizaje \| aprendido \| retrospectiva \| investigación \| turno_de_sesión. |
| `id_del_destino` | campo obligatorio | el id del registro; para un destino de código, una ruta relativa a la carpeta del proyecto |
| `cuerpo` | campo obligatorio | la nota: una observación dentro del límite de caracteres del resumen |
| `capa_responsable` | campo opcional | la capa propia de la familia que escribe, que es lo que se registra cuando se omite el valor; se rechaza cualquier otro valor |
| `línea_inicial` | campo opcional | primera línea de un destino de código, dentro del archivo |
| `línea_final` | campo opcional | última línea de un destino de código, igual o posterior a línea_inicial y dentro del archivo |

Ejemplo: `kaizen.py alcance anotación revisar --id ann_... --entrada_json request.json --salida_json`
