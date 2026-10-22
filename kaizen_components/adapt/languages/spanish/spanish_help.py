# kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"messages"}
"""Spanish catalogue text for adapt: help."""

from __future__ import annotations

PACK: dict[str, str] = {'help.leaf.adapt.delegation.prepare': (
    'Antes de preparar:\nRegistre las decisiones del usuario mediante alcance pregunta preguntar y alcance respuesta crear. Las fuentes vinculantes deben ser preguntas respondidas atribuidas a owner o joint; el material producido solo por el modelo es evidencia de apoyo.\nEl agente principal organiza esas decisiones en un núcleo y archivos condicionales completos dentro de su directorio '
    'asignado en work/. La CLI comprueba y conserva el paquete.\n\nEl manifiesto de especificación es un archivo JSON que contiene:\n    format: 1\n    core: {path, sha256}\n    sections: [{key, path, sha256, covers, load_when}]\n    sources: [{id, content_hash, record_id, revision_id, role}]\n    coverage: [{source_id, requirement, targets}]\nLas rutas son relativas al manifiesto. Cada sección '
    'indica qué abarca y cuándo debe leerse. Una fuente identifica su fila de preguntas y respuestas, la revisión y el hash coincidentes y el rol binding o supporting. La cobertura asigna cada requisito de fuente vinculante a core o a las claves de secciones.\n\nVincule el manifiesto al plan; reemplace los IDs de ejemplo y la ruta WORK:\n    kaizen.py alcance plan revisar --id PLAN_ID '
    '--entrada_json binding.json\nbinding.json:\n    {\n      "id_de_revisión_esperada": "CURRENT_PLAN_REVISION_ID",\n      "ruta_de_especificación_de_diseño": "work/WORK/design.json"\n    }\nUtilice alcance investigación revisar para un registro de investigación. Consulte alcance plan revisar --ayuda o alcance investigación revisar --ayuda para ver otros campos.\nLos programas utilizan las '
    'revisiones de miembros fijadas en su manifiesto de programa. Después de vincular la especificación de un miembro, actualice la lista de miembros del programa a esa revisión cuando sea necesario: kaizen.py alcance programa revisar --ayuda.\n\nRedacte la asignación en request.json:\n    {\n      "título": "Trabajo de almacenamiento",\n      "resumen": "Implemente los cambios de almacenamiento '
    'acordados.",\n      "cuerpo": "Archivos permitidos: ... Archivos prohibidos: ... Comprobaciones obligatorias: ...",\n      "contenido_json": {"verification": {"required_checks": ["unit_tests"]}}\n    }\nEl identificador puede designar un programa, plan, registro de investigación o tarea. Para seleccionar varias tareas, proporcione el ID de su plan o registro de investigación y agregue '
    'ids_de_tareas: ["t_...", "t_..."].\nUna solicitud de plan o tarea incluye el núcleo de la especificación y los enlaces condicionales. Una solicitud de programa enumera enlaces al núcleo e índice de cada miembro, que deben abrirse antes de trabajar en él.\nEl cuerpo final ensamblado, incluido el texto generado, debe respetar delegation.body_character_limit, configurado en 81920 caracteres. Reduzca '
    'el contenido inmediato mediante detalle progresivo cuando sea demasiado extenso.\nLa lista opcional verification.required_checks de contenido_json identifica las comprobaciones que el agente principal debe respaldar con evidencia antes de que un resultado pueda aprobar verificar delegación comprobar.\nLa preparación devuelve un ID de paquete de solicitud y conserva las revisiones de origen'
    ' seleccionadas. Siguiente: kaizen.py adaptar delegación devolver --ayuda.'
 ),
 'help.leaf.adapt.delegation.return': 'Lea el cuerpo guardado, los metadatos de quien invoca el comando, las rutas de fuentes, los datos de integridad y los enlaces entre solicitudes y resultados. Una solicitud enumera sus respuestas registradas; una respuesta identifica su solicitud.\n'
                                      '\n'
                                      'Entregue la asignación guardada a un agente trabajador mediante su anfitrión de agentes. El anfitrión inicia al trabajador. Para un programa, abra el núcleo e índice de cada miembro antes de ejecutarlo. Abra los archivos condicionales completos cuando se cumplan sus condiciones de lectura.\n'
                                      'El paquete conserva sus fuentes originales después de cambios posteriores del plan o de las preguntas y respuestas. Compruebe content_hash_verified y cualquier source_integrity_ok/source_problems antes de confiar en él; se informan los archivos administrados modificados o faltantes.\n'
                                      '\n'
                                      'Para registrar la respuesta del trabajador: kaizen.py adaptar delegación aceptar --ayuda.',
 'help.leaf.adapt.delegation.search': (
    '--id coincide con el destino exacto de programa, plan, investigación o tarea. --consulta busca en el texto de los paquetes; los resultados contienen metadatos acotados. --límite establece el máximo de filas devueltas.\n--estatus sin_responder o respondido selecciona solo solicitudes. sin_responder significa que no hay un resultado registrado; respondido significa que hay al menos uno. '
    'Estos estados describen respuestas almacenadas, no si el trabajador sigue activo ni la aprobación de la verificación.\n\nBusque solicitudes sin responder para un destino:\n    kaizen.py adaptar delegación buscar --id TARGET_ID --estatus sin_responder --límite 20\nIncluya un objetivo, programa o plan y todos sus descendientes:\n    kaizen.py adaptar situación informar --id '
    'GOAL_PROGRAM_OR_PLAN_ID\nEl informe omite los cuerpos de paquetes y omite la lista de delegación cuando está vacía. historical_unlinked marca solicitudes cuyo vínculo anterior nunca se registró; no demuestra que haya trabajo inconcluso.\n\nLea un paquete seleccionado: kaizen.py adaptar delegación devolver --ayuda.'
 ),
 'help.leaf.adapt.delegation.accept': (
    'Pase el ID del paquete de solicitud original mediante --id y proporcione un archivo de resultado:\n    kaizen.py adaptar delegación aceptar --id REQUEST_PACKET_ID --entrada_json result.json\nresult.json:\n    {\n      "título": "Resultado de almacenamiento",\n      "resumen": "Se completaron los cambios de almacenamiento solicitados.",\n      "cuerpo": "Archivos modificados: ... Aprobado: ... '
    'Fallido: ... No ejecutado: ..."\n    }\nEl resultado copia el destino y la identidad de origen de la solicitud. Su cuerpo debe respetar delegation.body_character_limit, configurado en 81920 caracteres. Varios resultados pueden responder a la misma solicitud.\nEl primer resultado hace que la solicitud quede respondida y la elimina del informe de delegaciones abiertas. La aceptación registra una '
    'respuesta; el agente principal aún revisa el alcance, los cambios y la evidencia de verificación antes de completar tareas. La finalización de tareas y de planes son operaciones separadas.\n\nRevise los resultados registrados: kaizen.py adaptar delegación devolver --ayuda.\nCompruebe la evidencia de revisión: kaizen.py verificar delegación comprobar --ayuda.\nDespués de la verificación, '
    'consulte los detalles de finalización de tareas: kaizen.py adaptar tarea completar --ayuda.'
 ),
 'help.leaf.adapt.task.complete': (
    'La finalización comprueba la acción declarada de la tarea contra el sistema de archivos: el objetivo de un create debe existir, el objetivo de un edit debe existir con un hash cambiado y el objetivo de un move debe haber desaparecido mientras su '
    'destino conserva su hash. Para una tarea delete, primero mueve el objetivo a recycle/ de la carpeta del plan junto con un registro. Al completar una tarea create, edit o move, las líneas base de las tareas ready posteriores sobre el mismo archivo se '
    'actualizan al archivo tal como está ahora.\n\n'
    'Una tarea run cuyo destino es un archivo de módulo de prueba bajo tests/ se completa solo cuando `verificar prueba ejecutar` ha registrado una ejecución de ese módulo desde que se creó la tarea. '
    'Una tarea run cuyo destino es cualquier otro archivo de código que analiza el análisis de código, salvo kaizen.py, se completa solo cuando `verificar auditoría analizar` ha registrado ese archivo '
    'tal como está, comprobado desde que se creó la tarea y sin ningún hallazgo.\n\n'
    'Al invocar desde $KAIZEN o sus subcarpetas también se permiten objetivos de eliminación externos, que se reciclan en la carpeta work del plan de Kaizen. Desde un proyecto, los objetivos deben estar '
    'dentro de su raíz de código o de datos. Las raíces protegidas, los almacenes de datos, los enlaces y el contenido de recycle siguen excluidos.'
 ),
 'identifier.packet': 'PACKET_ID',
 'identifier.delegation_target': 'PROGRAM_PLAN_RESEARCH_OR_TASK_ID',
 'identifier.delegation_request': 'REQUEST_PACKET_ID',
 'identifier.learning': 'l_...',
 'identifier.situation': '<g_..., prg_... o p_...>',
 'identifier.resume.plan': 'p_...',
 'identifier.resume.research': 'p_...',
 'identifier.resume.program': 'prg_...',
 'help.area.adapt.delegation': 'Flujo de trabajo:\n'
                               '\n'
                               '1. Acuerde el diseño con el usuario; registre las decisiones mediante alcance pregunta preguntar y alcance respuesta crear.\n'
                               '2. Organice el diseño en un núcleo pequeño y archivos condicionales completos, cada uno con una condición de lectura.\n'
                               '3. Vincule esa especificación a una revisión de plan. La ayuda de preparación explica el manifiesto y el vínculo.\n'
                               '4. Prepare una asignación para el destino elegido; mantenga su cuerpo final dentro del límite de caracteres configurado.\n'
                               '5. Recupere la solicitud guardada y entréguela a un agente trabajador. Su anfitrión de agentes inicia al trabajador.\n'
                               '6. Siga las solicitudes sin responder mediante buscar o adaptar situación informar para toda la jerarquía.\n'
                               '7. Acepte la respuesta del trabajador, vinculada a la solicitud original.\n'
                               '8. Revise el alcance, los cambios y la evidencia; utilice verificar delegación comprobar antes de completar el trabajo.\n'
                               '\n'
                               'Abra únicamente los detalles del paso que necesita:\n'
                               '    kaizen.py adaptar delegación preparar --ayuda\n'
                               '    kaizen.py adaptar delegación devolver --ayuda\n'
                               '    kaizen.py adaptar delegación buscar --ayuda\n'
                               '    kaizen.py adaptar delegación aceptar --ayuda\n'
                               '    kaizen.py verificar delegación comprobar --ayuda',
 'runtime.adapt.planning.completion_prefix_invalid': 'declara en el paquete de idioma un prefijo de pregunta de finalización no vacío y sin espacios alrededor',
 'runtime.adapt.planning.completion_prefix': '¿Está completo este plan?',
 'runtime.adapt.planning.action_invalid': 'indica complete o abandon; todos los demás estados se derivan del '
                                          'trabajo que hay bajo el registro',
 'runtime.adapt.planning.checkpoint_context_limit': 'envía una nota de navegación más breve; no dupliques la '
                                                    'prosa del programa, del plan ni de la tarea',
 'runtime.adapt.planning.checkpoint_context_type': 'proporciona resume_context como una cadena de texto',
 'runtime.adapt.planning.checkpoint_expected': 'proporciona el id de punto de control que devuelve '
                                               '`{command_adapt_program_resume}`, o null explícito en JSON para '
                                               'un programa que no tenga uno',
 'runtime.adapt.planning.checkpoint_nullable_id': 'proporciona {field} como una cadena de texto no vacía, o null',
 'runtime.adapt.planning.checkpoint_program_ready': 'una nota de reanudación se escribe bajo un programa en '
                                                    'estado ready o progressing; revisa el programa para '
                                                    'devolverlo al trabajo',
 'runtime.adapt.planning.checkpoint_stale': 'reanuda el programa con `{command_adapt_program_resume}` y vuelve a '
                                            'enviar la solicitud con el id de punto de control que devuelve',
 'runtime.adapt.planning.completion_authority': 'el interruptor owner_completes del tipo de registro es true, por '
                                                'lo que la aprobación registrada del propietario lo completa. '
                                                'Pregunta "{COMPLETION_QUESTION_PREFIX} ..." mediante '
                                                '`{command_scope_question_ask}`, pide al propietario que responda '
                                                'con {decision_field}={approved} para esta revisión exacta y vuelve a '
                                                'intentar',
 'runtime.adapt.planning.goal_abandoned': 'revisa el objetivo abandonado antes de implementarlo o completarlo',
 'runtime.adapt.planning.goal_completed': 'un objetivo completado solo cambia de estado mediante una revisión',
 'runtime.adapt.planning.goal_not_implemented': 'implementa el objetivo antes de completarlo; el estado completed '
                                                'solo sigue al estado implemented',
 'runtime.adapt.planning.goal_ready_work': 'completa o abandona cada registro en estado ready que enumera el '
                                           'objetivo, o revisa el objetivo, antes de implementarlo',
 'runtime.adapt.planning.group_abandoned': 'revisa cada plan abandonado para devolverlo al trabajo, o sácalo '
                                           'del grupo con `{command_scope_plan_revise}` y de los miembros del '
                                           'programa con `{command_scope_program_revise}`',
 'runtime.adapt.planning.group_members': 'incluye todos los planes del grupo, y únicamente esos, entre los '
                                         'miembros del programa mediante `{command_scope_program_revise} '
                                         '{flag_id} {id}`',
 'runtime.adapt.planning.group_missing': 'indica un grupo de planes al que pertenezca un registro de plan o '
                                         'investigación; `{command_scope_plan_search}` enumera los planes con sus '
                                         'grupos',
 'runtime.adapt.planning.plan_abandoned': 'revisa el registro de {noun} abandonado antes de completarlo',
 'runtime.adapt.planning.plan_completed': 'un registro de {noun} completado solo cambia de estado mediante una '
                                          'revisión',
 'runtime.adapt.planning.plan_not_implemented': 'completa o abandona primero cada tarea del registro de {noun}; '
                                                'el estado completed solo sigue al estado implemented, que la '
                                                'herramienta establece cuando cada tarea está completed o abandoned',
 'runtime.adapt.planning.plan_resume_abandoned': 'revisa el registro de {plan_type} abandonado antes de '
                                                 'reanudarlo',
 'runtime.adapt.planning.plan_resume_completed': 'revisa el registro de {plan_type} completado para añadir '
                                                 'tareas antes de reanudarlo',
 'runtime.adapt.planning.plan_resume_implemented': 'completa el registro de {plan_type} implementado, o '
                                                   'revísalo para añadir tareas antes de reanudarlo',
 'runtime.adapt.planning.plan_state_written': 'el estado del registro se deriva de sus tareas y se escribe en la '
                                              'misma escritura: ready, progressing, implemented o abandoned',
 'runtime.adapt.planning.plan_unbound': 'el plan no tiene carpeta de trabajo; vincúlalo con alcance plan revisar y '
                                       'un archivo PLAN_BIND_<yyyyMMddHHmmss>.json situado directamente en cualquier '
                                       'carpeta de trabajo, con work_path, la carpeta que se registra, antes de '
                                       'completar una tarea delete',
 'runtime.adapt.planning.program_abandoned': 'revisa el programa abandonado antes de completarlo',
 'runtime.adapt.planning.program_completed': 'un programa completado solo cambia de estado mediante una revisión',
 'runtime.adapt.planning.program_not_implemented': 'resuelve primero cada miembro del programa; el estado completed '
                                                   'solo sigue al estado implemented, que la herramienta establece '
                                                   'cuando cada tarea bajo él está completed o abandoned',
 'runtime.adapt.planning.recycle_folder_changed': '{path} apareció bajo {target} durante el traslado; los archivos '
                                                  'movidos permanecen en recycle/; elimina o recicla el archivo '
                                                  'nuevo y vuelve a ejecutar {command_adapt_task_complete}',
 'runtime.adapt.planning.recycle_missing': 'el objetivo de eliminación {target} no existe y no se recicló nada '
                                           'para la tarea {task_id}; revisa el objetivo de la tarea',
 'runtime.adapt.planning.recycle_name_length': 'el nombre reciclado {name} supera los 255 caracteres; revisa el '
                                               'objetivo de la tarea',
 'runtime.adapt.planning.recycle_outside': 'revisa el objetivo de la tarea: se excluyen las raíces, los enlaces, '
                                           'db/ y runtime/ de la raíz de datos y el contenido de recycle/; desde '
                                           'un proyecto, el objetivo también debe estar dentro de su raíz de '
                                           'código o de datos. Desde $KAIZEN o sus subcarpetas se permiten '
                                           'objetivos externos en planes de Kaizen',
 'runtime.adapt.planning.recycle_rerun': 'el traslado se detuvo en {failed_path} después de mover {moved_count} '
                                         'archivo(s); corrige la causa y vuelve a ejecutar '
                                         '{command_adapt_task_complete} --id {task_id} con los mismos ids '
                                         'esperados; los archivos movidos permanecen en recycle/',
 'runtime.adapt.planning.task_abandoned': 'revisa la tarea abandonada antes de completarla',
 'runtime.adapt.planning.task_run_unrecorded': 'la tarea {task_id} ejecuta el módulo de prueba {module}, y Kaizen no '
                                               'tiene ninguna ejecución suya desde que se creó la tarea; ejecute '
                                               '{command_verify_test_run} sobre {module} y luego complete la tarea',
 'runtime.adapt.planning.task_lint_unrecorded': 'la tarea {task_id} analiza {target}, y Kaizen no tiene ningún '
                                                'análisis limpio suyo tal como está desde que se creó la tarea '
                                                '({found}); ejecute {command_verify_audit_lint} sobre {target}, '
                                                'corrija cada hallazgo y luego complete la tarea',
 'runtime.adapt.planning.task_action_unmet': 'la tarea {task_id} declara {action} sobre {target}; se encontró '
                                             '{found}; realiza la acción o revisa la tarea con '
                                             '{command_scope_task_revise} --id {task_id} --entrada_json <carpeta del '
                                             'plan>/TASK_REVISION_<yyyyMMddHHmmss>.json',
 'runtime.adapt.planning.task_completed': 'una tarea completada solo cambia de estado mediante una revisión',
 'runtime.adapt.planning.task_parent_abandoned': 'revisa el plan abandonado al que pertenecen las tareas antes de '
                                                 'modificarlas',
'runtime.adapt.records.blocker_cursor': 'usa el next_cursor exacto que devolvió esta acción de listado',
 'runtime.adapt.records.blocker_id': 'indica {flag_id}',
'runtime.adapt.area.source_route': '; consulta los registros de origen con `{route}`',
 'runtime.adapt.area.unavailable': 'esta área está en desarrollo; no se atienden invocaciones hasta que la '
                                   'función esté diseñada',
 'runtime.adapt.blocker.id_required': 'proporciona {flag_id}',
 'runtime.adapt.task.plan_required': 'vuelve a enviar la solicitud con {flag_plan} <id del plan al que '
                                     'pertenece>'
}
