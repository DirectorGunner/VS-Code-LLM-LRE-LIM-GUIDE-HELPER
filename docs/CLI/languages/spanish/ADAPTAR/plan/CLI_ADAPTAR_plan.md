<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py adaptar plan

La ejecución del plan utiliza un ID de plan explícito. `reanudar` lee el trabajo actual del plan. El estado del plan sigue a sus tareas: progressing en cuanto la primera está completada o abandonada, implemented en cuanto todas están completadas o abandonadas con al menos una completada, y abandoned cuando todas están abandonadas. `completar` sigue a implemented, con la aprobación registrada del propietario cuando el interruptor del plan es true, y `abandonar` abandona el plan y todas las tareas ready con un solo motivo.

Una revisión devuelve el plan a progressing cuando alguna tarea bajo él está completada o abandonada, y a ready en caso contrario, y devuelve las tareas que abandonó su abandono; las tareas abandonadas por separado conservan su estado. Un registro de investigación se ejecuta mediante `adaptar investigación`.

Abra la página de un verbo para consultar su referencia completa de comandos.

| Verbo | Propósito | Abrir |
| --- | --- | --- |
| `buscar` | Busca planes por texto o enumera todos en orden. Úselo para localizar el plan al que pertenece un trabajo. | [CLI_ADAPTAR_plan_buscar.md](CLI_ADAPTAR_plan_buscar.md) |
| `devolver` | Devuelve un plan por id con su estado, su id de revisión actual, sus tareas y sus ids de doctrina, mostrados como ids visibles o, con --ids_permanentes, como ids permanentes. Úselo cuando se necesite el plan completo, o su id de revisión antes de completar una tarea o revisar el plan. | [CLI_ADAPTAR_plan_devolver.md](CLI_ADAPTAR_plan_devolver.md) |
| `reanudar` | Lee el trabajo actual de un plan: su estado y sus siguientes tareas ready. Úselo al comenzar o retomar la ejecución de un plan, para saber qué hacer a continuación. | [CLI_ADAPTAR_plan_reanudar.md](CLI_ADAPTAR_plan_reanudar.md) |
| `completar` | Pasa un plan de implemented a completed, con la aprobación registrada del propietario cuando el interruptor del plan lo exige. Úselo cuando cada tarea esté completada o abandonada y se acepte el resultado del plan. | [CLI_ADAPTAR_plan_completar.md](CLI_ADAPTAR_plan_completar.md) |
| `abandonar` | Abandona un plan y todas sus tareas ready con un solo motivo. Una revisión posterior del plan lo devuelve a progressing o a ready y devuelve las tareas que abandonó su abandono; las tareas abandonadas por separado conservan su estado. Úselo cuando el propietario descarte el plan o su trabajo ya no pueda avanzar. | [CLI_ADAPTAR_plan_abandonar.md](CLI_ADAPTAR_plan_abandonar.md) |
