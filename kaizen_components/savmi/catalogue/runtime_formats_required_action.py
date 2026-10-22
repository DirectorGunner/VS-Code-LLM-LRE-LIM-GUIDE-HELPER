"""Explicit formatted consumers under the runtime.<feature>.required_action.* runtime message keys."""

REQUIRED_ACTION_FORMAT_KEYS = frozenset({
    'runtime.backends.required_action.start_ollama_setup_run',
    'runtime.code_vectors.required_action.activate_exact_selected_profile',
    'runtime.core.required_action.basis_carries_rate_card',
    'runtime.core.required_action.supply_exact_hex',
    'runtime.core.required_action.supply_nonblank',
    'runtime.fleet.required_action.resolve_fork_recommend',
    'runtime.orchestration.adapters.required_action.contain_exactly_non_empty',
    'runtime.orchestration.adapters.required_action.provide_readable_regular_utf',
    'runtime.orchestration.adapters.required_action.set_owner_protected_utf',
    'runtime.orchestration.required_action.bounded_nonempty_text',
    'runtime.orchestration.required_action.set_to_one_of',
    'runtime.orchestration.supervision.required_action.fleet_field',
    'runtime.orchestration.supervision.required_action.session_id_non_empty',
    'runtime.orchestration.supervision.required_action.session_id_trimmed_non',
    'runtime.reprose_engine.controllers.required_action.pass_campaigns_root_folder',
    'runtime.session_import.required_action.name_one_of',
    'runtime.skill_management.required_action.run_manage_skills_register',
})
