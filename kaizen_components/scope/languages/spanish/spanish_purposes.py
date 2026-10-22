# kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"messages"}
"""Propósitos en español de los verbos de kaizen_components/scope: qué hace cada verbo y cuándo usarlo."""

PACK: dict[str, str] = {
    'help.leaf.scope.annotation.add.purpose': (
        'Registra una anotación: una observación, hecha durante la definición de alcance, sobre un registro como un objetivo, plan, tarea o pregunta, o sobre un archivo de código o un intervalo de líneas, que '
        'queda fuera del plan que se redacta y se conserva para una revisión posterior. Úselo cuando algo digno de recordar surja de paso y escribirlo en el plan actual ampliaría su alcance.'
    ),
    'help.leaf.scope.annotation.return.purpose': (
        'Devuelve una anotación por id con su destino, su nota, su capa propietaria y sus líneas de código. Úselo cuando una fila de búsqueda, un informe u otro registro mencione una anotación y se necesite '
        'su nota completa.'
    ),
    'help.leaf.scope.annotation.revise.purpose': (
        'Registra una nota corregida que reemplaza una anotación anterior sobre el mismo registro o archivo, que queda archivada. Úselo cuando una observación registrada durante la definición de alcance '
        'resulte errónea o incompleta; una observación sobre otro registro u otro archivo es una anotación nueva.'
    ),
    'help.leaf.scope.annotation.search.purpose': (
        'Busca anotaciones por texto, o devuelve las notas más cercanas a un id de objetivo, plan o tarea subiendo por la jerarquía de trabajo, o a una posición de código dada como ruta o ruta:línea. Úselo '
        'antes de definir el alcance del trabajo sobre un registro o un archivo, para ver qué se observó allí antes.'
    ),
    'help.leaf.scope.answer.create.purpose': (
        'Guarda la respuesta a una pregunta de alcance y fija la revisión actual del objetivo, programa, plan o registro de investigación al que se formuló, con atribución opcional a propietario, modelo o '
        'conjunto, el turno de sesión y una cita de evidencia. Úselo cuando el usuario o el modelo respondan una pregunta surgida durante la especificación.'
    ),
    'help.leaf.scope.answer.return.purpose': (
        'Devuelve una respuesta por el id de su pregunta con su texto, su atribución, la revisión fijada del registro y su evidencia. Úselo cuando deba leerse con exactitud una decisión registrada durante la '
        'especificación, por ejemplo antes de construir sobre ella.'
    ),
    'help.leaf.scope.answer.revise.purpose': (
        'Reemplaza la respuesta registrada a una pregunta de alcance, protegida opcionalmente por la revisión del registro y el hash del contenido de la pregunta leídos. Úselo cuando el usuario cambie una '
        'decisión o una respuesta se haya registrado mal.'
    ),
    'help.leaf.scope.answer.search.purpose': (
        'Enumera las preguntas respondidas de un objetivo, programa, plan o registro de investigación, o busca respuestas por texto. Úselo al revisar las decisiones ya registradas de un registro antes de '
        'definir el alcance de su trabajo o delegarlo.'
    ),
    'help.leaf.scope.answer.unanswered.purpose': (
        'Enumera cada pregunta abierta de todos los objetivos, programas, planes y registros de investigación, primero las formuladas más recientemente, una página a la vez en una terminal, o guarda la más '
        'reciente o la más antigua de ellas como un informe Markdown en generation/reports. Úselo al buscar decisiones aún pendientes antes de que el trabajo pueda continuar.'
    ),
    'help.leaf.scope.goal.create.purpose': (
        'Crea un objetivo: una declaración duradera de la intención del usuario, con alcance, supuestos y criterios de aceptación opcionales, que enumera los planes, programas y registros de investigación que '
        'componen su trabajo. Úselo cuando el usuario declare un resultado que abarque uno o más planes y deba sobrevivir a cualquier sesión.'
    ),
    'help.leaf.scope.goal.return.purpose': (
        'Devuelve un objetivo por id con su declaración, su alcance, sus supuestos, sus criterios de aceptación, el trabajo que enumera y su id de revisión actual. Úselo cuando se necesite la intención exacta '
        'del objetivo o su id de revisión.'
    ),
    'help.leaf.scope.goal.revise.purpose': (
        'Revisa el texto, el alcance, los supuestos, los criterios de aceptación o el trabajo enumerado de un objetivo, protegido por su id de revisión actual. Úselo cuando cambie la intención del usuario o '
        'nuevos planes, programas o registros de investigación se sumen al objetivo.'
    ),
    'help.leaf.scope.goal.search.purpose': 'Busca objetivos por texto o enumera todos en orden. Úselo para localizar un objetivo existente antes de crear uno o de vincularle trabajo.',
    'help.leaf.scope.plan.create.purpose': (
        'Crea un plan en dos llamadas: --inicializar asigna su carpeta de trabajo, y luego los archivos PLAN_INITIALIZE.json y TASKLIST.json escritos allí crean el plan con sus tareas ordenadas y las reglas y '
        'definiciones publicadas que sigue. Úselo cuando el trabajo acordado con el usuario esté listo para convertirse en una lista de tareas ejecutable.'
    ),
    'help.leaf.scope.plan.rehash.purpose': (
        'Vuelve a calcular los hashes de revisión almacenados de un plan a partir de su contenido almacenado, y los de cada programa que fija una revisión recalculada; las aprobaciones ancladas en un hash '
        'recalculado quedan obsoletas. Úselo cuando el content_hash_verified de un plan indique false aunque su contenido sea correcto.'
    ),
    'help.leaf.scope.plan.return.purpose': (
        'Devuelve un plan por id con su cuerpo, sus tareas en orden, su id de revisión actual y sus ids de doctrina, mostrados como ids visibles o, con --ids_permanentes, como ids permanentes. Úselo al leer '
        'la especificación de un plan o su id de revisión antes de revisar el plan o sus tareas.'
    ),
    'help.leaf.scope.plan.revise.purpose': (
        'Revisa un plan a partir de un archivo PLAN_REVISION, o su lista completa de tareas a partir de un archivo TASKLIST_REVISION, en su carpeta de trabajo, o reemplaza sus ids de doctrina con '
        '--ids_doctrinales. Úselo cuando deban cambiar el texto del plan, su grupo, sus vínculos, su especificación de diseño, las reglas que sigue o su lista de tareas.'
    ),
    'help.leaf.scope.plan.search.purpose': 'Busca planes por texto o enumera todos en orden. Úselo para localizar un plan existente antes de crear uno o de agregarle trabajo.',
    'help.leaf.scope.plan.task_reorder.purpose': (
        'Mueve tareas ready de un plan o registro de investigación tras una tarea nombrada o al principio, y cada tarea conserva su número. Úselo cuando las tareas deban ejecutarse en un orden distinto del de '
        'su creación.'
    ),
    'help.leaf.scope.program.create.purpose': (
        'Crea un programa: el manifiesto ordenado de ejecución de los registros de plan e investigación de un grupo de planes, cada uno fijado en una revisión exacta. Úselo cuando varios planes o registros de '
        'investigación deban ejecutarse en un orden establecido como un solo conjunto de trabajo.'
    ),
    'help.leaf.scope.program.rehash.purpose': (
        'Vuelve a calcular los hashes de revisión almacenados de un programa y los hashes del manifiesto de sus miembros a partir de su contenido almacenado; las aprobaciones ancladas en un hash recalculado '
        'quedan obsoletas. Úselo cuando el content_hash_verified de un programa indique false aunque su contenido sea correcto.'
    ),
    'help.leaf.scope.program.reorder.purpose': (
        'Establece un nuevo orden de ejecución para todos los miembros de un programa, dado cada id de plan miembro una vez, y cada miembro conserva su revisión fijada. Úselo cuando los planes del programa '
        'deban ejecutarse en un orden distinto.'
    ),
    'help.leaf.scope.program.return.purpose': (
        'Devuelve un programa por id con su texto, sus miembros en orden de ejecución con sus revisiones fijadas y su id de revisión actual. Úselo al leer el manifiesto del programa o su id de revisión antes '
        'de revisarlo.'
    ),
    'help.leaf.scope.program.revise.purpose': (
        'Revisa el texto de un programa o el manifiesto de sus miembros, protegido por su id de revisión actual. Úselo cuando cambie la descripción del programa o un miembro deba fijarse a una revisión más '
        'reciente de su plan.'
    ),
    'help.leaf.scope.program.search.purpose': 'Busca programas por texto o enumera todos en orden. Úselo para localizar un programa existente antes de crear uno.',
    'help.leaf.scope.question.ask.purpose': (
        'Registra una pregunta de alcance formulada a un objetivo, programa, plan o registro de investigación y fija la revisión actual de ese registro. Úselo cuando el trabajo de especificación necesite una '
        'decisión del usuario, para que la pregunta y luego su respuesta queden unidas al registro.'
    ),
    'help.leaf.scope.question.return.purpose': (
        'Devuelve una pregunta de alcance por id con su texto, su estado, su hash del contenido y la revisión del registro a la que está fijada. Úselo cuando responder, revisar o sustituir una pregunta '
        'requiera su forma actual exacta.'
    ),
    'help.leaf.scope.question.revise.purpose': (
        'Reformula una pregunta de alcance, o la sustituye con un motivo, protegida por la revisión del registro y el hash del contenido de la pregunta. Úselo cuando una pregunta se haya formulado mal o ya no '
        'se aplique.'
    ),
    'help.leaf.scope.question.search.purpose': (
        'Enumera las preguntas formuladas a un objetivo, programa, plan o registro de investigación, o busca preguntas por texto o estado. Úselo al revisar lo que sigue abierto en un registro antes de seguir '
        'definiendo el alcance.'
    ),
    'help.leaf.scope.research.create.purpose': (
        'Crea un registro de investigación en dos llamadas: --inicializar asigna su carpeta de trabajo, y luego los archivos PLAN_INITIALIZE.json y TASKLIST.json escritos allí lo crean con sus tareas '
        'ordenadas, como preguntas, obtención y evaluación de fuentes, e incorporación, y las reglas y definiciones publicadas que sigue. Úselo cuando parte de una especificación deba establecerse antes de '
        'planificar el trabajo.'
    ),
    'help.leaf.scope.research.rehash.purpose': (
        'Vuelve a calcular los hashes de revisión almacenados de un registro de investigación a partir de su contenido almacenado, y los de cada programa que fija una revisión recalculada; las aprobaciones '
        'ancladas en un hash recalculado quedan obsoletas. Úselo cuando su content_hash_verified indique false aunque su contenido sea correcto.'
    ),
    'help.leaf.scope.research.return.purpose': (
        'Devuelve un registro de investigación por id con su cuerpo, sus tareas en orden, su id de revisión actual y sus ids de doctrina, mostrados como ids visibles o, con --ids_permanentes, como ids '
        'permanentes. Úselo al leer lo que establece la investigación o su id de revisión antes de revisarla.'
    ),
    'help.leaf.scope.research.revise.purpose': (
        'Revisa un registro de investigación a partir de un archivo PLAN_REVISION, o su lista completa de tareas a partir de un archivo TASKLIST_REVISION, en su carpeta de trabajo, o reemplaza sus ids de '
        'doctrina con --ids_doctrinales. Úselo cuando deban cambiar el texto de la investigación, su grupo, sus vínculos, su especificación de diseño, las reglas que sigue o su lista de tareas.'
    ),
    'help.leaf.scope.research.search.purpose': 'Busca registros de investigación por texto o enumera todos en orden. Úselo para localizar investigación existente antes de crear más.',
    'help.leaf.scope.skill.return.purpose': 'Devuelve una selección de habilidades vinculada a la especificación de un plan. En desarrollo: cada invocación responde DENIED_UNDER_DEVELOPMENT.',
    'help.leaf.scope.skill.search.purpose': 'Busca selecciones de habilidades vinculadas a las especificaciones de los planes. En desarrollo: cada invocación responde DENIED_UNDER_DEVELOPMENT.',
    'help.leaf.scope.source.assess.purpose': (
        'Registra una evaluación de una fuente: dónde reside, la versión o el commit evaluado, su licencia, la hora de obtención y el hash del contenido, y por qué tiene autoridad para el trabajo, '
        'sustituyendo opcionalmente una evaluación anterior. Úselo cuando la investigación dependa de una fuente externa y deba registrarse su autoridad.'
    ),
    'help.leaf.scope.source.return.purpose': 'Devuelve una evaluación de fuente por id con su ubicación, su versión, su licencia, su hash y sus notas. Úselo cuando el trabajo cite una fuente y se necesite su evaluación registrada.',
    'help.leaf.scope.source.search.purpose': 'Busca evaluaciones de fuentes por texto o enumera todas en orden. Úselo antes de evaluar una fuente, para ver si ella o una versión anterior ya está registrada.',
    'help.leaf.scope.source.transcript.purpose': (
        'Descarga las pistas de subtítulos en inglés de un video de YouTube a generation/transcriptor/YT_transcripts/<channel>/<title>_<video-id>/; luego `gestionar incorporación preparar_entrega` conserva '
        'sus unidades. Úselo cuando la investigación necesite como fuente el contenido hablado de un video.'
    ),
    'help.leaf.scope.task.create.purpose': (
        'Agrega una tarea al final de un plan o registro de investigación a partir de un archivo TASK_CREATE en su carpeta de trabajo: título, resumen, acción, destino y, para un traslado, ruta de destino. '
        'Úselo cuando un plan necesite trabajo que aún no enumera, antes de realizar ese trabajo.'
    ),
    'help.leaf.scope.task.delete.purpose': (
        'Elimina de su plan una tarea que no está completada ni abandonada, protegido por el id de revisión actual del plan. Úselo cuando una tarea ready se haya creado por error; una tarea cuyo trabajo ya no '
        'se necesita se abandona en cambio con `adaptar tarea abandonar`.'
    ),
    'help.leaf.scope.task.rehash.purpose': (
        'Vuelve a calcular los hashes de revisión almacenados de una tarea a partir de su contenido almacenado; ningún plan ni programa cambia. Úselo cuando el content_hash_verified de una tarea indique false '
        'aunque su contenido sea correcto.'
    ),
    'help.leaf.scope.task.return.purpose': 'Devuelve una tarea por id con su acción, su destino, su cuerpo, su estado y su id de revisión actual. Úselo al revisar una tarea o comprobar lo que registra.',
    'help.leaf.scope.task.revise.purpose': (
        'Escribe la revisión siguiente de una tarea a partir de un archivo TASK_REVISION en la carpeta de trabajo de su plan y devuelve la tarea a ready, sea cual sea su estado; el plan sigue entonces a sus '
        'tareas. Úselo cuando deban cambiar el texto, la acción, el destino o la ruta de destino de una tarea, o deba rehacerse trabajo completado. '
        'Con --lote revisa muchas tareas a partir de un archivo TASK_REVISION_<yyyyMMddHHmmss>.jsonl situado directamente en la carpeta de trabajo del plan que contiene la tarea de cada '
        'línea, una solicitud por línea con su id_de_tarea, que se usa una sola vez como un archivo de solicitud individual.'
    ),
    'help.leaf.scope.task.search.purpose': 'Busca tareas por texto o enumera las tareas de un plan o registro de investigación con --plan. Úselo para localizar una tarea antes de revisarla, eliminarla o reordenarla.',
}
