<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py adaptar tarea

Los comandos de tarea indican el ID de la tarea. `completar` y `abandonar` la identifican con los IDs de revisión que devuelven `adaptar tarea devolver` y `alcance plan devolver`, y `alcance tarea revisar` es el verbo de revisión.

Abra la página de un verbo para consultar su referencia completa de comandos.

| Verbo | Propósito | Abrir |
| --- | --- | --- |
| `buscar` | Busca tareas por texto o enumera las tareas de un plan o registro de investigación con --plan, en su orden; --estatus conserva las tareas de un estado, como las siguientes listas, filtradas antes de que --límite las cuente. Úselo para localizar una tarea, encontrar las siguientes tareas listas o revisar la lista de tareas de un plan. | [CLI_ADAPTAR_tarea_buscar.md](CLI_ADAPTAR_tarea_buscar.md) |
| `devolver` | Devuelve una tarea por id con su acción, su destino, su cuerpo, su estado y su id de revisión actual. Úselo antes de hacer o completar una tarea, para leer exactamente lo que requiere. | [CLI_ADAPTAR_tarea_devolver.md](CLI_ADAPTAR_tarea_devolver.md) |
| `completar` | Completa una tarea después de comprobar su acción declarada contra el sistema de archivos: un destino creado existe, el hash de un destino editado cambió, un destino movido está en su ruta de destino y un destino eliminado pasa primero a recycle/ de la carpeta del plan. Úselo justo después de hacer el trabajo de una tarea, con su id de revisión y el id de revisión de su plan. | [CLI_ADAPTAR_tarea_completar.md](CLI_ADAPTAR_tarea_completar.md) |
| `abandonar` | Abandona una tarea con el motivo, dados su id de revisión y el id de revisión de su plan. Úselo cuando el trabajo de una tarea ya no sea necesario u otras tareas la reemplacen. | [CLI_ADAPTAR_tarea_abandonar.md](CLI_ADAPTAR_tarea_abandonar.md) |
