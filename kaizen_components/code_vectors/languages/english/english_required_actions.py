# kaizen-language-pack {"kind":"language_pack","language":"english","schema_version":1,"role":"messages"}
"""English required actions owned by kaizen_components/code_vectors."""

PACK = {
    'runtime.code_vectors.required_action.activate_exact_selected_profile': 'activate the exact selected '
                                                                            '{reranker} profile or set the '
                                                                            'payload field search_mode to '
                                                                            'semantic',
    'runtime.code_vectors.required_action.activate_full_context_checkpoint': 'activate the full-context '
                                                                             'checkpoint-native '
                                                                             'Float32-score reranker profile',
    'runtime.code_vectors.required_action.build_validate_promote_default': 'build, validate, and promote the '
                                                                           'default vector profiles',
    'runtime.code_vectors.required_action.complete_validate_vector_update': 'complete and validate '
                                                                            'vector-update before promotion',
    'runtime.code_vectors.required_action.configure_manage_vector_embedding': 'configure the `manage vector` '
                                                                              'embedding runtime',
    'runtime.code_vectors.required_action.encode_utf_rerun_verify': 're-encode as UTF-8 and rerun the '
                                                                    '`verify audit lint` codebase check',
    'runtime.code_vectors.required_action.file_search_semantic_set': 'file search is semantic-only, so set '
                                                                     'the payload field search_mode to semantic',
    'runtime.code_vectors.required_action.inspect_retained_failed_candidate': 'inspect the retained failed '
                                                                              'candidate payload before '
                                                                              'retrying',
    'runtime.code_vectors.required_action.pass_alphanumeric_extension': 'pass one alphanumeric extension',
    'runtime.code_vectors.required_action.pass_exact_promotion_confirmation': 'pass the exact '
                                                                              'promotion_confirmation_sha256 '
                                                                              'returned by vector-update',
    'runtime.code_vectors.required_action.pass_query': 'pass --query',
    'runtime.code_vectors.required_action.reduce_candidate_limit': 'reduce --candidate-limit',
    'runtime.code_vectors.required_action.repair_canonical_profile_configuration': 'repair the canonical '
                                                                                   'profile configuration',
    'runtime.code_vectors.required_action.repair_canonical_reranker_profile': 'repair the canonical reranker '
                                                                              'profile',
    'runtime.code_vectors.required_action.repair_promote_compatible_file': 'repair and promote one '
                                                                           'compatible file/line profile pair',
    'runtime.code_vectors.required_action.require_limit_candidate': 'require 1 <= limit <= candidate-limit '
                                                                    '<= 256',
    'runtime.code_vectors.required_action.rerun_verify_audit_lint': 'rerun the `verify audit lint` codebase '
                                                                    'check',
    'runtime.code_vectors.required_action.rerun_verify_audit_lint_codebase': 'rerun the `verify audit lint` '
                                                                             'codebase check before search',
    'runtime.code_vectors.required_action.rerun_verify_audit_lint_codebase_check': 'rerun the `verify audit '
                                                                                   'lint` codebase check, '
                                                                                   'rebuild complete `manage '
                                                                                   'vector` coverage, and '
                                                                                   'promote it',
    'runtime.code_vectors.required_action.restore_approved_shipped_vector': 'restore the approved shipped '
                                                                            '10,000-vector calibration '
                                                                            'constants',
    'runtime.code_vectors.required_action.restore_shipped_qwen_f32': 'restore the shipped qwen-f32-4096-v1 '
                                                                     'storage calibration row',
    'runtime.code_vectors.required_action.resume_manage_vector_rebuild': 'resume `manage vector rebuild` for '
                                                                         'the remaining scope or omit '
                                                                         'selection limits to complete the '
                                                                         'corpus',
    'runtime.code_vectors.required_action.review_pass_current_exact': 'review and pass the current exact '
                                                                      'confirmation hash',
    'runtime.code_vectors.required_action.review_validation_promote_profile': 'review validation, then '
                                                                              'promote the profile pair with '
                                                                              'its confirmation hash',
    'runtime.code_vectors.required_action.run_manage_vector_rebuild': 'run `manage vector rebuild`',
    'runtime.code_vectors.required_action.select_supported_exact_profile': 'select a supported exact profile',
    'runtime.code_vectors.required_action.shorten_query': 'shorten the query',
    'runtime.code_vectors.required_action.shorten_query_refactor_oversized': 'shorten the query or refactor '
                                                                             'the oversized target block',
    'runtime.code_vectors.required_action.use_semantic_reranked_file': 'use semantic|reranked and '
                                                                       'file|chunk|both',
}
