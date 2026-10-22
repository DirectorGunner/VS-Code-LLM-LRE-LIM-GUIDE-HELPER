# kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"messages"}
"""Spanish catalogue text for scope: help."""

from __future__ import annotations

PACK: dict[str, str] = {
 'help.leaf.scope.answer.unanswered': 'Muestra las preguntas abiertas, primero las formuladas originalmente más recientemente, con el ID de cada pregunta, el ID del registro principal, la hora de creación original y el texto completo. Las marcas de tiempo iguales utilizan el ID de pregunta para mantener un orden estable. La lista es una sola instantánea; responder una pregunta después sigue validando su estado actual.\n'
                                      '\n'
                                      'Cuando tanto la entrada como la salida son terminales, muestra automáticamente diez preguntas por página. Enter o S avanza; X, Ctrl+C o el fin de la entrada termina correctamente. --salida_json, --archivo_de_salida y la entrada o salida redirigidas nunca solicitan interacción.\n'
                                      '\n'
                                      'Utilice `--archivo_de_salida <cantidad> recientes` para las preguntas abiertas más recientes o `--archivo_de_salida <cantidad> antiguas` para las más antiguas. La cantidad debe ser un entero decimal positivo. El informe contiene como máximo esa cantidad de preguntas, incluido un informe vacío válido cuando no queda ninguna.\n'
                                      '\n'
                                      'Los informes se guardan bajo KAIZEN/generation/reports como yyyyMMddHHmmss_1_unanswered_questions_current.md o yyyyMMddHHmmss_1_unanswered_questions_oldest.md, con hora UTC. Si el nombre existe, la secuencia avanza a 2, 3 y siguientes, conservando todos los archivos existentes. Cada informe indica su hora de observación y la raíz de datos de origen. La respuesta proporciona la ruta, la cantidad real y el '
                                      'SHA-256.',
 'unanswered.cleanup_failed': 'el informe incompleto aún existe después de eliminarlo',
 'error.unanswered_outputfile': '{flag_outputfile} requiere una cantidad y un orden.',
 'error.unanswered_count': 'Cantidad inválida para {flag_outputfile}: {value}.',
 'error.unanswered_order': 'Orden inválido para {flag_outputfile}: {value}.',
 'error.unanswered_report_path': 'El destino del informe se redirige fuera de su ubicación designada: {path}.',
 'error.unanswered_report_write': 'No se pudo escribir el informe en {path}: {reason}.',
 'error.unanswered_report_unidentified': 'No se pudo verificar la identidad del archivo; puede quedar un informe incompleto en {path}: {reason}.',
 'deny.unanswered_outputfile': 'proporcione una cantidad decimal positiva y un orden, por ejemplo {example}',
 'deny.unanswered_count': 'pase una cantidad decimal positiva no mayor que {maximum}, por ejemplo {example}',
 'deny.unanswered_order': 'utilice {current} u {oldest} como segundo valor, por ejemplo {example}',
 'deny.unanswered_report_path': 'restaure generation/reports como directorios comunes bajo KAIZEN y vuelva a intentar',
 'deny.unanswered_report_write': 'restaure el acceso de escritura a {path} y vuelva a intentar; inspeccione el motivo informado',
 'deny.unanswered_report_unidentified': 'inspeccione {path} y elimínelo solo si es el informe incompleto de esta solicitud fallida; luego vuelva a intentar',
 'help.leaf.scope.task.create': 'La tarea se lee de TASK_CREATE_<yyyyMMddHHmmss>.json situado directamente en la carpeta de trabajo del plan que indica; se rechaza un archivo en cualquier otro lugar, y cada nombre se usa una sola vez por plan. La tarea se agrega al final de la lista de tareas e incluye título, resumen, acción y destino, con ruta_destino para un move.',
 'help.leaf.scope.task.revise': (
    'La revisión se lee de TASK_REVISION_<yyyyMMddHHmmss>.json situado directamente en la carpeta de trabajo del plan de la tarea; se rechaza un archivo en cualquier otro lugar, y cada nombre se usa una sola vez por plan. `revisar` escribe la siguiente '
    'revisión de la tarea y la devuelve a ready, ya estuviera en ready, completed o abandoned. Su plan conserva su propia revisión y pasa a progressing cuando estaba en implemented, completed o abandoned, y en otro caso toma el estado que le dan sus '
    'tareas, y el programa superior al plan lo sigue.'
 ),
 'help.leaf.scope.answer.create': (
    'Utilice el ID de la pregunta con --id y un archivo JSON que contenga {"respuesta": "Su respuesta"} con --entrada_json. La CLI resuelve el registro principal y valida la respuesta antes de guardarla. Las comprobaciones de revisión y hash de contenido son opcionales; proporciónelas para rechazar cambios posteriores a su lectura. Las comprobaciones omitidas vinculan la pregunta y el '
    'registro principal actuales cuando comienza la escritura. La atribución de la respuesta queda sin registrar salvo que se proporcione respondido_por. Las citas de evidencia son opcionales y se comprueban cuando se proporcionan.'
 ),
 'help.leaf.scope.answer.revise': (
    'Utilice el ID de la pregunta con --id y un archivo JSON que contenga {"respuesta": "Su respuesta"} con --entrada_json. La CLI resuelve el registro principal y valida la respuesta antes de guardarla. Las comprobaciones de revisión y hash de contenido son opcionales; proporciónelas para rechazar cambios posteriores a su lectura. Las comprobaciones omitidas vinculan la pregunta y el '
    'registro principal actuales cuando comienza la escritura. La atribución de la respuesta queda sin registrar salvo que se proporcione respondido_por. Las citas de evidencia son opcionales y se comprueban cuando se proporcionan.'
 ),
 'deny.answer_evidence_example': 'work/decision.txt:12',
 'deny.answer_evidence_action': 'asigne a evidence_ref una cita relativa al repositorio como {example}, u omita este campo opcional; utilice path[:line[-line]] [@edition] [#pincite]',
 'deny.answer_question_integrity': 'restaure la pregunta a partir de evidencia verificada antes de responderla',
 'identifier.question': 'pqa_...',
 'identifier.answer': 'pqa_...',
 'identifier.record': '<g_..., prg_... o p_...>',
'runtime.scope.planning.plan_stale': 'lee la revisión actual del plan con `{command_scope_plan_return}` y vuelve '
                                      'a enviar la solicitud',
 'runtime.scope.planning.program_order_all': 'enumera exactamente una vez cada id de plan miembro del programa, '
                                             'en el orden en que se ejecutan los planes; '
                                             '`{command_scope_program_return}` los enumera',
 'runtime.scope.planning.program_reorder_abandoned': 'revisa el programa abandonado antes de reordenar sus '
                                                     'miembros',
 'runtime.scope.planning.task_delete_has_work': 'solo se elimina una tarea que no esté completada ni abandonada; '
                                                'una tarea completada o abandonada permanece como historial, y '
                                                '`{command_adapt_task_abandon}` cierra una tarea con trabajo '
                                                'realizado',
 'runtime.scope.planning.task_delete_last': 'un plan conserva al menos una tarea; revisa esta tarea con '
                                            '`{command_scope_task_revise}` o abandónala con '
                                            '`{command_adapt_task_abandon}`',
 'runtime.scope.planning.task_delete_parent_abandoned': 'revisa el plan abandonado antes de eliminar sus tareas',
 'runtime.scope.planning.task_delete_referenced': 'un bloqueo, una evaluación de bloqueo o un adjunto de sesión '
                                                  'nombra una revisión de esta tarea, así que sus filas permanecen; '
                                                  '`{command_adapt_task_abandon}` la cierra',
 'runtime.scope.planning.task_move_anchor': 'nombra como id_de_tarea_anterior una tarea de este plan que no esté '
                                            'entre ids_de_tareas, o déjalo fuera para mover las tareas al principio',
 'runtime.scope.planning.task_move_ids': 'nombra una sola vez cada tarea que se mueve, por el id de una tarea de '
                                        'este plan; `{command_scope_plan_return}` las enumera',
 'runtime.scope.planning.task_move_settled': 'mueve solo tareas ready; las tareas completadas y abandonadas '
                                             'conservan el orden en que se ejecutaron',
 'runtime.scope.planning.task_reorder_parent_abandoned': 'revisa el plan abandonado antes de reordenar sus tareas',
'runtime.scope.records.rehash_missing_revision': 'detente e informa el registro al propietario; falta su '
                                                  'revisión actual y el recálculo de hashes solo actualiza los '
                                                  'hashes de las revisiones almacenadas',
 'runtime.scope.records.rehash_pending_publication': 'completa o cancela la publicación de doctrina indicada y '
                                                     'vuelve a intentar el recálculo de hashes; sus aprobaciones '
                                                     'dejarían de coincidir con los resúmenes recalculados',
 'runtime.scope.records.rehash_restore_trigger': 'ejecuta `{command_manage_database_reconcile}` para restaurar el '
                                                 'disparador de la tabla de revisiones que solo permite agregar '
                                                 'registros y vuelve a intentar el recálculo de hashes',
 'runtime.scope.records.rehash_rollback': 'se revirtió el recálculo de hashes y no cambió nada; detente e informa '
                                          'la diferencia al propietario',
 'runtime.scope.records.tasks_array': 'tasks debe ser una matriz de objetos',
    'runtime.scope.records.source_field': 'indica {field} en la carga de {flag_input_json}',
'runtime.scope.answer.attribution': 'indica quién respondió: owner, model o joint',
 'runtime.scope.area.unavailable': 'esta área está en desarrollo; no se atienden invocaciones hasta que la '
                                   'función esté diseñada',
 'runtime.scope.qa.action_surface': 'invoca uno de los verbos de `kaizen.py {command_scope_question}` o '
                                    '`kaizen.py {command_scope_answer}`; cada uno identifica su propia '
                                    'acción',
 'runtime.scope.qa.action_unknown': 'usa un verbo documentado de `{command_scope_question}`',
 'runtime.scope.qa.answer_text_required': 'indica {what} en {flag_input_json}',
 'runtime.scope.qa.attribution': 'indica quién respondió: owner, model o joint',
 'runtime.scope.qa.limit_positive': 'proporciona un entero positivo en {flag_limit}',
 'runtime.scope.qa.question_changed': 'lee la pregunta actual antes de editarla',
 'runtime.scope.qa.question_required': 'indica question en {flag_input_json}',
 'runtime.scope.qa.question_retry': 'inspecciona la pregunta y vuelve a intentarlo',
 'runtime.scope.qa.question_unknown': 'verifica el id de la fila con `{command_scope_question_search}`',
 'runtime.scope.qa.record_required': 'indica el {kind} al que se vincula esta escritura mediante '
                                     '{flag_id}, o como record_id en {flag_input_json} si el verbo acepta '
                                     'ese campo',
 'runtime.scope.qa.record_unknown': 'indica el id de un registro {_RECORD_TYPES} existente',
 'runtime.scope.qa.revision_changed': 'lee la revisión actual del registro antes de escribir la pregunta',
 'runtime.scope.qa.revision_missing': 'repara la referencia a la revisión actual del registro antes de '
                                      'escribir una pregunta',
 'runtime.scope.qa.supersede_reason': 'indica supersede_reason en {flag_input_json}',
 'runtime.scope.qa.turn_type': 'indica el id del turno de sesión como una cadena de texto, u omítelo',
 'runtime.scope.qa.turn_unknown': 'indica un turno de sesión registrado, u omite turn_id si no se conoce '
                                  'el turno',
 'runtime.scope.question.revision_conflict': 'revisa la pregunta o sustitúyela, pero no hagas ambas cosas',
 'runtime.scope.initialize.conflict': 'indica solo {flag_initialize} para asignar la carpeta de trabajo y '
                                      'después solo {flag_input_json} con la ruta de PLAN_INITIALIZE.json que '
                                      'responde',
 'runtime.scope.initialize.words': 'indica tres o cuatro palabras en minúsculas de la a a la z unidas por guiones '
                                   'bajos, de {limit} caracteres como máximo, como en `kaizen.py {command_create} '
                                   '{flag_initialize} plan_tooling_redesign_work`',
 'runtime.scope.request.allocation_bound': 'esta carpeta de trabajo ya pertenece al plan {plan_id}; revisa ese plan '
                                           'con `{command_revise}` y un archivo de revisión en esta carpeta, o '
                                           'inicializa una carpeta nueva para un plan nuevo',
 'runtime.scope.request.allocation_unknown': 'la carpeta no es una asignación registrada; ejecuta '
                                             '`{command_initialize}` para asignar una, o usa una asignación no '
                                             'vinculada que aparezca en unbound_allocations',
 'runtime.scope.request.file_name': 'nombra el archivo exactamente {required}, directamente en la carpeta de trabajo',
 'runtime.scope.request.file_required': 'no se indicó ningún archivo de solicitud; ejecuta `{command_initialize}` '
                                        'para asignar una carpeta de trabajo, o indica en {flag_input_json} el '
                                        'PLAN_INITIALIZE.json de una asignación no vinculada que aparezca en '
                                        'unbound_allocations',
 'runtime.scope.request.file_used': 'este nombre de archivo ya se usó para este plan; escribe la solicitud como '
                                    '{next_name} e indica ese archivo',
 'runtime.scope.request.batch_plans': 'las líneas nombran tareas de los planes {plans}; escribe un '
                                      'archivo TASK_REVISION_<yyyyMMddHHmmss>.jsonl por plan, directamente en '
                                      'la carpeta de trabajo de ese plan, y envía cada uno',
 'runtime.scope.request.folder_mismatch': 'el archivo debe estar directamente en la carpeta de trabajo propia del '
                                          'plan, {plan_work_path}',
 'runtime.scope.request.outside_work': 'el archivo de solicitud debe estar directamente en una carpeta de trabajo '
                                       'asignada; ejecuta `{command_initialize}` para asignar una',
 'runtime.scope.request.plan_unbound': 'el registro no tiene ninguna carpeta de trabajo registrada; vincúlala una '
                                       'sola vez con `{command_revise}` y un archivo '
                                       'PLAN_BIND_<yyyyMMddHHmmss>.json situado directamente en cualquier carpeta '
                                       'de trabajo, con expected_revision_id y work_path, la carpeta que se registra',
 'runtime.scope.request.revision_file_required': 'no se indicó ningún archivo de solicitud; escribe {form} '
                                                 'directamente en la carpeta de trabajo del plan {work_path} e '
                                                 'indícalo con {flag_input_json}',
 'runtime.scope.request.work_path_invalid': 'indica work_path como work/<folder name> de una carpeta existente '
                                            'situada directamente bajo la carpeta work',
 'runtime.scope.request.work_path_set': 'el registro ya está vinculado a {work_path}; la vinculación ocurre una sola '
                                        'vez, así que revísalo con un archivo de revisión en esa carpeta',
 'runtime.scope.task.action_value': 'indica action como create, edit, move, read, query, run o delete',
 'runtime.scope.task.destination_move_only': 'quita destination; solo una tarea move tiene una',
 'runtime.scope.task.plan_required': 'vuelve a enviar la solicitud con {flag_plan} <id del plan al que '
                                     'pertenece>',
 'runtime.scope.tasklist.empty': 'enumera al menos una tarea en TASKLIST.json; un plan tiene al menos una tarea',
 'runtime.scope.tasklist.in_plan_file': 'mueve las tareas a TASKLIST.json junto a PLAN_INITIALIZE.json; '
                                        'PLAN_INITIALIZE.json contiene solo los campos del plan',
 'runtime.scope.tasklist.missing': 'escribe TASKLIST.json en {path}, junto a PLAN_INITIALIZE.json, y vuelve a '
                                   'ejecutar el comando de creación',
 'runtime.scope.tasklist.revision_shape': 'indica tasks como una matriz de objetos en el orden del archivo: una '
                                          'tarea existente como un objeto con su id y los campos que cambian, cada '
                                          'id como máximo una vez y de la lista de tareas actual, o una tarea nueva '
                                          'con title, summary, action y target y sin id',
 'runtime.scope.tasklist.target': 'corrige el destino de la tarea {task_number}, {target}, en el archivo de la '
                                  'lista de tareas y vuelve a ejecutar el comando',
 'runtime.scope.transcript.origin': 'vuelve a enviar la solicitud con {flag_yt} <id o URL del video>; no '
                                    'hay otro origen habilitado',
 'runtime.scope.transcript.unavailable': 'verifica el id del video y que YouTube ofrezca subtítulos en '
                                         'inglés; luego vuelve a enviar la solicitud'
,
 'help.leaf.scope.plan.create': (
    'Un plan se crea en dos llamadas. --inicializar <words> asigna work/<yyyyMMddHHmm>_<words>/ bajo la raíz '
    'de datos del proyecto y responde las rutas de PLAN_INITIALIZE.json y TASKLIST.json que deben escribirse '
    'allí. Después, --entrada_json <esa carpeta>/PLAN_INITIALIZE.json crea el plan, lee TASKLIST.json junto a '
    'él en la misma llamada y guarda la carpeta como work_path del plan. Se rechaza cualquier otra ruta de '
    'solicitud, y también una carpeta que ya contiene un plan. TASKLIST.json contiene al menos una tarea, y '
    'cada tarea incluye título, resumen, acción y destino, con ruta_destino para un move.\n\n'
    'Un plan sigue las reglas y definiciones publicadas del proyecto, que constituyen su especificación de '
    'diseño; por eso ids_doctrinales debe indicar al menos una mediante su identificador visible, como '
    'KAI-001. Una solicitud sin ids_doctrinales o con una lista vacía se rechaza con DENIED_REQUIRED_FIELDS '
    'y no escribe nada. Solo se puede indicar una regla o definición publicada; un borrador que nunca se '
    'haya publicado se rechaza. La lista puede revisarse para hacerla más completa antes de implementar el '
    'plan. Cada identificador se guarda junto con el identificador permanente del elemento, tal como eran al '
    'escribir el registro, y `devolver` muestra los identificadores guardados. Agrega --ids_permanentes para '
    'indicar identificadores permanentes en lugar de visibles.'),
 'help.leaf.scope.plan.revise': (
    'Una revisión se lee de un archivo situado directamente en la carpeta de trabajo propia del plan, '
    'nombrado según lo que cambia. PLAN_REVISION_<yyyyMMddHHmmss>.json revisa el registro del plan. '
    'TASKLIST_REVISION_<yyyyMMddHHmmss>.json revisa la lista de tareas en una sola llamada: una entrada que '
    'nombra un id de tarea existente conserva o revisa esa tarea, una entrada sin id agrega una tarea, una '
    'tarea ready omitida se elimina y el orden de la lista es el nuevo orden de las tareas. Cada nombre se usa '
    'una sola vez por plan; la marca de tiempo, en UTC con segundos, forma el siguiente.\n\nUn plan creado antes '
    'de que se registraran las carpetas de trabajo no tiene work_path, y su primer archivo de revisión es '
    'PLAN_BIND_<yyyyMMddHHmmss>.json, situado directamente en cualquier carpeta de trabajo y con '
    'expected_revision_id y work_path; work_path nombra la carpeta que se registra, una sola vez.\n\n'
    'Para cambiar las reglas y definiciones que sigue el plan, proporciona ids_doctrinales en el archivo '
    'JSON junto con expected_revision_id, o usa --id con --ids_doctrinales, por ejemplo --ids_doctrinales '
    'KAI-001,EXT-001, sin archivo JSON. La forma con indicadores reemplaza la lista de la revisión actual '
    'del plan y no cambia ningún otro campo. Las dos formas no pueden combinarse. La lista indicada '
    'reemplaza la guardada y se rechaza una lista vacía; un plan sin lista guardada sigue sin ella hasta que '
    'una revisión la indique. Agrega --ids_permanentes para indicar identificadores permanentes en lugar de '
    'visibles.'),
 'help.leaf.scope.research.create': (
    'Un registro de investigación se crea en dos llamadas. --inicializar <words> asigna '
    'work/<yyyyMMddHHmm>_<words>/ bajo la raíz de datos del proyecto y responde las rutas de '
    'PLAN_INITIALIZE.json y TASKLIST.json que deben escribirse allí. Después, --entrada_json <esa '
    'carpeta>/PLAN_INITIALIZE.json crea el registro, lee TASKLIST.json junto a él en la misma llamada y guarda '
    'la carpeta como work_path del registro. Se rechaza cualquier otra ruta de solicitud, y también una '
    'carpeta que ya contiene un registro. TASKLIST.json contiene al menos una tarea, y cada tarea incluye '
    'título, resumen, acción y destino, con ruta_destino para un move.\n\n'
    'Un registro de investigación sigue las reglas y definiciones publicadas del proyecto, que constituyen '
    'su especificación de diseño; por eso ids_doctrinales debe indicar al menos una mediante su '
    'identificador visible, como KAI-001. Una solicitud sin ids_doctrinales o con una lista vacía se rechaza '
    'con DENIED_REQUIRED_FIELDS y no escribe nada. Solo se puede indicar una regla o definición publicada; '
    'un borrador que nunca se haya publicado se rechaza. La lista puede revisarse para hacerla más completa '
    'antes de implementar la investigación. Cada identificador se guarda junto con el identificador '
    'permanente del elemento, tal como eran al escribir el registro, y `devolver` muestra los '
    'identificadores guardados. Agrega --ids_permanentes para indicar identificadores permanentes en lugar '
    'de visibles.'),
 'help.leaf.scope.research.revise': (
    'Una revisión se lee de un archivo situado directamente en la carpeta de trabajo propia del registro, '
    'nombrado según lo que cambia. PLAN_REVISION_<yyyyMMddHHmmss>.json revisa el registro. '
    'TASKLIST_REVISION_<yyyyMMddHHmmss>.json revisa la lista de tareas en una sola llamada: una entrada que '
    'nombra un id de tarea existente conserva o revisa esa tarea, una entrada sin id agrega una tarea, una '
    'tarea ready omitida se elimina y el orden de la lista es el nuevo orden de las tareas. Cada nombre se usa '
    'una sola vez por registro; la marca de tiempo, en UTC con segundos, forma el siguiente.\n\nUn registro '
    'creado antes de que se registraran las carpetas de trabajo no tiene work_path, y su primer archivo de '
    'revisión es PLAN_BIND_<yyyyMMddHHmmss>.json, situado directamente en cualquier carpeta de trabajo y con '
    'expected_revision_id y work_path; work_path nombra la carpeta que se registra, una sola vez.\n\n'
    'Para cambiar las reglas y definiciones que sigue el registro de investigación, proporciona '
    'ids_doctrinales en el archivo JSON junto con expected_revision_id, o usa --id con --ids_doctrinales, '
    'por ejemplo --ids_doctrinales KAI-001,EXT-001, sin archivo JSON. La forma con indicadores reemplaza la '
    'lista de la revisión actual del registro de investigación y no cambia ningún otro campo. Las dos formas '
    'no pueden combinarse. La lista indicada reemplaza la guardada y se rechaza una lista vacía; un registro '
    'de investigación sin lista guardada sigue sin ella hasta que una revisión la indique. Agrega '
    '--ids_permanentes para indicar identificadores permanentes en lugar de visibles.')}
