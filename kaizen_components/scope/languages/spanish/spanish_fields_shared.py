# kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"messages"}
"""Spanish catalogue text for scope: fields_shared."""

from __future__ import annotations

PACK: dict[str, str] = {'field.design_spec_path': 'ruta_de_especificación_de_diseño',
 'field.expected_record_revision_id': 'id_de_revisión_del_registro_esperada',
 'field.expected_record_revision_id.help': 'el id de la revisión actual del objetivo, programa, plan o registro de investigación al que se formula la pregunta, obtenido mediante el verbo `devolver` de esa área',
 'field.plan.title': 'nombre del plan en una línea',
 'field.plan.summary': 'lo que logra el plan',
 'field.plan.body': 'el texto del plan: hechos, tareas y criterios de finalización',
 'field.plan.plan_group_id': 'el grupo al que pertenece este plan. Un grupo contiene un programa, admitido cuando se crea el segundo registro de plan o investigación del grupo; los registros del grupo son sus miembros',
 'field.record.executor': 'propietario|modelo|cualquiera; sin asignar si se omite',
 'field.plan.tasks': 'las tareas del plan, que se ejecutan en el orden de la lista, leídas de TASKLIST.json junto a PLAN_INITIALIZE.json al crearse, o de un archivo TASKLIST_REVISION_<yyyyMMddHHmmss>.json en una revisión, donde una entrada que nombra un id de tarea existente revisa esa tarea; al menos una tarea, cada una un objeto con título, resumen, acción, destino, cuerpo opcional y ruta_destino para un move',
 'field.plan.work_path': 'la carpeta de trabajo del plan como work/<folder name>, aceptada una sola vez desde un archivo PLAN_BIND_<yyyyMMddHHmmss>.json situado directamente en cualquier carpeta de trabajo, mientras el plan no tiene ninguna',
 'field.research.title': 'nombre de la investigación en una línea',
 'field.research.summary': 'lo que establece la investigación',
 'field.research.body': 'el texto de investigación: la parte de la especificación que define, sus preguntas, fuentes e incorporación, y los cambios de pruebas o ensayos que incluye',
 'field.research.plan_group_id': 'el grupo al que pertenece este registro de investigación. Un grupo contiene un programa, admitido cuando se crea el segundo registro de plan o investigación del grupo; los registros del grupo son sus miembros',
 'field.research.tasks': 'las tareas del registro, que se ejecutan en el orden de la lista, leídas de TASKLIST.json junto a PLAN_INITIALIZE.json al crearse, o de un archivo TASKLIST_REVISION_<yyyyMMddHHmmss>.json en una revisión, donde una entrada que nombra un id de tarea existente revisa esa tarea; al menos una tarea, cada una un objeto con título, resumen, acción, destino, cuerpo opcional y ruta_destino para un move',
 'field.research.work_path': 'la carpeta de trabajo del registro como work/<folder name>, aceptada una sola vez desde un archivo PLAN_BIND_<yyyyMMddHHmmss>.json situado directamente en cualquier carpeta de trabajo, mientras el registro no tiene ninguna',
 'field.program.title': 'nombre del programa en una línea',
 'field.program.summary': 'lo que logra el programa',
 'field.program.body': 'el texto del programa',
 'field.program.members': (
    'los registros que ejecuta el programa, como un arreglo ordenado de objetos con id_del_plan y id_de_revisión_del_plan, una revisión exacta de un plan o registro de investigación del grupo del programa; al revisar, se utiliza el manifiesto actual si se omite. El execution_order de cada miembro es su posición en la lista, asignada en cada escritura y rechazada como entrada; un plan o '
    'registro de investigación creado en el grupo se incorpora como último miembro y `alcance programa reordenar` los mueve'
 ),
 'field.goal.title': 'nombre del objetivo en una línea',
 'field.goal.summary': 'lo que logra el objetivo',
 'field.goal.goal_text': 'la declaración de intención',
 'field.goal.scope_text': 'lo que abarca y excluye el objetivo',
 'field.goal.assumptions': 'los supuestos en los que se basa el objetivo',
 'field.goal.acceptance_criteria': 'los criterios verificables que completan el objetivo',
 'field.goal.work_ids': 'los ids de los planes, programas y registros de investigación que componen el trabajo del objetivo, como un arreglo; todos deben existir. Al revisar, se utiliza la lista actual si se omite',
 'field.design_spec_path.help': 'ruta a un manifiesto de especificación; la omisión hereda el vínculo de la revisión y null lo elimina',
 'field.answer_optional.expected_record_revision_id': 'comprobación opcional contra la revisión del registro principal que leyó; si se omite, se vincula su revisión actual',
 'field.answer_optional.expected_content_hash': 'comprobación opcional contra el hash de contenido de la pregunta que leyó; si se omite, se vincula su contenido actual',
 'field.answer_required.answer': 'texto de respuesta no vacío; el único campo obligatorio del contenido',
 'field.answer_optional.answered_by': 'propietario, modelo o conjunto; queda sin registrar si se omite',
 'field.answer_optional.decision': 'aprobado o rechazado, cuando la respuesta contiene la decisión del propietario',
 'field.answer_optional.evidence_ref': 'cita de fuente opcional: path[:line[-line]] [@edition] [#pincite], por ejemplo work/decision.txt:12; edition es un commit o una marca de tiempo ISO y pincite es un hash hexadecimal; omítala cuando no haya una cita de fuente disponible',
 'field.answer_optional.turn_id': 'el turno de sesión en el que se dio la respuesta, cuando se conoce',
 'field.acceptance_criteria': 'criterios_de_aceptación',
 'field.answer': 'respuesta',
 'field.answered_by': 'respondido_por',
 'field.assumptions': 'supuestos',
 'field.authority_tier': 'nivel_de_autoridad',
 'field.decision': 'decisión',
 'field.executor': 'ejecutor',
 'field.expected_content_hash': 'hash_del_contenido_esperado',
 'field.goal_text': 'texto_del_objetivo',
 'field.license': 'licencia',
 'field.plan_id': 'id_del_plan',
 'field.plan_ids': 'ids_de_planes',
 'field.record_id': 'id_del_registro',
 'field.retrieved_at': 'recuperado_en',
 'field.scope_text': 'texto_del_alcance',
 'field.supersede_reason': 'motivo_de_sustitución',
 'field.supersedes': 'sustituye_a',
 'field.tasks': 'tareas',
 'field.turn_id': 'id_del_turno',
 'field.url_or_repository': 'url_o_repositorio',
 'field.version_or_commit': 'versión_o_commit',
 'field.work_ids': 'ids_de_trabajos',
 'field.doctrine_ids': (
    'ids_doctrinales'),
 'field.record.doctrine_ids': (
    'las reglas y definiciones publicadas que sigue el trabajo del registro, como una matriz de '
    'identificadores visibles, por ejemplo KAI-001, o permanentes con --ids_permanentes. Cada elemento debe '
    'estar publicado. Para crear el registro se requiere al menos uno. Al revisar se conserva la lista si se '
    'omite el campo y se rechaza una lista vacía')}
