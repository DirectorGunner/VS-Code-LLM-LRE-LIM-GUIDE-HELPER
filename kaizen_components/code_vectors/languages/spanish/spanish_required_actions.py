# kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"messages"}
"""Acciones requeridas en español propias de kaizen_components/code_vectors."""

PACK = {
    'runtime.code_vectors.required_action.activate_exact_selected_profile': 'activa el perfil {reranker} exacto '
                                                                            'seleccionado o establece el campo '
                                                                            'search_mode de la carga en semantic',
    'runtime.code_vectors.required_action.activate_full_context_checkpoint': 'activa el perfil de reordenación de '
                                                                             'contexto completo nativo del punto '
                                                                             'de control con puntuación Float32',
    'runtime.code_vectors.required_action.build_validate_promote_default': 'construye, valida y promueve los '
                                                                           'perfiles de vectores por defecto',
    'runtime.code_vectors.required_action.complete_validate_vector_update': 'completa y valida vector-update '
                                                                            'antes de la promoción',
    'runtime.code_vectors.required_action.configure_manage_vector_embedding': 'configura el entorno de '
                                                                              'incrustación de `manage vector`',
    'runtime.code_vectors.required_action.encode_utf_rerun_verify': 'vuelve a codificar como UTF-8 y repite la '
                                                                    'comprobación del código base de `verify '
                                                                    'audit lint`',
    'runtime.code_vectors.required_action.file_search_semantic_set': 'la búsqueda de archivos es solo semántica, '
                                                                     'así que establece el campo search_mode de '
                                                                     'la carga en semantic',
    'runtime.code_vectors.required_action.inspect_retained_failed_candidate': 'inspecciona la carga del candidato '
                                                                              'fallido retenida antes de '
                                                                              'reintentar',
    'runtime.code_vectors.required_action.pass_alphanumeric_extension': 'pasa una extensión alfanumérica',
    'runtime.code_vectors.required_action.pass_exact_promotion_confirmation': 'pasa el '
                                                                              'promotion_confirmation_sha256 '
                                                                              'exacto devuelto por vector-update',
    'runtime.code_vectors.required_action.pass_query': 'pasa --query',
    'runtime.code_vectors.required_action.reduce_candidate_limit': 'reduce --candidate-limit',
    'runtime.code_vectors.required_action.repair_canonical_profile_configuration': 'repara la configuración '
                                                                                   'canónica de perfiles',
    'runtime.code_vectors.required_action.repair_canonical_reranker_profile': 'repara el perfil canónico de '
                                                                              'reordenación',
    'runtime.code_vectors.required_action.repair_promote_compatible_file': 'repara y promueve un par compatible '
                                                                           'de perfiles de archivo y línea',
    'runtime.code_vectors.required_action.require_limit_candidate': 'se requiere 1 <= limit <= candidate-limit '
                                                                    '<= 256',
    'runtime.code_vectors.required_action.rerun_verify_audit_lint': 'repite la comprobación del código base de '
                                                                    '`verify audit lint`',
    'runtime.code_vectors.required_action.rerun_verify_audit_lint_codebase': 'repite la comprobación del código '
                                                                             'base de `verify audit lint` antes '
                                                                             'de buscar',
    'runtime.code_vectors.required_action.rerun_verify_audit_lint_codebase_check': 'repite la comprobación del '
                                                                                   'código base de `verify audit '
                                                                                   'lint`, reconstruye la '
                                                                                   'cobertura completa de `manage '
                                                                                   'vector` y promuévela',
    'runtime.code_vectors.required_action.restore_approved_shipped_vector': 'restaura las constantes de '
                                                                            'calibración aprobadas de 10.000 '
                                                                            'vectores distribuidas',
    'runtime.code_vectors.required_action.restore_shipped_qwen_f32': 'restaura la fila de calibración de '
                                                                     'almacenamiento qwen-f32-4096-v1 distribuida',
    'runtime.code_vectors.required_action.resume_manage_vector_rebuild': 'reanuda `manage vector rebuild` para el '
                                                                         'alcance restante u omite los límites '
                                                                         'de selección para completar el corpus',
    'runtime.code_vectors.required_action.review_pass_current_exact': 'revisa y pasa el hash de confirmación '
                                                                      'exacto actual',
    'runtime.code_vectors.required_action.review_validation_promote_profile': 'revisa la validación y después '
                                                                              'promueve el par de perfiles con '
                                                                              'su hash de confirmación',
    'runtime.code_vectors.required_action.run_manage_vector_rebuild': 'ejecuta `manage vector rebuild`',
    'runtime.code_vectors.required_action.select_supported_exact_profile': 'selecciona un perfil exacto admitido',
    'runtime.code_vectors.required_action.shorten_query': 'acorta la consulta',
    'runtime.code_vectors.required_action.shorten_query_refactor_oversized': 'acorta la consulta o refactoriza '
                                                                             'el bloque objetivo sobredimensionado',
    'runtime.code_vectors.required_action.use_semantic_reranked_file': 'usa semantic|reranked y file|chunk|both',
}
