<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py adaptar tarea completar

[Índice del área y verbos disponibles](CLI_ADAPTAR_tarea.md).

Completa una tarea después de comprobar su acción declarada contra el sistema de archivos: un destino creado existe, el hash de un destino editado cambió, un destino movido está en su ruta de destino y un destino eliminado pasa primero a recycle/ de la carpeta del plan. Úselo justo después de hacer el trabajo de una tarea, con su id de revisión y el id de revisión de su plan.

La finalización comprueba la acción declarada de la tarea contra el sistema de archivos: el objetivo de un create debe existir, el objetivo de un edit debe existir con un hash cambiado y el objetivo de un move debe haber desaparecido mientras su destino conserva su hash. Para una tarea delete, primero mueve el objetivo a recycle/ de la carpeta del plan junto con un registro. Al completar una tarea create, edit o move, las líneas base de las tareas ready posteriores sobre el mismo archivo se actualizan al archivo tal como está ahora.

Una tarea run cuyo destino es un archivo de módulo de prueba bajo tests/ se completa solo cuando `verificar prueba ejecutar` ha registrado una ejecución de ese módulo desde que se creó la tarea. Una tarea run cuyo destino es cualquier otro archivo de código que analiza el análisis de código, salvo kaizen.py, se completa solo cuando `verificar auditoría analizar` ha registrado ese archivo tal como está, comprobado desde que se creó la tarea y sin ningún hallazgo.

Al invocar desde $KAIZEN o sus subcarpetas también se permiten objetivos de eliminación externos, que se reciclan en la carpeta work del plan de Kaizen. Desde un proyecto, los objetivos deben estar dentro de su raíz de código o de datos. Las raíces protegidas, los almacenes de datos, los enlaces y el contenido de recycle siguen excluidos.

Uso: `kaizen.py adaptar tarea completar [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--entrada_json` | opción | archivo JSON estricto en UTF-8 para entrada estructurada (sin JSON público en línea) |
| `--id` | opción | ID del registro que se leerá o modificará |
| `--asignar` | opción | par clave=valor repetible, declarado solo por comandos con efectos cuyo contenido consta únicamente de escalares de texto; mutuamente excluyente con --entrada_json |
| `--lote` | opción | archivo JSON Lines estricto en UTF-8 con solicitudes, una por línea, cada una con los datos que admite una llamada y el campo de id del registro; todas las líneas se comprueban antes de aplicar ninguna, cada línea es su propia escritura y el lote se detiene en la primera línea rechazada; se rechaza junto con --id, --entrada_json y --asignar |
| `id_de_revisión_esperada` | campo obligatorio | el id de la revisión actual del registro, obtenido mediante el verbo `devolver` de esta área. Un valor desactualizado se rechaza en lugar de sobrescribirse |
| `id_de_revisión_del_plan_esperada` | campo obligatorio | el id de la revisión actual del plan al que pertenece, obtenido mediante `alcance plan devolver` |

Ejemplo: `kaizen.py adaptar tarea completar --id t_... --entrada_json request.json --salida_json`
