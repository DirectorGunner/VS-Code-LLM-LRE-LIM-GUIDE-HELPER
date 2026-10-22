<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py adaptar investigación

La ejecución de investigación utiliza un ID explícito del registro de investigación. Investigación es el tipo de plan que define parte de una especificación: sus tareas incluyen formular y responder preguntas, obtener y evaluar fuentes y realizar la incorporación, y puede incluir cambios limitados de código para pruebas y ensayos.

`reanudar` lee el trabajo actual del registro. El estado del registro sigue a sus tareas: progressing en cuanto la primera está completada o abandonada, implemented en cuanto todas están completadas o abandonadas con al menos una completada, y abandoned cuando todas están abandonadas. `completar` sigue a implemented, con la aprobación registrada del propietario cuando el interruptor de investigación es true, y `abandonar` abandona el registro y todas las tareas ready con un solo motivo. Una revisión devuelve el registro a progressing cuando alguna tarea bajo él está completada o abandonada, y a ready en caso contrario, y devuelve las tareas que abandonó su abandono.

Abra la página de un verbo para consultar su referencia completa de comandos.

| Verbo | Propósito | Abrir |
| --- | --- | --- |
| `buscar` | Busca registros de investigación por texto o enumera todos en orden. Úselo para buscar investigación sobre un tema o el registro al que pertenece una tarea de investigación. | [CLI_ADAPTAR_investigación_buscar.md](CLI_ADAPTAR_investigaci%C3%B3n_buscar.md) |
| `devolver` | Devuelve un registro de investigación por id con su estado, su id de revisión actual, sus tareas y sus ids de doctrina, mostrados como ids visibles o, con --ids_permanentes, como ids permanentes. Úselo cuando se necesite el registro de investigación completo o su id de revisión. | [CLI_ADAPTAR_investigación_devolver.md](CLI_ADAPTAR_investigaci%C3%B3n_devolver.md) |
| `reanudar` | Lee el trabajo actual de un registro de investigación: su estado y sus siguientes tareas ready, como preguntas por responder, fuentes por obtener y evaluar, e incorporación. Úselo al comenzar o retomar la ejecución de una investigación. | [CLI_ADAPTAR_investigación_reanudar.md](CLI_ADAPTAR_investigaci%C3%B3n_reanudar.md) |
| `completar` | Pasa un registro de investigación de implemented a completed, con la aprobación registrada del propietario cuando su interruptor lo exige. Úselo cuando cada tarea de investigación esté terminada y se acepten sus hallazgos. | [CLI_ADAPTAR_investigación_completar.md](CLI_ADAPTAR_investigaci%C3%B3n_completar.md) |
| `abandonar` | Abandona un registro de investigación y todas sus tareas ready con un solo motivo. Una revisión posterior del registro lo devuelve a progressing o a ready y devuelve las tareas que abandonó su abandono. Úselo cuando se descarte la investigación o esta ya no pueda avanzar. | [CLI_ADAPTAR_investigación_abandonar.md](CLI_ADAPTAR_investigaci%C3%B3n_abandonar.md) |
