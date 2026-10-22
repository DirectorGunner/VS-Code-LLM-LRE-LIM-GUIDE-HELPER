# kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"messages"}
"""Spanish catalogue text for improve: selectors_areas."""

from __future__ import annotations

PACK: dict[str, str] = {'area.anti_pattern': 'antipatrón',
 'area.irl': 'irl',
 'area.lab': 'laboratorio',
 'area.retrospective': 'retrospectiva',
 'area.improve.annotation.short': 'registra una observación ajena al trabajo de revisión actual para revisarla posteriormente',
 'area.improve.anti_pattern.short': 'registra patrones que perjudican la mantenibilidad; en desarrollo',
 'area.improve.irl.short': 'estudia el impacto en la vida real; en desarrollo',
 'area.improve.lab.short': 'ejecuta experimentos del laboratorio de mejora',
 'area.improve.retrospective.short': 'redacta el registro especulativo del proceso',
 'area.improve.annotation.purpose': 'Una observación realizada durante una revisión que queda fuera del trabajo actual: se detecta de paso, no forma parte de la retrospectiva en curso y se registra para una revisión posterior.',
 'area.improve.irl.purpose': 'El estudio del impacto en la vida real está en desarrollo y algunos gobiernos lo exigen para trabajos de IA. Hasta que se diseñe la función, cada invocación responde DENIED_UNDER_DEVELOPMENT.',
 'area.improve.anti_pattern.purpose': 'Registros de un patrón que perjudica la mantenibilidad. Esta área está en desarrollo. Hasta que se diseñe la función, cada invocación responde DENIED_UNDER_DEVELOPMENT.',
 'area.improve.lab.purpose': 'Experimentos del laboratorio de mejora: proponer, ejecutar dentro de una superficie de escritura declarada y registrar.',
 'area.improve.retrospective.purpose': 'El registro especulativo del proceso: `crear` abre uno sobre el registro al que se refiere y `revisar` agrega la versión siguiente, dejando una fila vigente. Una retrospectiva se redacta para comprender algo en lugar de informar, y puede contener ninguna, una o varias hipótesis y cambios propuestos. Informar lo realizado y observado corresponde a `gestionar informe`, y no abre nada por sí mismo: lo cita '
                                       'el objetivo que el propietario crea en Alcance.',
 'area.blocker_eval': 'evaluación_de_impedimento',
 'area.improve.blocker_eval.purpose': 'Investigue un impedimento del código con observaciones, evidencia, hallazgos y limitaciones inmutables. La búsqueda requiere un ID de impedimento. Registrar hallazgos nunca resuelve el impedimento.',
 'area.improve.blocker_eval.short': 'Investigue un impedimento del código con observaciones, evidencia, hallazgos y limitaciones inmutables. La búsqueda requiere un ID de impedimento. Registrar hallazgos nunca resuelve el impedimento.',
 'area.improve.lab_case.purpose': 'Casos pertenecientes al laboratorio de mejora. Cree un caso, inspecciónelo o busque su rúbrica; la evaluación de propuestas permanece en mejorar laboratorio ejecutar.',
 'area.improve.lab_case.short': 'Casos pertenecientes al laboratorio de mejora. Cree un caso, inspecciónelo o busque su rúbrica; la evaluación de propuestas permanece en mejorar laboratorio ejecutar.',
 'area.lab_case': 'caso_de_laboratorio'}
