"""Ordered kaizen.db indexes."""

from .code_line_audit_schema import CODE_AUDIT_INDEXES
from .code_vectors.control_schema import CODE_VECTOR_INDEXES

INDEXES = [
    "CREATE INDEX IF NOT EXISTS idx_gotcha_scope ON gotcha(scope)",
    "CREATE INDEX IF NOT EXISTS idx_learning_scope ON learning(scope)",
    "CREATE INDEX IF NOT EXISTS idx_learned_scope ON learned(scope)",
    "CREATE INDEX IF NOT EXISTS idx_tasks_status ON tasks(status)",
    "CREATE INDEX IF NOT EXISTS idx_plans_task ON plans(task_id)",
    "CREATE INDEX IF NOT EXISTS idx_ledger_task ON ledger_events(task_id)",
    "CREATE INDEX IF NOT EXISTS idx_artifacts_path ON artifacts(path)",
    "CREATE INDEX IF NOT EXISTS idx_eval_cases_category ON eval_cases(category)",
    "CREATE INDEX IF NOT EXISTS idx_sources_source_id ON source_locks(source_id)",
    "CREATE INDEX IF NOT EXISTS idx_irl_review ON irl_reviews(review_id)",
    "CREATE INDEX IF NOT EXISTS idx_anti_patterns_scope ON anti_patterns(scope)",
    "CREATE INDEX IF NOT EXISTS idx_private_policy_scope ON private_policy(scope)",
    "CREATE INDEX IF NOT EXISTS idx_private_policy_trigger ON private_policy(trigger)",
    "CREATE INDEX IF NOT EXISTS idx_private_policy_status ON private_policy(status)",
    "CREATE INDEX IF NOT EXISTS idx_evidence_documents_source ON evidence_documents(source_lock_id)",
    "CREATE INDEX IF NOT EXISTS idx_evidence_blocks_document ON evidence_blocks(document_id)",
    "CREATE INDEX IF NOT EXISTS idx_evidence_chunks_document ON evidence_chunks(document_id)",
    "CREATE INDEX IF NOT EXISTS idx_trace_events_task ON trace_events(task_id)",
    "CREATE INDEX IF NOT EXISTS idx_trace_events_trace ON trace_events(trace_id)",
    "CREATE INDEX IF NOT EXISTS idx_eval_scores_trace ON eval_scores(trace_event_id)",
    "CREATE INDEX IF NOT EXISTS idx_improvement_proposals_contract ON improvement_proposals(contract)",
    "CREATE INDEX IF NOT EXISTS idx_generative_runs_backend ON generative_runs(backend)",
    "CREATE INDEX IF NOT EXISTS idx_generative_runs_task ON generative_runs(task_id)",
    "CREATE INDEX IF NOT EXISTS idx_gen_routes_pair ON generative_run_routes(ab_pair_id)",
    "CREATE INDEX IF NOT EXISTS idx_agent_runs_task ON agent_runs(task_id)",
    "CREATE INDEX IF NOT EXISTS idx_agent_events_run ON agent_events(agent_run_id)",
    # Idempotent replay: a repeated (run, source_event_id) is a no-op under T6's INSERT OR IGNORE.
    # Partial so locally-minted events (source_event_id NULL) never collide.
    "CREATE UNIQUE INDEX IF NOT EXISTS idx_agent_events_source ON agent_events(agent_run_id, source_event_id) "
    "WHERE source_event_id IS NOT NULL",
    "CREATE UNIQUE INDEX IF NOT EXISTS idx_model_io_created_event ON model_io_entries(created_event_id)",
    "CREATE UNIQUE INDEX IF NOT EXISTS idx_model_io_source ON model_io_entries(agent_run_id, source_event_id)",
    "CREATE INDEX IF NOT EXISTS idx_model_io_session ON model_io_entries(session_id, created_at, id)",
    "CREATE INDEX IF NOT EXISTS idx_model_io_pending ON model_io_entries(agent_run_id, delivery_state) "
    "WHERE direction = 'outbound' AND delivery_state IN ('prepared', 'accepted', 'uncertain')",
    "CREATE UNIQUE INDEX IF NOT EXISTS idx_provider_io_created_event ON provider_io_entries(created_event_id)",
    "CREATE UNIQUE INDEX IF NOT EXISTS idx_provider_io_projected_event ON provider_io_entries(projected_event_id)",
    "CREATE UNIQUE INDEX IF NOT EXISTS idx_provider_io_ingress ON provider_io_entries(ingress_event_id)",
    "CREATE UNIQUE INDEX IF NOT EXISTS idx_provider_io_source ON provider_io_entries(transport_id, vendor_session_root_id, source_event_id) "
    "WHERE source_event_id IS NOT NULL",
    "CREATE INDEX IF NOT EXISTS idx_provider_io_session ON provider_io_entries(session_id, created_at, id)",
    # v8 M2 session records (C5 timeline joins children by session_id).
    "CREATE INDEX IF NOT EXISTS idx_agent_sessions_task ON agent_sessions(task_id)",
    "CREATE INDEX IF NOT EXISTS idx_user_instructions_session ON user_instructions(session_id)",
    "CREATE INDEX IF NOT EXISTS idx_goals_session ON goals(session_id)",
    "CREATE INDEX IF NOT EXISTS idx_approval_requests_session ON approval_requests(session_id)",
    "CREATE INDEX IF NOT EXISTS idx_approval_requests_corr ON approval_requests(correlation_id)",
    "CREATE INDEX IF NOT EXISTS idx_mode_profiles_name ON mode_profiles(name)",
    # v8 M3 policy authority rules (load_rules() scans by verb).
    "CREATE INDEX IF NOT EXISTS idx_authority_rules_verb ON authority_rules(verb)",
    # v8 M13 backend registry (resolve_endpoint orders enabled rows by priority).
    "CREATE INDEX IF NOT EXISTS idx_backend_endpoints_priority ON backend_endpoints(enabled, priority)",
    "CREATE UNIQUE INDEX IF NOT EXISTS idx_skill_context_sync_current ON skill_context_syncs(is_current) "
    "WHERE is_current = 1",
    "CREATE UNIQUE INDEX IF NOT EXISTS idx_skill_context_sync_name ON skill_contexts(sync_id, skill_name)",
    "CREATE INDEX IF NOT EXISTS idx_skill_contexts_sync ON skill_contexts(sync_id)",
    "CREATE UNIQUE INDEX IF NOT EXISTS idx_skill_context_surface_host ON skill_context_surfaces(context_id, host)",
    "CREATE INDEX IF NOT EXISTS idx_skill_context_events_sync ON skill_context_events(sync_id)",
]
INDEXES.extend(CODE_AUDIT_INDEXES)
INDEXES.extend(CODE_VECTOR_INDEXES)
