# kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"messages"}
"""Propósitos en español de los verbos de kaizen_components/adapt: qué hace cada verbo y cuándo usarlo."""

PACK: dict[str, str] = {
    'help.leaf.adapt.annotation.add.purpose': (
        'Registra una anotación: una observación, hecha durante la ejecución, sobre un registro como un objetivo, plan, tarea o impedimento, o sobre un archivo de código o un intervalo de líneas, que queda '
        'fuera del trabajo en curso y se conserva para una revisión posterior. Úselo cuando algo digno de recordar surja de paso y actuar ahora lo sacaría del alcance de la tarea actual.'
    ),
    'help.leaf.adapt.annotation.return.purpose': (
        'Devuelve una anotación por id con su destino, su nota, su capa propietaria y sus líneas de código. Úselo cuando una fila de búsqueda, un informe u otro registro mencione una anotación y se necesite '
        'su nota completa.'
    ),
    'help.leaf.adapt.annotation.revise.purpose': (
        'Registra una nota corregida que reemplaza una anotación anterior sobre el mismo registro o archivo, que queda archivada. Úselo cuando una observación registrada resulte errónea o incompleta; una '
        'observación sobre otro registro u otro archivo es una anotación nueva.'
    ),
    'help.leaf.adapt.annotation.search.purpose': (
        'Busca anotaciones por texto, o devuelve las notas más cercanas a un id de objetivo, plan o tarea subiendo por la jerarquía de trabajo, o a una posición de código dada como ruta o ruta:línea. Úselo '
        'antes de comenzar o reanudar el trabajo en un registro o un archivo, para ver qué se observó allí antes.'
    ),
    'help.leaf.adapt.blocker.create.purpose': (
        'Abre un impedimento sobre una revisión de tarea cuando algo en el código detiene la tarea. Úselo cuando el trabajo no pueda continuar por un defecto, una pieza faltante o una dependencia que falla en '
        'el código; un problema del desempeño propio de un modelo de IA es en cambio un APRENDIZAJE, y un impedimento se corrige en el código.'
    ),
    'help.leaf.adapt.blocker.reopen.purpose': (
        'Reabre un impedimento después de haberse resuelto o sustituido, con el motivo, protegido por el evento de impedimento más reciente visto. Úselo cuando el problema del código que registró vuelva o su '
        'corrección resulte incompleta.'
    ),
    'help.leaf.adapt.blocker.resolve.purpose': (
        'Resuelve la ocurrencia actual de un impedimento con el motivo; un impedimento de categoría falla_terminal además necesita el id_de_evaluación de la investigación y el evento más reciente visto, las '
        'demás categorías conservan su autoridad de resolución existente y los hallazgos por sí solos nunca lo resuelven. Úselo cuando el problema del código que detuvo una tarea se haya corregido y '
        'verificado.'
    ),
    'help.leaf.adapt.blocker.return.purpose': (
        'Devuelve un impedimento por id con su tarea, su categoría, su estado y sus eventos. Úselo cuando una fila de búsqueda, un informe de situación o una tarea mencione un impedimento y se necesite su '
        'detalle.'
    ),
    'help.leaf.adapt.blocker.search.purpose': 'Busca impedimentos por texto o enumera todos en orden. Úselo antes de abrir un impedimento, para comprobar si el problema del código ya está registrado, o al retomar trabajo bloqueado.',
    'help.leaf.adapt.blocker.supersede.purpose': (
        'Marca un impedimento como sustituido con el motivo, protegido por el evento de impedimento más reciente visto. Úselo cuando un impedimento más reciente o un trabajo modificado reemplace el problema '
        'que describía.'
    ),
    'help.leaf.adapt.delegation.accept.purpose': (
        'Registra la respuesta de un agente trabajador contra el paquete de solicitud original, lo que marca la solicitud como respondida. Úselo cuando un agente trabajador delegado devuelva su resultado; el '
        'agente principal aún revisa el alcance, los cambios y la evidencia, y los comprueba con `verificar delegación comprobar`, antes de completar cualquier tarea.'
    ),
    'help.leaf.adapt.delegation.prepare.purpose': (
        'Guarda un paquete de asignación para un programa, plan, registro de investigación, tarea o tareas elegidas, vinculado a la especificación de diseño acordada con el usuario y a sus revisiones de '
        'origen. Úselo al entregar trabajo acotado a un subagente u otro agente trabajador, una vez registradas las decisiones del usuario y vinculada la especificación al plan.'
    ),
    'help.leaf.adapt.delegation.return.purpose': (
        'Devuelve un paquete guardado de solicitud o de respuesta con su cuerpo, sus fuentes, sus datos de integridad y sus paquetes vinculados. Úselo al entregar una asignación a un agente trabajador o al '
        'revisar lo que respondió.'
    ),
    'help.leaf.adapt.delegation.search.purpose': 'Busca paquetes de delegación por destino exacto, por texto o por estado respondido o sin_responder. Úselo para seguir qué asignaciones aún esperan la respuesta de un agente trabajador.',
    'help.leaf.adapt.goal.abandon.purpose': 'Abandona solo un objetivo, con el motivo; nada bajo el objetivo se abandona con él. Úselo cuando el propietario descarte el objetivo o este ya no pueda cumplirse.',
    'help.leaf.adapt.goal.complete.purpose': (
        'Pasa un objetivo de implemented a completed, con la aprobación registrada del propietario cuando el interruptor del objetivo lo exige. Úselo cuando cada registro que enumera el objetivo esté '
        'terminado y se acepte su resultado.'
    ),
    'help.leaf.adapt.goal.implement.purpose': (
        'Registra que cada registro que enumera un objetivo está completado o abandonado, lo que pasa el objetivo a implemented. Úselo cuando haya terminado el último programa, plan o registro de '
        'investigación que enumera el objetivo.'
    ),
    'help.leaf.adapt.goal.return.purpose': (
        'Devuelve un objetivo por id con su estado, sus registros enumerados y su id de revisión actual. Úselo cuando se necesite el objetivo completo, o su id de revisión antes de implementarlo, completarlo '
        'o abandonarlo.'
    ),
    'help.leaf.adapt.goal.search.purpose': 'Busca objetivos por texto o enumera todos en orden. Úselo para localizar el objetivo al que pertenece un trabajo.',
    'help.leaf.adapt.gotcha.return.purpose': (
        'Devuelve una PRECAUCIÓN por id: una LECCIÓN que el usuario promovió y que puede orientar cambios del entorno y del código que atienden un problema verificado de ejecución del modelo. Úselo cuando una '
        'fila de búsqueda o un informe mencione una PRECAUCIÓN y se necesite su lección completa antes del trabajo que protege.'
    ),
    'help.leaf.adapt.gotcha.search.purpose': (
        'Busca lecciones de PRECAUCIÓN por texto o estado, donde se realiza el trabajo; toda escritura de PRECAUCIÓN es un verbo de `gestionar precaución`. Úselo antes de trabajar en un área donde pueda '
        'repetirse un problema conocido de ejecución del modelo, para leer las lecciones que se aplican.'
    ),
    'help.leaf.adapt.learning.create.purpose': (
        'Registra un APRENDIZAJE: un problema observado del desempeño de un modelo de IA con su evidencia de escritura única, como el comando que lo reveló, el código de salida, un extracto del error y los '
        'pasos para reproducirlo. Úselo cuando un modelo, incluido el que trabaja, haya cometido un error que valga la pena prevenir; un problema del código es en cambio un impedimento.'
    ),
    'help.leaf.adapt.learning.return.purpose': 'Devuelve un APRENDIZAJE por id con su evidencia, su categoría, su prioridad y su estatus. Úselo cuando una fila de búsqueda o un informe mencione un APRENDIZAJE y se necesite su detalle.',
    'help.leaf.adapt.learning.revise.purpose': (
        'Cambia el texto, la categoría, la prioridad o el estatus de un APRENDIZAJE mientras su evidencia permanece tal como se registró. Úselo cuando la descripción de un problema observado del modelo '
        'necesite corrección o cambie su clasificación.'
    ),
    'help.leaf.adapt.learning.search.purpose': 'Busca registros de APRENDIZAJE por texto o estatus. Úselo antes de registrar un problema de desempeño del modelo, para encontrar un registro existente que repita, o al revisar las lecciones abiertas.',
    'help.leaf.adapt.plan.abandon.purpose': (
        'Abandona un plan y todas sus tareas ready con un solo motivo. Una revisión posterior del plan lo devuelve a progressing o a ready y devuelve las tareas que abandonó su abandono; las tareas '
        'abandonadas por separado conservan su estado. Úselo cuando el propietario descarte el plan o su trabajo ya no pueda avanzar.'
    ),
    'help.leaf.adapt.plan.complete.purpose': (
        'Pasa un plan de implemented a completed, con la aprobación registrada del propietario cuando el interruptor del plan lo exige. Úselo cuando cada tarea esté completada o abandonada y se acepte el '
        'resultado del plan.'
    ),
    'help.leaf.adapt.plan.resume.purpose': 'Lee el trabajo actual de un plan: su estado y sus siguientes tareas ready. Úselo al comenzar o retomar la ejecución de un plan, para saber qué hacer a continuación.',
    'help.leaf.adapt.plan.return.purpose': (
        'Devuelve un plan por id con su estado, su id de revisión actual, sus tareas y sus ids de doctrina, mostrados como ids visibles o, con --ids_permanentes, como ids permanentes. Úselo cuando se necesite '
        'el plan completo, o su id de revisión antes de completar una tarea o revisar el plan.'
    ),
    'help.leaf.adapt.plan.search.purpose': 'Busca planes por texto o enumera todos en orden. Úselo para localizar el plan al que pertenece un trabajo.',
    'help.leaf.adapt.program.abandon.purpose': (
        'Abandona un programa, todos los miembros ready o progressing y las tareas ready de cada uno de ellos en una sola transacción y con un solo motivo. Una revisión posterior del programa lo devuelve a '
        'progressing o a ready y devuelve lo que abandonó su abandono. Úselo cuando el propietario descarte el programa o este ya no pueda avanzar.'
    ),
    'help.leaf.adapt.program.checkpoint.purpose': (
        'Registra la nota de reanudación de un programa, lo que una sesión que regresa necesita saber primero, de 8192 bytes UTF-8 como máximo, protegida por el último punto de control visto. Úselo en un '
        'punto de parada de un programa, antes de que una sesión termine o se compacte, para que la siguiente sesión reanude correctamente.'
    ),
    'help.leaf.adapt.program.complete.purpose': (
        'Pasa un programa de implemented a completed, con la aprobación registrada del propietario cuando el interruptor del programa lo exige. Úselo cuando cada miembro esté terminado y se acepte el '
        'resultado del programa.'
    ),
    'help.leaf.adapt.program.discover.purpose': (
        'Enumera los registros de plan e investigación de un grupo de planes y el programa que los contiene. Úselo cuando se conozca el id de un grupo de planes y se necesiten su programa o sus registros '
        'hermanos.'
    ),
    'help.leaf.adapt.program.resume.purpose': (
        'Deduce el siguiente miembro ready de un programa y la siguiente tarea ready de ese miembro a partir de los estados de los registros, y devuelve la nota del punto de control más reciente. Úselo al '
        'comenzar o retomar la ejecución de un programa.'
    ),
    'help.leaf.adapt.program.return.purpose': 'Devuelve un programa por id con su estado, sus miembros y su id de revisión actual. Úselo cuando se necesite el registro completo del programa o su id de revisión.',
    'help.leaf.adapt.program.search.purpose': 'Busca programas por texto o enumera todos en orden. Úselo para localizar el programa al que pertenece un trabajo.',
    'help.leaf.adapt.research.abandon.purpose': (
        'Abandona un registro de investigación y todas sus tareas ready con un solo motivo. Una revisión posterior del registro lo devuelve a progressing o a ready y devuelve las tareas que abandonó su '
        'abandono. Úselo cuando se descarte la investigación o esta ya no pueda avanzar.'
    ),
    'help.leaf.adapt.research.complete.purpose': (
        'Pasa un registro de investigación de implemented a completed, con la aprobación registrada del propietario cuando su interruptor lo exige. Úselo cuando cada tarea de investigación esté terminada y se '
        'acepten sus hallazgos.'
    ),
    'help.leaf.adapt.research.resume.purpose': (
        'Lee el trabajo actual de un registro de investigación: su estado y sus siguientes tareas ready, como preguntas por responder, fuentes por obtener y evaluar, e incorporación. Úselo al comenzar o '
        'retomar la ejecución de una investigación.'
    ),
    'help.leaf.adapt.research.return.purpose': (
        'Devuelve un registro de investigación por id con su estado, su id de revisión actual, sus tareas y sus ids de doctrina, mostrados como ids visibles o, con --ids_permanentes, como ids permanentes. '
        'Úselo cuando se necesite el registro de investigación completo o su id de revisión.'
    ),
    'help.leaf.adapt.research.search.purpose': 'Busca registros de investigación por texto o enumera todos en orden. Úselo para buscar investigación sobre un tema o el registro al que pertenece una tarea de investigación.',
    'help.leaf.adapt.situation.report.purpose': (
        'Informa el estado actual del ciclo ADAPTAR alrededor de un objetivo, programa, plan o registro de investigación, calculado en una sola lectura y sin almacenarse en ningún lugar: su estado, sus '
        'elementos por estado, el último elemento completado y el siguiente abierto, la transición de estado que puede tomar, la ruta de registros que lo contienen, y los impedimentos abiertos y las lecciones '
        'activas de las tareas que tiene debajo. Úselo al reanudar el trabajo o al comprobar el avance de un registro.'
    ),
    'help.leaf.adapt.situation.search.purpose': 'Enumera los registros que acepta el informe de situación, primero los modificados más recientemente. Úselo cuando ya no se conozca el id del registro sobre el que informar.',
    'help.leaf.adapt.source.conform.purpose': (
        'Recupera una selección acotada de unidades de subtítulos o fotogramas de una generación exacta de un paquete de origen, con sus identidades exactas, su texto de origen y sus tiempos declarados; una '
        'coincidencia temporal no establece respaldo semántico. En desarrollo: cada invocación responde DENIED_UNDER_DEVELOPMENT, así que entretanto lea los registros de fuentes con `alcance fuente buscar` y '
        '`alcance fuente devolver`.'
    ),
    'help.leaf.adapt.source.return.purpose': (
        'Devuelve una unidad de origen de un paquete de origen exacto. En desarrollo: cada invocación responde DENIED_UNDER_DEVELOPMENT, así que entretanto lea los registros de fuentes con `alcance fuente '
        'devolver`.'
    ),
    'help.leaf.adapt.source.search.purpose': (
        'Busca unidades de origen en un paquete de origen exacto. En desarrollo: cada invocación responde DENIED_UNDER_DEVELOPMENT, así que entretanto busque los registros de fuentes con `alcance fuente '
        'buscar`.'
    ),
    'help.leaf.adapt.source.submit.purpose': (
        'Registra un enunciado redactado con su evidencia de respaldo, contradicción o contexto procedente de unidades de origen exactas, vinculado a una revisión de investigación y, opcionalmente, a una '
        'tarea o pregunta; el registro no agrega un dictamen semántico. En desarrollo: cada invocación responde DENIED_UNDER_DEVELOPMENT.'
    ),
    'help.leaf.adapt.task.abandon.purpose': 'Abandona una tarea con el motivo, dados su id de revisión y el id de revisión de su plan. Úselo cuando el trabajo de una tarea ya no sea necesario u otras tareas la reemplacen.',
    'help.leaf.adapt.task.complete.purpose': (
        'Completa una tarea después de comprobar su acción declarada contra el sistema de archivos: un destino creado existe, el hash de un destino editado cambió, un destino movido está en su ruta de destino '
        'y un destino eliminado pasa primero a recycle/ de la carpeta del plan. Úselo justo después de hacer el trabajo de una tarea, con su id de revisión y el id de revisión de su plan.'
    ),
    'help.leaf.adapt.task.return.purpose': 'Devuelve una tarea por id con su acción, su destino, su cuerpo, su estado y su id de revisión actual. Úselo antes de hacer o completar una tarea, para leer exactamente lo que requiere.',
    'help.leaf.adapt.task.search.purpose': (
        'Busca tareas por texto o enumera las tareas de un plan o registro de investigación con --plan, en su orden; --estatus conserva las tareas de un estado, como las siguientes listas, '
        'filtradas antes de que --límite las cuente. Úselo para localizar una tarea, encontrar las siguientes tareas listas o revisar la lista de tareas de un plan.'
    ),
}
