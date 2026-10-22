<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py adaptar programa

La ejecución del programa indica el ID del programa. `reanudar` deduce el siguiente miembro ready y su siguiente tarea ready a partir de los estados de los registros y devuelve la nota del punto de control más reciente; `punto_de_control` registra esa nota y `descubrir` enumera los registros de un grupo de planes y su programa.

El estado del programa sigue a sus miembros: progressing en cuanto el primero sale de ready, implemented en cuanto ninguno está ready ni progressing y al menos uno está implemented o completed, y abandoned cuando todos están abandonados. `completar` sigue a implemented, con la aprobación registrada del propietario cuando el interruptor del programa es true, y `abandonar` abandona el programa, todos los miembros ready o progressing y las tareas ready de cada uno de ellos en una sola transacción y con un solo motivo. Una revisión devuelve el programa a progressing cuando algún miembro ha salido de ready, y a ready en caso contrario, y devuelve lo que abandonó su abandono.

Abra la página de un verbo para consultar su referencia completa de comandos.

| Verbo | Propósito | Abrir |
| --- | --- | --- |
| `buscar` | Busca programas por texto o enumera todos en orden. Úselo para localizar el programa al que pertenece un trabajo. | [CLI_ADAPTAR_programa_buscar.md](CLI_ADAPTAR_programa_buscar.md) |
| `devolver` | Devuelve un programa por id con su estado, sus miembros y su id de revisión actual. Úselo cuando se necesite el registro completo del programa o su id de revisión. | [CLI_ADAPTAR_programa_devolver.md](CLI_ADAPTAR_programa_devolver.md) |
| `reanudar` | Deduce el siguiente miembro ready de un programa y la siguiente tarea ready de ese miembro a partir de los estados de los registros, y devuelve la nota del punto de control más reciente. Úselo al comenzar o retomar la ejecución de un programa. | [CLI_ADAPTAR_programa_reanudar.md](CLI_ADAPTAR_programa_reanudar.md) |
| `punto_de_control` | Registra la nota de reanudación de un programa, lo que una sesión que regresa necesita saber primero, de 8192 bytes UTF-8 como máximo, protegida por el último punto de control visto. Úselo en un punto de parada de un programa, antes de que una sesión termine o se compacte, para que la siguiente sesión reanude correctamente. | [CLI_ADAPTAR_programa_punto_de_control.md](CLI_ADAPTAR_programa_punto_de_control.md) |
| `descubrir` | Enumera los registros de plan e investigación de un grupo de planes y el programa que los contiene. Úselo cuando se conozca el id de un grupo de planes y se necesiten su programa o sus registros hermanos. | [CLI_ADAPTAR_programa_descubrir.md](CLI_ADAPTAR_programa_descubrir.md) |
| `completar` | Pasa un programa de implemented a completed, con la aprobación registrada del propietario cuando el interruptor del programa lo exige. Úselo cuando cada miembro esté terminado y se acepte el resultado del programa. | [CLI_ADAPTAR_programa_completar.md](CLI_ADAPTAR_programa_completar.md) |
| `abandonar` | Abandona un programa, todos los miembros ready o progressing y las tareas ready de cada uno de ellos en una sola transacción y con un solo motivo. Una revisión posterior del programa lo devuelve a progressing o a ready y devuelve lo que abandonó su abandono. Úselo cuando el propietario descarte el programa o este ya no pueda avanzar. | [CLI_ADAPTAR_programa_abandonar.md](CLI_ADAPTAR_programa_abandonar.md) |
