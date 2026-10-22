# kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"messages"}
"""Textos de respuesta en español propios de kaizen_components/reprose_engine/controllers."""

PACK = {
    'runtime.reprose_engine.controllers.answer.created_campaign_registered_below': 'la campaña creada no está '
                                                                                   'registrada bajo la raíz de '
                                                                                   'campañas',
    'runtime.reprose_engine.controllers.answer.first_campaign_direct_root': 'la primera campaña debe ser una carpeta '
                                                                            'hija directa de la raíz de campañas con '
                                                                            'campaign.json',
    'runtime.reprose_engine.controllers.answer.identity_capture_failed': 'la captura de identidad falló: {error}',
    'runtime.reprose_engine.controllers.answer.join_staged_reprose_campaigns': 'Une las campañas de Reprose preparadas '
                                                                               'en sucesión determinista.',
    'runtime.reprose_engine.controllers.answer.launcher_handoff_evidence': 'evidencia de traspaso del lanzador',
    'runtime.reprose_engine.controllers.answer.process_birth_identity_captured': 'no se capturó la identidad de '
                                                                                 'nacimiento del proceso',
    'runtime.reprose_engine.controllers.answer.staged_root_campaigns_first': 'la raíz preparada, la raíz de campañas y '
                                                                             'la primera campaña deben ser directorios',
    'runtime.reprose_engine.controllers.answer.supervisor_lock_beneath_campaigns': 'el bloqueo del supervisor debe '
                                                                                   'estar bajo la raíz de campañas',
    'runtime.reprose_engine.controllers.answer.supervisor_lock_name_file': 'el bloqueo del supervisor debe nombrar un '
                                                                           'archivo en un directorio',
}
