# kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"messages"}
"""Propósitos en español de los verbos de kaizen_components/improve: qué hace cada verbo y cuándo usarlo."""

PACK: dict[str, str] = {
    'help.leaf.improve.annotation.add.purpose': (
        'Registra una anotación: una observación, hecha durante una revisión, sobre un registro como un objetivo, plan, tarea o retrospectiva, o sobre un archivo de código o un intervalo de líneas, que queda '
        'fuera de la retrospectiva en curso y se conserva para una revisión posterior. Úselo cuando una revisión revele algo digno de recordar que la retrospectiva en redacción no cubre.'
    ),
    'help.leaf.improve.annotation.return.purpose': (
        'Devuelve una anotación por id con su destino, su nota, su capa propietaria y sus líneas de código. Úselo cuando una fila de búsqueda, un informe u otro registro mencione una anotación y se necesite '
        'su nota completa.'
    ),
    'help.leaf.improve.annotation.revise.purpose': (
        'Registra una nota corregida que reemplaza una anotación anterior sobre el mismo registro o archivo, que queda archivada. Úselo cuando una observación de revisión registrada resulte errónea o '
        'incompleta; una observación sobre otro registro u otro archivo es una anotación nueva.'
    ),
    'help.leaf.improve.annotation.search.purpose': 'Busca anotaciones por texto o enumera todas en orden. Úselo antes de revisar un registro o un archivo, para ver qué se observó allí antes.',
    'help.leaf.improve.anti_pattern.create.purpose': 'Crea el registro de un patrón que perjudica la mantenibilidad. En desarrollo: cada invocación responde DENIED_UNDER_DEVELOPMENT.',
    'help.leaf.improve.anti_pattern.retire.purpose': 'Retira un antipatrón registrado que ya no se aplica. En desarrollo: cada invocación responde DENIED_UNDER_DEVELOPMENT.',
    'help.leaf.improve.anti_pattern.return.purpose': 'Devuelve un antipatrón registrado por id. En desarrollo: cada invocación responde DENIED_UNDER_DEVELOPMENT.',
    'help.leaf.improve.anti_pattern.revise.purpose': 'Revisa un antipatrón registrado. En desarrollo: cada invocación responde DENIED_UNDER_DEVELOPMENT.',
    'help.leaf.improve.anti_pattern.search.purpose': 'Busca antipatrones registrados. En desarrollo: cada invocación responde DENIED_UNDER_DEVELOPMENT.',
    'help.leaf.improve.blocker_eval.create.purpose': (
        'Registra una investigación de un impedimento del código, vinculada a su evento actual y a la revisión de su tarea: la pregunta, el método, las observaciones, los hallazgos y las limitaciones, con los '
        'archivos probados y la evidencia registrada, cada uno comprobado contra su sha256. No ejecuta comprobaciones y nunca resuelve el impedimento. Úselo después de reproducir o comprobar la condición de '
        'un impedimento y registrar la evidencia, antes de `adaptar impedimento resolver`, que necesita el id de la investigación.'
    ),
    'help.leaf.improve.blocker_eval.return.purpose': (
        'Devuelve una investigación de impedimento por id con su pregunta, su método, sus observaciones, sus hallazgos, sus limitaciones, sus sujetos y su evidencia. Úselo al resolver un impedimento o al '
        'revisar por qué se despejó.'
    ),
    'help.leaf.improve.blocker_eval.search.purpose': 'Enumera las investigaciones de un impedimento, dado su id, primero las más recientes. Úselo antes de investigar de nuevo un impedimento, para leer lo que encontraron las investigaciones anteriores.',
    'help.leaf.improve.irl.return.purpose': 'Devuelve un estudio del impacto en la vida real. En desarrollo: cada invocación responde DENIED_UNDER_DEVELOPMENT.',
    'help.leaf.improve.irl.search.purpose': 'Busca estudios del impacto en la vida real. En desarrollo: cada invocación responde DENIED_UNDER_DEVELOPMENT.',
    'help.leaf.improve.lab.propose.purpose': (
        'Registra una variante candidata de un contrato de tarea como propuesta de mejora, con estatus proposed y sin dictamen ni prioridad; no se aplica nada. Úselo cuando una idea para realizar mejor la '
        'tarea de un contrato deba evaluarse contra los casos del laboratorio.'
    ),
    'help.leaf.improve.lab.record.purpose': (
        'Establece juntos el dictamen del propietario, sí o no, y la prioridad de una propuesta del laboratorio, separados de la sugerencia del evaluador. Úselo cuando el propietario decida una propuesta '
        'después de leer el juicio orientativo del laboratorio.'
    ),
    'help.leaf.improve.lab.return.purpose': (
        'Devuelve una propuesta del laboratorio por id con el texto de su variante, el dictamen y la prioridad del propietario, y el par sugerido por el evaluador. Úselo al revisar una propuesta antes de '
        'registrar una decisión sobre ella.'
    ),
    'help.leaf.improve.lab.run.purpose': (
        'Pide al backend de texto configurado que evalúe las propuestas de un contrato contra sus casos del laboratorio, 50 como máximo o el límite indicado, opcionalmente de una sola categoría, y guarda un '
        'sí o no orientativo por propuesta con la prioridad más fuerte que sugirió algún caso. Nunca cambia el estatus de una propuesta ni el dictamen del propietario. Úselo después de proponer variantes para '
        'un contrato, para obtener la opinión del evaluador antes de que decida el propietario.'
    ),
    'help.leaf.improve.lab.search.purpose': (
        'Enumera las propuestas del laboratorio, primero las de mayor prioridad y luego las más antiguas, con los dictámenes del propietario y del evaluador, o las que coinciden con un texto o un estatus '
        'exacto. Úselo al elegir qué propuesta evaluar, decidir o promover.'
    ),
    'help.leaf.improve.lab_case.create.purpose': (
        'Registra un caso del laboratorio: un título y un resumen con una categoría, un alcance, un estatus, una ruta de datos de prueba y un comportamiento esperado en JSON opcionales, contra el que `mejorar '
        'laboratorio ejecutar` evalúa las propuestas. Úselo cuando un contrato de tarea necesite un caso concreto que sus variantes deban resolver.'
    ),
    'help.leaf.improve.lab_case.return.purpose': (
        'Devuelve un caso del laboratorio por id con su categoría, su alcance, su estatus, su ruta de datos de prueba y su comportamiento esperado. Úselo al leer lo que espera un caso antes de proponer o '
        'evaluar variantes.'
    ),
    'help.leaf.improve.lab_case.search.purpose': (
        'Busca casos del laboratorio por texto o estatus exacto, o enumera todos en orden. Úselo antes de crear un caso, para encontrar uno existente, o al elegir los casos que deben cumplir las variantes de '
        'un contrato.'
    ),
    'help.leaf.improve.retrospective.create.purpose': (
        'Abre una retrospectiva sobre el registro al que se refiere: notas sobre lo que se ha comprendido hasta ahora, con hipótesis sin verificar y cambios propuestos opcionales. Úselo al averiguar por qué '
        'ocurrió algo o cómo podría mejorar un proceso; un informe de lo realizado corresponde a `gestionar informe`.'
    ),
    'help.leaf.improve.retrospective.purge.purpose': (
        'Elimina las retrospectivas indicadas sin copia de seguridad; se rechaza una versión cuyo reemplazo no se indique también, de modo que una cadena se purga entera desde la versión indicada en adelante. '
        'Úselo solo cuando el propietario pida eliminar esas retrospectivas.'
    ),
    'help.leaf.improve.retrospective.return.purpose': 'Devuelve una retrospectiva por id con su anclaje, sus notas, sus hipótesis y sus cambios propuestos. Úselo al continuar o revisar una retrospectiva.',
    'help.leaf.improve.retrospective.revise.purpose': 'Agrega la versión siguiente de una retrospectiva con nuevas notas, hipótesis o cambios propuestos, dejando una sola versión vigente. Úselo cuando el razonamiento de una retrospectiva avance.',
    'help.leaf.improve.retrospective.search.purpose': 'Busca retrospectivas por texto o las enumera en orden. Úselo antes de abrir una retrospectiva sobre un registro, para continuar una existente en lugar de comenzar otra.',
}
