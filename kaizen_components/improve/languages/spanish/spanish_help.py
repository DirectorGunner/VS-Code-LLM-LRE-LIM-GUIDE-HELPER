# kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"messages"}
"""Spanish catalogue text for improve: help."""

from __future__ import annotations

PACK: dict[str, str] = {'identifier.blocker_eval': 'bev_...',
 'identifier.proposal': 'ip_...',
 'identifier.lab_case': 'qe_...',
 'identifier.retrospective': 'ret_...',
 'help.leaf.improve.blocker_eval.create': (
    'Primero consulte el impedimento para obtener su task_revision_id y current_event_id. Ejecute la reproducción o comprobación pertinente y guarde su salida como archivos de evidencia. Este comando registra la investigación; no ejecuta comprobaciones.\n\nUtilice evaluation.json con esta estructura y reemplace los identificadores y hashes por los valores '
    'consultados:\n    {\n      "id_de_impedimento": "BLOCKER_ID", "id_de_evento_esperado": "CURRENT_EVENT_ID",\n      "id_de_revisión_de_tarea": "TASK_REVISION_ID",\n      "pregunta": "¿La reproducción que fallaba alcanza ahora el estado requerido?",\n      "método": "Describa el comando o la inspección exactos realizados.",\n      "observaciones": "Registre lo ocurrido, incluidos los intentos '
    'incompletos.",\n      "hallazgos": "Explique qué respaldan esas observaciones.",\n      "limitaciones": "Indique las condiciones no probadas.",\n      "sujetos": [{"path": "SUBJECT_PATH", "sha256": "SUBJECT_SHA256"}],\n      "evidencia": [{"path": "EVIDENCE_PATH", "sha256": "EVIDENCE_SHA256"}]\n    }\n    kaizen.py mejorar evaluación_de_impedimento crear --entrada_json evaluation.json '
    '--salida_json\n\nLos hallazgos pueden ser negativos o no concluyentes. Una nueva investigación puede indicar id_de_evaluación_anterior; cada registro permanece inmutable.\n\nDespués de decidir que la evidencia respalda la resolución, utilice adaptar impedimento resolver con estado_esperado, id_de_evento_esperado, resumen y id_de_evaluación. La resolución vuelve a comprobar los bytes de los '
    'elementos y de la evidencia y vincula la evaluación a esa ocurrencia. Un impedimento reabierto requiere una nueva investigación. Las comprobaciones de archivos describen instantáneas observadas y no bloquean el sistema de archivos.'
 ),
 'lab.case.invalid_expected_json': 'expected_json debe contener JSON válido',
 'lab.case.invalid_limit': 'proporcione un límite entre 1 y {maximum}',
 'lab.case.missing': 'busque en mejorar caso_de_laboratorio y seleccione un caso existente',
 'lab.case.required': 'cree casos de laboratorio mediante mejorar caso_de_laboratorio crear antes de evaluar propuestas',
 'lab.case_set.count': 'Casos de laboratorio: {count}',
 'lab.case_set.heading': '## Casos de laboratorio (el conjunto de entrenamiento)'}
