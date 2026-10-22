# kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"messages"}
"""Spanish catalogue text for verify: help."""

from __future__ import annotations

PACK: dict[str, str] = {'identifier.delegation_result': 'RESULT_PACKET_ID',
 'help.leaf.verify.delegation.check': (
    'Comience con el ID del paquete de resultado devuelto por adaptar delegación aceptar:\n    kaizen.py verificar delegación comprobar --id RESULT_PACKET_ID --salida_json\nEl dictamen es passed, failed o needs_review. La ausencia de evidencia, de comprobaciones obligatorias o de revisión del agente principal requiere revisión; las comprobaciones fallidas o las identidades dañadas producen un '
    'fallo. Lea el dictamen y los hallazgos, no solo el estatus. La comprobación lee la evidencia existente y no ejecuta pruebas.\n\nAntes de preparar la solicitud, indique sus comprobaciones obligatorias en request.json:\n    "contenido_json": {"verification": {"required_checks": ["unit_tests"]}}\nUna solicitud sin esa lista guardada no puede aprobarse. Utilice una solicitud nueva cuando cambie '
    'la lista acordada.\n\nRegistre la evidencia de revisión:\n1. Ejecute las comprobaciones indicadas con las herramientas de verificación pertinentes. Anote la ruta del repositorio y el sha256 de cada resultado revisado y de cada archivo de evidencia.\n2. Copie el objeto binding de este comando en el objeto revisión. Fija la solicitud, el '
    'resultado, los IDs de planes y tareas seleccionados y el manifiesto de especificación. Mantenga esas identidades sin cambios.\n3. Agregue outputs, checks, scope_review y requirements_review a ese objeto:\n    "outputs": [{"path": "OUTPUT_PATH", "sha256": "OUTPUT_SHA256"}],\n    "checks": [{"name": "unit_tests", "outcome": "passed",\n                "evidence": [{"path": '
    '"TEST_OUTPUT_PATH", "sha256": "TEST_SHA256"}]}],\n    "scope_review": "passed",\n    "requirements_review": "passed"\nResultados posibles: passed, failed, skipped, not_run. Cada comprobación obligatoria necesita evidencia aprobada con hash comprobado. Utilice una lista outputs vacía solo cuando toda la salida esté en el paquete de resultado. Incluya todos los IDs de planes y tareas '
    'seleccionados, incluidos los miembros del programa. La revisión del agente principal evalúa el significado y la integridad de la lista de resultados.\n4. Coloque el objeto en el campo revisión de review.json junto con resumen, conclusión y los hallazgos/soluciones que correspondan; luego regístrelo:\n    kaizen.py verificar delegación registrar --entrada_json review.json\nUtilice '
    'VERIFIED_ACCEPTABLE para una revisión aprobada, VERIFICATION_FAILED para una fallida o NEEDS_HUMAN_DECISION para una revisión incompleta. Una revisión estructurada positiva se rechaza hasta que sus comprobaciones se aprueben.\n5. Ejecute esta comprobación de nuevo. Se aplica por defecto la revisión más reciente, incluida una revisión negativa posterior. Para examinar un comprobante '
    'específico, pase --entrada_json selection.json con {"id_de_verificación": "qv_..."}.\n\nLos cambios en los bytes de la evidencia o de los resultados invalidan la revisión. Los cambios posteriores del plan no reescriben su asignación fijada. La corrección semántica sigue siendo decisión del agente principal.\nCampos de revisión: kaizen.py verificar delegación registrar --ayuda.'
 ),
 'identifier.audit_run': '<id-de-ejecución-de-auditoría>',
 'identifier.test_identity': '<identidad-de-prueba>',
 'identifier.learned': 'ld_...',
 'delegation.check.summary': '{result_id}: {verdict}',
 'runtime.verify.records.delegation_artifact_integrity': 'restaura los bytes del archivo citado o vuelve a '
                                                         'citarlo por su ruta y envía una revisión nueva',
 'runtime.verify.records.delegation_binding_action': 'ejecuta {command_verify_delegation_check} para el resultado '
                                                     'y copia su vinculación exacta en la revisión',
 'runtime.verify.records.delegation_check_evidence': 'cita evidencia cuyos hashes se hayan verificado para el '
                                                     'resultado de la verificación obligatoria',
 'runtime.verify.records.delegation_check_failed': 'resuelve la verificación fallida y envía una revisión nueva '
                                                   'con evidencia reciente',
 'runtime.verify.records.delegation_check_incomplete': 'realiza la verificación omitida o no ejecutada y registra '
                                                       'su resultado y evidencia',
 'runtime.verify.records.delegation_check_missing': 'realiza la verificación obligatoria indicada y registra su '
                                                    'resultado y evidencia',
 'runtime.verify.records.delegation_checklist_action': 'indica verification.required_checks como una lista no '
                                                       'vacía de nombres de verificación únicos y no vacíos',
 'runtime.verify.records.delegation_checklist_invalid': 'prepara una solicitud con una lista '
                                                        'verification.required_checks válida y no vacía',
 'runtime.verify.records.delegation_checklist_missing': 'prepara una solicitud que declare '
                                                        'verification.required_checks antes de solicitar una '
                                                        'verificación automática',
 'runtime.verify.records.delegation_evidence_action': 'cita cada resultado y cada archivo de evidencia '
                                                      'por su ruta en el repositorio con el sha256 que tiene ahora',
 'runtime.verify.records.delegation_not_passed': 'registra una conclusión negativa o incompleta hasta que se '
                                                 'aprueben todas las verificaciones obligatorias y la revisión '
                                                 'del responsable',
 'runtime.verify.records.delegation_packet_integrity': 'restaura los bytes registrados y verificados del paquete '
                                                       'antes de basarte en él',
 'runtime.verify.records.delegation_proof_failed': 'resuelve la conclusión negativa de la prueba y registra una '
                                                   'revisión nueva',
 'runtime.verify.records.delegation_proof_findings': 'resuelve los hallazgos registrados de la prueba antes de '
                                                     'obtener un resultado consultivo aprobado',
 'runtime.verify.records.delegation_proof_incomplete': 'registra una conclusión de aceptación solo después de '
                                                       'aprobar la revisión y las verificaciones obligatorias',
 'runtime.verify.records.delegation_proof_integrity': 'restaura el contenido registrado exacto de la prueba '
                                                      'seleccionada antes de basarte en su conclusión',
 'runtime.verify.records.delegation_proof_missing': 'registra una revisión de delegación con '
                                                    '{command_verify_delegation_record} usando la vinculación '
                                                    'devuelta',
 'runtime.verify.records.delegation_request_link': 'restaura la solicitud original exacta del resultado y su '
                                                   'destino correspondiente antes de la revisión',
 'runtime.verify.records.delegation_result_required': 'indica un paquete de resultados con {flag_id}; recupera su '
                                                      'solicitud original para encontrar los resultados '
                                                      'vinculados',
 'runtime.verify.records.delegation_review_action': 'indica una delegation-review de formato 1 con campos de '
                                                    'vinculación exactos, referencias de archivos y resultados '
                                                    'declarados',
 'runtime.verify.records.delegation_review_binding': 'registra una revisión que cubra esta solicitud, este '
                                                     'resultado, el manifiesto de fuentes y los planes y tareas '
                                                     'seleccionados exactos',
 'runtime.verify.records.delegation_review_failed': 'resuelve la revisión fallida del responsable y registra una '
                                                    'revisión nueva del resultado corregido',
 'runtime.verify.records.delegation_review_incomplete': 'completa las revisiones de alcance y requisitos del '
                                                        'responsable antes de registrar la aceptación',
 'runtime.verify.records.delegation_review_invalid': 'registra una delegation-review de formato 1 bien formada '
                                                     'para este resultado',
 'runtime.verify.records.delegation_source_integrity': 'restaura las revisiones exactas fijadas y los bytes de '
                                                       'las especificaciones administradas; no los sustituyas por '
                                                       'las fuentes actuales',
 'runtime.verify.records.delegation_sources_unverified': 'prepara una solicitud nueva con fuentes de '
                                                         'especificación validadas antes de la verificación '
                                                         'automática',
 'runtime.verify.records.learned_existing': 'usa la lección existente para este aprendizaje',
 'runtime.verify.records.learning_promoted': 'registro de aprendizaje que se promueve',
'runtime.verify.area.unavailable': 'esta área está en desarrollo; no se atienden invocaciones hasta que la '
                                    'función esté diseñada',
 'runtime.verify.audit.id_required': 'vuelve a enviar la solicitud con {flag_id} <id de la ejecución de '
                                     'auditoría>; `kaizen.py {command_verify_audit_search}` muestra las '
                                     'ejecuciones registradas',
 'runtime.verify.audit.path_paths': 'envía ruta para un archivo o directorio, o rutas para varios, no ambos',
 'runtime.verify.audit.relocations_path': 'relocations concilia la revisión de código registrada, que la revisión '
                                          'de ruta o rutas no toca. Quita ruta y rutas para revisar el código '
                                          'completo o quita relocations',
 'runtime.verify.audit.relocations_shape': 'enumera cada archivo o directorio movido desde la última revisión de '
                                           'código registrada como "old=new", o proporciona una lista vacía',
 'runtime.verify.audit.tokens_path': '`{flag_tokens}` amplía la revisión de una ruta; una revisión sin ruta '
                                     'siempre cuenta tokens. Indica path en {flag_input_json} o quita la opción',
 'runtime.verify.configuration.history': 'ejecuta `kaizen.py {command_manage_configuration_sync}` para registrar '
                                         'los valores actuales; el archivo ya está en uso y solo su historial '
                                         'está desactualizado',
 'runtime.verify.configuration.missing': 'restaura {filename}; todas las operaciones acotadas se rechazan '
                                         'mientras falte',
 'runtime.verify.test.id_required': 'vuelve a enviar la solicitud con {flag_id} <identidad del registro>',
 'runtime.verify.test.target_required': 'indica un grupo de pruebas, una identidad del registro, un tema '
                                        'declarado o un destino tests.<módulo> en {flag_input_json}',
 'runtime.verify.test.target_targets': 'envía destino para un destino de pruebas, o destinos para varios, no '
                                       'ambos, y ninguna entrada vacía',
 'runtime.verify.test.target_unknown': 'ejecuta `{command_verify_test_search}` y vuelve a enviar un destino '
                                       'registrado'
}
