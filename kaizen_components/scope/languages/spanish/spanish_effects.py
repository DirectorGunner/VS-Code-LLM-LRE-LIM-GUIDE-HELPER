# kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"messages"}
"""Spanish catalogue text for scope: effects."""

from __future__ import annotations

PACK: dict[str, str] = {
 'effect.answer.unanswered': 'lee preguntas abiertas y, opcionalmente, guarda el informe Markdown solicitado',
 'effect.source.transcript': 'obtiene las pistas de subtítulos en inglés del video bajo generation/transcriptor/YT_transcripts; no escribe ningún registro',
 'effect.plan.task_reorder': 'mueve las tareas ready nombradas como un solo bloque, en el orden indicado, tras la tarea nombrada o al principio; cada otra tarea conserva su orden, cada tarea conserva su número y su revisión de tarea, y no se escribe revisión del plan; un movimiento que no cambia ningún lugar no cambia nada',
 'effect.program.reorder': 'escribe una revisión del programa cuyos miembros se ejecutan en el orden indicado, conservando cada uno su revisión fijada de plan y tomando su posición en la lista como execution_order; un orden igual al actual no escribe una revisión',
 'effect.task.create': 'agrega la tarea después de la última tarea de su plan, sin revisión del plan',
 'effect.task.delete': 'elimina la tarea con sus revisiones y renumera las posteriores, conservando cada una su revisión de tarea, sin revisión del plan. Eliminar se aplica a una tarea que no está completada ni abandonada y que ningún bloqueo, evaluación de bloqueo ni adjunto de sesión nombra; `adaptar tarea abandonar` cierra una que tiene trabajo',
 'effect.program.rehash': 'actualiza los resúmenes criptográficos almacenados de las revisiones y los manifiestos de miembros del programa cuando difieren de su recálculo, y el resumen de su cabecera; no cambia revisiones, estados ni preguntas, y una pregunta anclada en un resumen actualizado se enumera como desactualizada',
 'effect.plan.rehash': 'actualiza los resúmenes criptográficos almacenados de las revisiones del plan cuando difieren de su recálculo, y el resumen de su cabecera; luego actualiza los de cada programa que fija una revisión actualizada; no cambia revisiones, estados ni preguntas, y una pregunta anclada en un resumen actualizado se enumera como desactualizada',
 'effect.research.rehash': 'actualiza los resúmenes criptográficos almacenados de las revisiones del registro de investigación cuando difieren de su recálculo, y el resumen de su cabecera; luego actualiza los de cada programa que fija una revisión actualizada; no cambia revisiones, estados ni preguntas, y una pregunta anclada en un resumen actualizado se enumera como desactualizada',
 'effect.task.rehash': 'actualiza los resúmenes criptográficos almacenados de las revisiones de la tarea cuando difieren de su recálculo, y el resumen de su cabecera; no cambia planes, programas, revisiones ni estados'}
