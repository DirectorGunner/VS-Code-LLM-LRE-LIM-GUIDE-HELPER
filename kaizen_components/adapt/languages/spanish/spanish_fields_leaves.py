# kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"messages"}
"""Spanish catalogue text for adapt: fields_leaves."""

from __future__ import annotations

PACK: dict[str, str] = {'input.adapt.blocker.create.task_revision_id': 'la revisión de tarea sobre la que se establece el impedimento',
 'input.adapt.blocker.create.category': 'decisión|aprobación|orientación|dependencia|falla_terminal',
 'input.adapt.blocker.create.title': 'nombre del impedimento en una línea',
 'input.adapt.blocker.create.summary': 'lo que impide avanzar con el trabajo',
 'input.adapt.blocker.create.body': 'detalle adicional al resumen',
 'input.adapt.learning.create.title': 'nombre del APRENDIZAJE en una línea',
 'input.adapt.learning.create.summary': 'el problema observado de desempeño del modelo de IA en un párrafo',
 'input.adapt.learning.create.body': 'detalle adicional al resumen',
 'input.adapt.learning.create.surfaced_by_command': 'el comando cuya ejecución reveló el problema; evidencia que se escribe una sola vez',
 'input.adapt.learning.create.exit_code': 'el código de salida de ese comando, como entero; evidencia que se escribe una sola vez',
 'input.adapt.learning.create.error_excerpt': 'el texto del error, dentro del límite de caracteres configurado; evidencia que se escribe una sola vez',
 'input.adapt.learning.create.repro': 'los pasos que reproducen el problema; evidencia que se escribe una sola vez',
 'input.adapt.learning.create.evidence_paths': 'rutas del repositorio de archivos que contienen la evidencia, como un registro completo, como un arreglo; cada uno se lee, se calcula su hash y se registra; evidencia que se escribe una sola vez',
 'input.adapt.program.checkpoint.expected_checkpoint_id': 'el último punto de control observado por quien invoca el comando, o null explícito de JSON antes del primero',
 'input.adapt.program.checkpoint.resume_context': 'la nota de reanudación: lo primero que debe saber una sesión que retoma el trabajo, de hasta 8192 bytes UTF-8',
 'input.adapt.program.discover.plan_group_id': 'el grupo de planes cuyos registros de plan e investigación y programa se enumerarán'}
