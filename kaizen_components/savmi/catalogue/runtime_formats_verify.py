"""Explicit formatted consumers under the runtime.verify.* runtime message keys."""

VERIFY_FORMAT_KEYS = frozenset({
    'runtime.verify.audit.id_required',
    'runtime.verify.code_audit.answer.family_import',
    'runtime.verify.audit.tokens_path',
    'runtime.verify.configuration.history',
    'runtime.verify.configuration.missing',
    'runtime.verify.records.delegation_binding_action',
    'runtime.verify.records.delegation_proof_missing',
    'runtime.verify.records.delegation_result_required',
    'runtime.verify.test.id_required',
    'runtime.verify.test.target_required',
    'runtime.verify.test.target_unknown',
})
