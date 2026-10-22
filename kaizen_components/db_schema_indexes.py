"""Ordered kaizen.db indexes."""

from kaizen_components.verify.code_line_audit_schema import CODE_AUDIT_INDEXES
from .code_vectors.control_schema import CODE_VECTOR_INDEXES
from .plan_qa_schema import PLAN_QA_UNIQUE_INDEX_SQL
from .planning_schema_declarations import PLANNING_INDEXES
from .session_attachment_schema import SESSION_ATTACHMENT_INDEXES

INDEXES = [
    "CREATE INDEX IF NOT EXISTS idx_gotcha_scope ON gotcha(scope)",
    "CREATE INDEX IF NOT EXISTS idx_learning_scope ON learning(scope)",
    "CREATE INDEX IF NOT EXISTS idx_learned_scope ON learned(scope)",
    # One physical row owns both a plan question and its matching answer.
    PLAN_QA_UNIQUE_INDEX_SQL,
    "CREATE INDEX IF NOT EXISTS idx_artifacts_path ON artifacts(path)",
    "CREATE INDEX IF NOT EXISTS idx_eval_cases_category ON eval_cases(category)",
    "CREATE INDEX IF NOT EXISTS idx_sources_source_id ON source_locks(source_id)",
    "CREATE INDEX IF NOT EXISTS idx_anti_patterns_scope ON anti_patterns(scope)",
    "CREATE INDEX IF NOT EXISTS idx_improvement_proposals_contract ON improvement_proposals(contract)",
    "CREATE INDEX IF NOT EXISTS idx_generative_runs_backend ON generative_runs(backend)",
    "CREATE INDEX IF NOT EXISTS idx_generative_runs_task ON generative_runs(task_id)",
    "CREATE INDEX IF NOT EXISTS idx_gen_routes_pair ON generative_run_routes(ab_pair_id)",
    # session records (the session timeline joins children by session_id).
    "CREATE INDEX IF NOT EXISTS idx_agent_sessions_task ON kaizen_agent_sessions(task_id)",
    "CREATE INDEX IF NOT EXISTS idx_user_instructions_session ON user_instructions(session_id)",
    "CREATE INDEX IF NOT EXISTS idx_approval_requests_session ON approval_requests(session_id)",
    "CREATE INDEX IF NOT EXISTS idx_approval_requests_corr ON approval_requests(correlation_id)",
    "CREATE INDEX IF NOT EXISTS idx_mode_profiles_name ON mode_profiles(name)",
    # policy authority rules (load_rules() scans by verb).
    "CREATE INDEX IF NOT EXISTS idx_authority_rules_verb ON authority_rules(verb)",
    # backend registry (resolve_endpoint orders enabled rows by priority).
    "CREATE INDEX IF NOT EXISTS idx_backend_endpoints_priority ON backend_endpoints(enabled, priority)",
    "CREATE UNIQUE INDEX IF NOT EXISTS idx_skill_context_sync_current ON skill_context_syncs(is_current) "
    "WHERE is_current = 1",
    "CREATE UNIQUE INDEX IF NOT EXISTS idx_skill_context_sync_name ON skill_contexts(sync_id, skill_name)",
    "CREATE INDEX IF NOT EXISTS idx_skill_contexts_sync ON skill_contexts(sync_id)",
    "CREATE UNIQUE INDEX IF NOT EXISTS idx_skill_context_surface_host ON skill_context_surfaces(context_id, host)",
    "CREATE INDEX IF NOT EXISTS idx_skill_context_events_sync ON skill_context_events(sync_id)",
]
INDEXES.extend(PLANNING_INDEXES)
INDEXES.extend(SESSION_ATTACHMENT_INDEXES)
INDEXES.extend(CODE_AUDIT_INDEXES)
INDEXES.extend(CODE_VECTOR_INDEXES)
