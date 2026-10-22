<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py adaptar tarea abandonar

[Índice del área y verbos disponibles](CLI_ADAPTAR_tarea.md).

Abandona una tarea con el motivo, dados su id de revisión y el id de revisión de su plan. Úselo cuando el trabajo de una tarea ya no sea necesario u otras tareas la reemplacen.

Uso: `kaizen.py adaptar tarea abandonar [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--entrada_json` | opción | archivo JSON estricto en UTF-8 para entrada estructurada (sin JSON público en línea) |
| `--id` | opción | ID del registro que se leerá o modificará |
| `--asignar` | opción | par clave=valor repetible, declarado solo por comandos con efectos cuyo contenido consta únicamente de escalares de texto; mutuamente excluyente con --entrada_json |
| `--lote` | opción | archivo JSON Lines estricto en UTF-8 con solicitudes, una por línea, cada una con los datos que admite una llamada y el campo de id del registro; todas las líneas se comprueban antes de aplicar ninguna, cada línea es su propia escritura y el lote se detiene en la primera línea rechazada; se rechaza junto con --id, --entrada_json y --asignar |
| `id_de_revisión_esperada` | campo obligatorio | el id de la revisión actual del registro, obtenido mediante el verbo `devolver` de esta área. Un valor desactualizado se rechaza en lugar de sobrescribirse |
| `id_de_revisión_del_plan_esperada` | campo obligatorio | el id de la revisión actual del plan al que pertenece, obtenido mediante `alcance plan devolver` |
| `motivo` | campo obligatorio | por qué se abandona el registro; se registra junto con la transición |

Ejemplo: `kaizen.py adaptar tarea abandonar --id t_... --entrada_json request.json --salida_json`
