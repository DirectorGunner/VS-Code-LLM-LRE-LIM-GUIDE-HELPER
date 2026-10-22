# kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"messages"}
"""Textos de respuesta en español propios de kaizen_components/reprose_engine."""

PACK = {
    'runtime.reprose_engine.answer.accepted_rendered_evidence': 'evidencia de representación aceptada',
    'runtime.reprose_engine.answer.aggregate_read_exceeds_bytes': 'la lectura agregada de {label} supera '
                                                                  '{max_total_bytes} bytes',
    'runtime.reprose_engine.answer.campaign_archive': 'archivo de la campaña',
    'runtime.reprose_engine.answer.changed_content_requires_independent': 'El contenido cambiado requiere una revisión '
                                                                          'independiente de fidelidad semántica; las '
                                                                          'comprobaciones deterministas no establecen '
                                                                          'el significado.',
    'runtime.reprose_engine.answer.changed_prose_requires_independent': 'La prosa cambiada requiere una revisión '
                                                                        'independiente de fidelidad semántica; las '
                                                                        'comprobaciones deterministas no establecen el '
                                                                        'significado.',
    'runtime.reprose_engine.answer.codex_final_answer': 'respuesta final de Codex',
    'runtime.reprose_engine.answer.not_in_packet': 'no está en el paquete',
    'runtime.reprose_engine.answer.patch_returned_span': 'no se devolvió ningún parche para este tramo',
    'runtime.reprose_engine.answer.replacement_adds_protected_tokens': 'el reemplazo añade tokens protegidos',
    'runtime.reprose_engine.answer.replacement_changes_default_behavior': 'el reemplazo cambia el recuento de '
                                                                          'conceptos de comportamiento por defecto',
    'runtime.reprose_engine.answer.replacement_changes_protected_numeric': 'el reemplazo cambia tokens numéricos '
                                                                           'protegidos',
    'runtime.reprose_engine.answer.replacement_introduces_characters_absent': 'el reemplazo introduce caracteres '
                                                                              'ausentes de su repertorio de origen: '
                                                                              '{characters}',
    'runtime.reprose_engine.answer.replacement_loses_protected_tokens': 'el reemplazo pierde tokens protegidos',
    'runtime.reprose_engine.answer.replacement_reorders_protected_tokens': 'el reemplazo reordena tokens protegidos',
    'runtime.reprose_engine.answer.request_carried_packet': 'la solicitud no llevaba paquete',
    'runtime.reprose_engine.answer.retained_rejection': 'rechazo retenido',
    'runtime.reprose_engine.answer.retained_rejection_enumeration_exceeded': 'la enumeración de rechazos retenidos '
                                                                             'superó {max_entries} entradas',
    'runtime.reprose_engine.answer.runner_patch': 'parche del ejecutor',
    'runtime.reprose_engine.answer.stored_evidence_invoke_verify': 'Solo evidencia almacenada; invoca verify para una '
                                                                   'comprobación nueva de la fuente. Esta operación no '
                                                                   'inicia ningún trabajo.',
}
