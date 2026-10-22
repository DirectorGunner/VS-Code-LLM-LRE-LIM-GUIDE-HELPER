# kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"messages"}
"""Propósitos en español de los verbos de kaizen_components/verify: qué hace cada verbo y cuándo usarlo."""

PACK: dict[str, str] = {
    'help.leaf.verify.annotation.add.purpose': (
        'Registra una anotación: una observación, hecha durante la verificación, sobre un registro como un objetivo, plan, tarea o impedimento, o sobre un archivo de código o un intervalo de líneas, que queda '
        'fuera de la afirmación que se comprueba y se conserva para una revisión posterior. Úselo cuando una comprobación revele algo digno de recordar que la verificación en curso no cubre.'
    ),
    'help.leaf.verify.annotation.return.purpose': (
        'Devuelve una anotación por id con su destino, su nota, su capa propietaria y sus líneas de código. Úselo cuando una fila de búsqueda, un informe u otro registro mencione una anotación y se necesite '
        'su nota completa.'
    ),
    'help.leaf.verify.annotation.revise.purpose': (
        'Registra una nota corregida que reemplaza una anotación anterior sobre el mismo registro o archivo, que queda archivada. Úselo cuando una observación de verificación registrada resulte errónea o '
        'incompleta; una observación sobre otro registro u otro archivo es una anotación nueva.'
    ),
    'help.leaf.verify.annotation.search.purpose': 'Busca anotaciones por texto o enumera todas en orden. Úselo antes de verificar trabajo sobre un registro o un archivo, para ver qué se observó allí antes.',
    'help.leaf.verify.audit.contract_lint.purpose': (
        'Comprueba prosa, dada como texto o como archivo, en busca de relleno, expresiones evasivas y oraciones repetidas, y responde con los hallazgos y sus cantidades, o los escribe en un informe bajo work/ '
        'cuando son muchos o lo pide --informe. Úselo antes de registrar prosa de reglas, contratos o diseño, para quitar la redacción que no aporta nada.'
    ),
    'help.leaf.verify.audit.lint.purpose': (
        'Comprueba archivos de código contra los límites declarados de longitud de archivo, longitud de línea, comentarios, nombres y rutas, con --tokens el límite de tokens del archivo completo, y '
        'comprueba los tipos de los archivos Python con Pyrefly. Dada una '
        'ruta, o rutas para varias en una sola llamada, responde sus hallazgos y registra el registro de análisis de cada archivo comprobado, su hash, su hora y su número de hallazgos, con el que se completa '
        'una tarea de ejecución que nombra ese archivo; sin ninguna, comprueba todo el código y registra la ejecución y cada hallazgo. Úselo después de escribir o refactorizar código, y antes de completar '
        'una tarea que cambió archivos de código.'
    ),
    'help.leaf.verify.audit.pii_scan.purpose': (
        'Examina texto, dado en línea o como archivo, en busca de secretos y datos personales, registra el análisis y responde con sus hallazgos. Úselo antes de guardar en un registro, un informe o un paquete '
        'de delegación un texto que pueda contener credenciales, claves o datos personales.'
    ),
    'help.leaf.verify.audit.return.purpose': (
        'Devuelve los hallazgos de una ejecución de análisis registrada por su id de ejecución. Úselo cuando `verificar auditoría buscar` o un informe mencione una ejecución de análisis y se necesiten sus '
        'hallazgos.'
    ),
    'help.leaf.verify.audit.search.purpose': (
        'Enumera las comprobaciones de auditoría e identifica la ejecución de análisis registrada activa y la última completada, cuyos ids lee `verificar auditoría devolver`. Úselo al buscar la ejecución de '
        'análisis más reciente de todo el código para leer sus hallazgos.'
    ),
    'help.leaf.verify.configuration.check.purpose': (
        'Informa si la generación de configuración registrada más reciente aún coincide con los bytes de configuration.toml, y qué claves se agregaron o quitaron desde que se registró; no escribe nada. Úselo '
        'después de editar configuration.toml, o cuando un ajuste parezca no surtir efecto, para saber si debe ejecutarse `gestionar configuración sincronizar`.'
    ),
    'help.leaf.verify.database.check.purpose': (
        'Informa el estado del esquema de la base de datos de control y su diferencia con el esquema declarado, y con integridad true agrega un análisis de integridad. Úselo cuando un comando se rechace por '
        'el estado o las desviaciones del esquema, después de una conciliación o cuando la base de datos pueda estar dañada.'
    ),
    'help.leaf.verify.delegation.check.purpose': (
        'Comprueba un paquete de resultado de delegación: si sus fuentes están íntegras, si sus hashes de evidencia coinciden, si sus comprobaciones requeridas pasaron y si hay una revisión registrada del '
        'agente principal, y responde passed, failed o needs_review. El dictamen es orientativo y la comprobación no ejecuta pruebas. Úselo después de aceptar y revisar el resultado de un agente trabajador, '
        'antes de completar las tareas delegadas.'
    ),
    'help.leaf.verify.delegation.record.purpose': (
        'Registra la revisión del agente principal sobre un resultado delegado, vinculada a la solicitud, el resultado y los archivos comprobados exactos, con su conclusión, sus hallazgos y sus soluciones; '
        'el comando no ejecuta las comprobaciones indicadas. Úselo después de ejecutar las comprobaciones requeridas de una delegación y guardar sus archivos de evidencia, para que `verificar delegación comprobar` pueda '
        'aprobar el resultado.'
    ),
    'help.leaf.verify.learned.create.purpose': (
        'Promueve un APRENDIZAJE a una LECCIÓN cuando la investigación ha establecido su causa raíz, y registra esa causa, la explicación que la evidencia descarta y los archivos que distinguen '
        'ambas, cada uno leído y con su hash calculado al promoverlo. Úselo cuando se demuestre la causa de un problema de desempeño del modelo; la lección espera entonces al propietario y se convierte en '
        'PRECAUCIÓN solo por decisión suya.'
    ),
    'help.leaf.verify.learned.return.purpose': (
        'Devuelve una LECCIÓN por id con su causa raíz, la alternativa descartada, su evidencia y su estatus. Úselo cuando una fila de búsqueda, una traza o un informe mencione una lección y se necesite su '
        'detalle.'
    ),
    'help.leaf.verify.learned.search.purpose': (
        'Busca LECCIONES por texto o estado exacto, o enumera todas en orden. Úselo antes de promover un APRENDIZAJE, para encontrar una lección que repita, o al revisar las lecciones que esperan al '
        'propietario.'
    ),
    'help.leaf.verify.learned.trace.purpose': (
        'Devuelve en una sola lectura una LECCIÓN con el APRENDIZAJE del que se promovió y la PRECAUCIÓN promovida a partir de ella cuando existe. Úselo al comprobar de dónde proviene una lección o si el '
        'propietario la promovió.'
    ),
    'help.leaf.verify.research.record.purpose': (
        'Registra evidencia perteneciente a una revisión exacta de un plan de investigación: referencias de fuentes o archivos de evidencia, con un resumen, una conclusión, hallazgos y soluciones; se rechaza '
        'la revisión de cualquier otro plan. Úselo cuando la investigación establezca un hallazgo que deba quedar unido a la revisión de investigación a la que responde.'
    ),
    'help.leaf.verify.skill.check.purpose': (
        'Compara la instantánea de habilidades aplicada con una lectura nueva del almacén de habilidades e informa si está vigente y cada habilidad como fresh, stale, missing o invalid. Úselo después de '
        'agregar o cambiar una habilidad, o cuando una habilidad no se ofrezca como se espera.'
    ),
    'help.leaf.verify.source.check.purpose': (
        'Comprueba los hashes del paquete de un candidato de origen preparado y los bytes actuales de sus recursos, y devuelve hallazgos de fidelidad; la fidelidad de la fuente no decide si el material '
        'respalda un enunciado de investigación. En desarrollo: cada invocación responde DENIED_UNDER_DEVELOPMENT.'
    ),
    'help.leaf.verify.source.record.purpose': (
        'Registra una decisión de conformidad de fuente para un hash de candidato y un destino exactos, que la incorporación comprueba antes de la admisión. En desarrollo: cada invocación responde '
        'DENIED_UNDER_DEVELOPMENT.'
    ),
    'help.leaf.verify.test.return.purpose': (
        'Devuelve un módulo de pruebas registrado, identificado por identidad del registro, selector o elemento declarado, con su carril, su efecto, sus sujetos, los segundos de su última ejecución registrada como last_seconds y la clase de duración, fast o verbose, derivada de ellos. Úselo al elegir un '
        'destino de pruebas para un cambio o al comprobar cómo está declarado un módulo de pruebas.'
    ),
    'help.leaf.verify.test.run.purpose': (
        'Ejecuta un destino de pruebas, un carril, que ejecuta los módulos fast del carril, el destino verbose, que ejecuta cada módulo verbose de ambos carriles, una identidad del registro, un elemento declarado o tests.<module>, registra los segundos de cada módulo y responde OK o FAILED con el código de salida y el final de la salida del ejecutor. '
        'Con destinos resuelve varios destinos antes de ejecutar ninguno, ejecuta cada uno como se ejecuta un destino y responde el resultado de cada uno, OK solo cuando todos pasaron. '
        'Úselo después de cambiar código, para ejecutar las pruebas que lo cubren.'
    ),
    'help.leaf.verify.test.search.purpose': (
        'Enumera los carriles de pruebas y cada módulo de pruebas registrado con su selector, su carril y sus sujetos, o los que coinciden con un texto, junto con los hallazgos del registro, como un miembro '
        'de carril sin declaraciones. Úselo al elegir qué destino de pruebas cubre un cambio o al comprobar que cada miembro de carril está registrado.'
    ),
}
