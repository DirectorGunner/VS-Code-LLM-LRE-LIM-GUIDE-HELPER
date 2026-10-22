# kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"messages"}
"""Spanish catalogue text for adapt: selectors_areas."""

from __future__ import annotations

PACK: dict[str, str] = {'area.blocker': 'impedimento',
 'area.learning': 'aprendizaje',
 'area.situation': 'situación',
 'area.adapt.plan.purpose': 'La ejecución del plan utiliza un ID de plan explícito. `reanudar` lee el trabajo actual del plan. El '
                            'estado del plan sigue a sus tareas: progressing en cuanto la primera está completada o abandonada, '
                            'implemented en cuanto todas están completadas o abandonadas con al menos una completada, y abandoned '
                            'cuando todas están abandonadas. `completar` sigue a implemented, con la aprobación registrada del '
                            'propietario cuando el interruptor del plan es true, y `abandonar` abandona el plan y todas las '
                            'tareas ready con un solo motivo.\n\nUna revisión devuelve el plan a progressing cuando alguna tarea '
                            'bajo él está completada o abandonada, y a ready en caso contrario, y devuelve las tareas que '
                            'abandonó su abandono; las tareas abandonadas por separado conservan su estado. Un registro de '
                            'investigación se ejecuta mediante `adaptar investigación`.',
 'area.adapt.research.purpose': 'La ejecución de investigación utiliza un ID explícito del registro de investigación. Investigación '
                                'es el tipo de plan que define parte de una especificación: sus tareas incluyen formular y responder '
                                'preguntas, obtener y evaluar fuentes y realizar la incorporación, y puede incluir cambios limitados '
                                'de código para pruebas y ensayos.\n\n`reanudar` lee el trabajo actual del registro. El estado del '
                                'registro sigue a sus tareas: progressing en cuanto la primera está completada o abandonada, '
                                'implemented en cuanto todas están completadas o abandonadas con al menos una completada, y abandoned '
                                'cuando todas están abandonadas. `completar` sigue a implemented, con la aprobación registrada del '
                                'propietario cuando el interruptor de investigación es true, y `abandonar` abandona el registro y '
                                'todas las tareas ready con un solo motivo. Una revisión devuelve el registro a progressing cuando '
                                'alguna tarea bajo él está completada o abandonada, y a ready en caso contrario, y devuelve las '
                                'tareas que abandonó su abandono.',
 'area.adapt.program.purpose': 'La ejecución del programa indica el ID del programa. `reanudar` deduce el siguiente miembro ready y '
                               'su siguiente tarea ready a partir de los estados de los registros y devuelve la nota del punto de '
                               'control más reciente; `punto_de_control` registra esa nota y `descubrir` enumera los registros de un '
                               'grupo de planes y su programa.\n\nEl estado del programa sigue a sus miembros: progressing en cuanto '
                               'el primero sale de ready, implemented en cuanto ninguno está ready ni progressing y al menos uno '
                               'está implemented o completed, y abandoned cuando todos están abandonados. `completar` sigue a '
                               'implemented, con la aprobación registrada del propietario cuando el interruptor del programa es '
                               'true, y `abandonar` abandona el programa, todos los miembros ready o progressing y las tareas ready '
                               'de cada uno de ellos en una sola transacción y con un solo motivo. Una revisión devuelve el programa '
                               'a progressing cuando algún miembro ha salido de ready, y a ready en caso contrario, y devuelve lo '
                               'que abandonó su abandono.',
 'area.adapt.task.purpose': 'Los comandos de tarea indican el ID de la tarea. `completar` y `abandonar` la identifican con los '
                            'IDs de revisión que devuelven `adaptar tarea devolver` y `alcance plan devolver`, y `alcance tarea '
                            'revisar` es el verbo de revisión.',
 'area.adapt.annotation.short': 'registra una observación ajena al trabajo de ejecución actual para revisarla posteriormente',
 'area.adapt.blocker.short': 'registra y resuelve impedimentos del trabajo en el código',
 'area.adapt.delegation.short': 'prepara y acepta paquetes acotados de subagentes',
 'area.adapt.goal.short': 'ejecuta el ciclo de vida del objetivo',
 'area.adapt.gotcha.short': 'recupera lecciones de PRECAUCIÓN, el último paso del proceso de lecciones. Las PRECAUCIONES se administran en el ciclo Gestionar.',
 'area.adapt.learning.short': 'registra APRENDIZAJES: un problema observado de desempeño del modelo de IA con su evidencia',
 'area.adapt.plan.short': 'ejecuta planes',
 'area.adapt.program.short': 'ejecuta programas',
 'area.adapt.research.short': 'ejecuta registros de investigación',
 'area.adapt.source.short': 'recupera unidades de origen y registra selecciones de evidencia de investigación',
 'area.adapt.task.short': 'ejecuta tareas',
 'area.adapt.situation.short': 'informa el estado actual del ciclo ADAPTAR alrededor de un registro',
 'area.adapt.annotation.purpose': 'Una observación realizada durante la ejecución que queda fuera del trabajo actual: se detecta de paso, no forma parte de la tarea en curso y se registra para una revisión posterior.',
 'area.adapt.blocker.purpose': 'Impedimentos del trabajo del plan al que pertenecen: `crear` abre uno cuando algo en el código detiene la tarea, y `resolver`, `reabrir` y `sustituir` cambian su estado a medida que cambia el trabajo. Un impedimento se corrige en el código y nunca ingresa al proceso de lecciones.',
 'area.adapt.delegation.purpose': 'Delegue programas, planes, investigaciones, tareas o tareas seleccionadas mediante el diseño acordado con el usuario. Conserve cada asignación y sus respuestas vinculadas como paquetes recuperables.',
 'area.adapt.goal.purpose': 'La ejecución del objetivo indica el ID del objetivo. `implementar` registra que todos los registros enumerados por el objetivo están completados o abandonados; `completar` sigue a implemented, con la aprobación registrada del propietario cuando el interruptor del objetivo es true; y `abandonar` abandona solo el objetivo con un motivo: nada bajo un objetivo se abandona con él. Una revisión del objetivo, de un '
                            'registro que enumera o del trabajo bajo ese registro devuelve el objetivo a ready, salvo que el objetivo esté abandonado.',
 'area.adapt.gotcha.purpose': 'Registros de PRECAUCIÓN, el último paso del proceso de lecciones, leídos donde se realiza el trabajo. Toda escritura de PRECAUCIÓN utiliza un verbo de `gestionar precaución`.',
 'area.adapt.learning.purpose': 'Registros de APRENDIZAJE: el problema observado de desempeño del modelo de IA con su evidencia de escritura única. `revisar` cambia el texto, la categoría, la prioridad y el estatus. La investigación suficiente promueve uno a LECCIÓN. Un problema en el código es un impedimento, no un APRENDIZAJE.',
 'area.adapt.source.purpose': 'Recupere unidades acotadas de subtítulos o fotogramas de un paquete de origen exacto y luego registre un enunciado redactado y su evidencia seleccionada bajo una revisión de investigación. Esta área está en desarrollo. Hasta que se diseñe la función, cada invocación responde DENIED_UNDER_DEVELOPMENT. Los registros de fuentes siguen siendo legibles mediante `alcance fuente buscar` y `alcance fuente devolver`.',
 'area.adapt.situation.purpose': 'El estado actual del ciclo ADAPTAR alrededor de un objetivo, programa, plan o registro de '
                                 'investigación, calculado a partir de los estados de los registros en una sola lectura y sin '
                                 'almacenarse en ningún lugar.\n\n`informar` recorre la jerarquía desde el id proporcionado: el estado '
                                 'del registro, sus elementos contados por estado, el último elemento completado según el orden, el '
                                 'siguiente elemento abierto, la transición de estado que puede realizar el registro, la ruta superior '
                                 'y los impedimentos abiertos y las lecciones activas de las tareas inferiores; un registro sobre un '
                                 'elemento de trabajo anida el informe de ese elemento. `buscar` enumera los registros que acepta el '
                                 'informe, comenzando por los modificados más recientemente, para quien ya no conserva el id. El '
                                 'informe no incluye decisiones ni autorización: estas permanecen en los cuerpos de los registros y en '
                                 'la raíz de trabajo.',
}
