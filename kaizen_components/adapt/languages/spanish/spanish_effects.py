# kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"messages"}
"""Spanish catalogue text for adapt: effects."""

from __future__ import annotations

PACK: dict[str, str] = {'effect.plan.abandon': 'pasa el plan a abandoned con el motivo, abandona todas las tareas ready de su revisión actual y marca cada una con el id del plan; una revisión del plan las devuelve a ready',
 'effect.research.abandon': 'pasa el registro de investigación a abandoned con el motivo, abandona todas las tareas ready de su revisión actual y marca cada una con el id del registro; una revisión del registro las devuelve a ready',
 'effect.program.abandon': 'pasa el programa a abandoned con el motivo, abandona todos los miembros ready o progressing y las tareas ready de cada uno de ellos, y marca cada uno con el id del programa; una revisión del programa devuelve las tareas marcadas a ready y cada miembro marcado al estado que le dan sus tareas. Un miembro o una tarea abandonados previamente conservan su propio motivo'}
