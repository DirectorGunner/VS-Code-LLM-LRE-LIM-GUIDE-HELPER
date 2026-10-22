# kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"messages"}
"""Spanish catalogue text for scope: fields_leaves."""

from __future__ import annotations

PACK: dict[str, str] = {'input.scope.plan.task_reorder.task_ids': 'las tareas ready que se mueven, cada id una sola vez, en el orden en que se ejecutan entre sí; `alcance plan devolver` enumera las tareas del plan en su orden actual',
 'input.scope.plan.task_reorder.after_task_id': 'la tarea tras la que van las tareas movidas, una tarea del plan que no esté entre ids_de_tareas; déjalo fuera para moverlas al principio',
 'input.scope.program.create.plan_group_id': 'el grupo de planes cuyos registros de plan e investigación ordena este programa. Un grupo contiene un programa, que se admite automáticamente cuando se crea el segundo registro de plan o investigación del grupo',
 'input.scope.program.reorder.plan_ids': 'todos los ids de planes miembros del programa, cada uno una sola vez, en el orden de ejecución; cada uno conserva su revisión fijada y toma su posición en la lista como execution_order. `alcance programa devolver` los enumera en su orden actual',
 'input.scope.question.ask.record_id': 'el objetivo, programa, plan o registro de investigación al que se refiere esta pregunta',
 'input.scope.question.ask.question': 'el texto de la pregunta',
 'input.scope.question.revise.expected_content_hash': 'el hash actual del contenido de la pregunta',
 'input.scope.question.revise.question': 'el nuevo texto de la pregunta',
 'input.scope.question.revise.supersede_reason': 'por qué se sustituye la pregunta; mutuamente excluyente con pregunta',
 'input.scope.source.assess.source_id': 'el identificador propio de la fuente, estable entre evaluaciones',
 'input.scope.source.assess.authority_tier': 'el lugar de la fuente en el orden de precedencia de evidencia: una norma o especificación, documentación oficial, una implementación mantenida u orientación de diseño',
 'input.scope.source.assess.url_or_repository': 'dónde se encuentra la fuente',
 'input.scope.source.assess.summary': 'por qué la fuente tiene autoridad para el trabajo',
 'input.scope.source.assess.version_or_commit': 'la versión o el commit evaluados',
 'input.scope.source.assess.retrieved_at': 'cuándo se recuperó la fuente',
 'input.scope.source.assess.content_hash': 'sha256 de los bytes recuperados',
 'input.scope.source.assess.license': 'la licencia de la fuente',
 'input.scope.source.assess.supersedes': 'el id de fuente que sustituye esta evaluación',
 'input.scope.source.assess.body': 'notas de evaluación',
 'input.scope.task.create.plan_id': 'el plan al que pertenecerá la tarea'}
