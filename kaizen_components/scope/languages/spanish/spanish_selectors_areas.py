# kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"messages"}
"""Spanish catalogue text for scope: selectors_areas."""

from __future__ import annotations

PACK: dict[str, str] = {'area.answer': 'respuesta',
 'area.question': 'pregunta',
 'area.scope.annotation.short': 'registra una observación ajena al trabajo actual de definición de alcance para revisarla posteriormente',
 'area.scope.answer.short': 'desarrolla respuestas a preguntas de alcance',
 'area.scope.goal.short': 'Defina el tipo de plan de mayor jerarquía: los objetivos. Los objetivos son declaraciones simples de intención de especificación y criterios de aceptación que pueden abarcar el desarrollo de todos los programas, planes, investigaciones y tareas inferiores.',
 'area.scope.plan.short': 'Defina el tipo de plan de organización base: los planes. Los planes especifican su dominio de trabajo e incluyen una lista ordenada de tareas.',
 'area.scope.program.short': 'Defina el registro de coordinación de varios planes: los programas. Los programas especifican el dominio de trabajo y contienen un manifiesto ordenado de ejecución de los registros de plan e investigación de un grupo de planes.',
 'area.scope.question.short': 'Desarrolle preguntas para el ciclo de alcance',
 'area.scope.research.short': 'Defina el tipo de plan que desarrolla parte de una especificación: la investigación. Los registros de investigación contienen tareas que formulan y responden preguntas, trabajan con fuentes e incorporación y pueden incluir cambios limitados de código para pruebas y ensayos.',
 'area.scope.skill.short': 'vincula habilidades a un plan; en desarrollo',
 'area.scope.source.short': 'delimita las fuentes necesarias que se obtendrán, evaluarán y vincularán para el trabajo de investigación especificado.',
 'area.scope.task.short': 'Defina la unidad ejecutable más pequeña de un plan: una tarea.',
 'area.scope.annotation.purpose': 'Una observación realizada durante la definición de alcance que queda fuera del trabajo actual: se detecta de paso, no forma parte del plan que se redacta y se registra para una revisión posterior.',
 'area.scope.answer.purpose': 'Respuestas a preguntas de alcance: cree una con el ID de la pregunta y revísela. Una respuesta fija la revisión actual del objetivo, programa, plan o registro de investigación al que se formuló la pregunta y registra answered_by como owner, model o joint, además del turno de sesión cuando se conoce. `buscar` enumera las preguntas respondidas de un registro.',
 'area.scope.goal.purpose': 'Una declaración duradera y acotada de la intención del usuario y los criterios de aceptación, cuyo registro enumera las investigaciones, los planes y los programas que componen su trabajo, independientemente de cualquier sesión. `crear` y `revisar` aceptan work_ids, los ids de esos registros, que deben existir; el estado del objetivo sigue el de esos registros y nada bajo un objetivo conoce el objetivo.',
 'area.scope.plan.purpose': (
    'Trabajo acotado del tipo plan que contiene un conjunto ordenado de tareas y puede ejecutarse solo o '
    'participar en la coordinación de varios planes. `crear` redacta un plan; un registro de investigación '
    'se redacta mediante `alcance investigación crear`. Sus tareas se ejecutan en el orden en que se crean, cada una '
    'conserva el número con que se creó y `reordenar_tareas` mueve tareas ready tras una tarea nombrada o al '
    'principio, tanto de un plan como de un registro de investigación. `crear` requiere ids_doctrinales con los identificadores visibles de al menos una regla '
    'o definición publicada que siga el trabajo; `revisar` reemplaza la lista.'),
 'area.scope.research.purpose': 'Investigación es el tipo de plan que define parte de una especificación. Un registro de '
                                'investigación contiene un conjunto ordenado de tareas que incluyen formular y responder preguntas, '
                                'obtener y evaluar fuentes y realizar la incorporación, y puede incluir cambios limitados de código '
                                'para pruebas y ensayos. Se ejecuta solo o como miembro de un programa.\n\n`crear` redacta un registro '
                                'de investigación y `revisar` escribe su siguiente revisión; `alcance plan reordenar_tareas` '
                                'mueve sus tareas ready tras una tarea nombrada o al principio. Sus estados son los de un plan: `adaptar investigación '
                                'reanudar` lee su trabajo actual, el estado del registro sigue a sus tareas, `completar` sigue a '
                                'implemented con la aprobación registrada del propietario cuando el interruptor de investigación es '
                                'true, y `abandonar` abandona el registro y todas las tareas ready con un solo motivo. `crear` '
                                'requiere ids_doctrinales con los identificadores visibles de al menos una regla o definición '
                                'publicada que siga el trabajo; `revisar` reemplaza la lista.',
 'area.scope.program.purpose': 'Un registro propio cuyo contenido es el manifiesto ordenado de ejecución de los registros exactos de plan e investigación de un grupo de planes, conservado por revisión. Cada miembro es una revisión exacta y fijada de un plan, y los miembros forman un arreglo ordenado: el execution_order de un miembro es su posición en la lista escrita, nunca una entrada, y `reordenar` mueve los miembros.',
 'area.scope.question.purpose': 'Preguntas de alcance surgidas durante la especificación y formuladas a un objetivo, programa, plan o registro de investigación: preguntar y revisar. `preguntar` identifica el registro mediante record_id y fija su revisión actual; `buscar` enumera las preguntas formuladas a un registro. Las respuestas son registros propios bajo el área `respuesta`.',
 'area.scope.skill.purpose': 'Selección de habilidades vinculada a la especificación que contiene un plan. Esta área está en desarrollo. Hasta que se diseñe la función, cada invocación responde DENIED_UNDER_DEVELOPMENT.',
 'area.scope.source.purpose': 'Obtenga y evalúe fuentes. `transcripción` descarga las pistas de subtítulos en inglés de un video a generation/transcriptor/YT_transcripts. `gestionar incorporación preparar_entrega` conserva sus unidades estructuradas y referencias a recursos.',
 'area.scope.task.purpose': 'La unidad más pequeña que puede ejecutarse y verificarse de forma independiente y que produce un '
                            'resultado acotado para exactamente un plan al que pertenece. Puede contener acciones atómicas '
                            'inseparables. Un plan ejecuta sus tareas en el orden en que se crean y `alcance plan '
                            'reordenar_tareas` cambia ese orden. `alcance tarea revisar` revisa una tarea a partir de un archivo '
                            'TASK_REVISION_<yyyyMMddHHmmss>.json en la carpeta de trabajo de su plan, `alcance tarea eliminar` '
                            'quita de su plan una tarea que no está completada ni abandonada y `adaptar tarea abandonar` cierra '
                            'una con un motivo.',
}
