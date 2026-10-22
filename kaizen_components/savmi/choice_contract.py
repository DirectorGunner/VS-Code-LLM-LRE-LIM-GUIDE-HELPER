"""Closed CLI value domains, declared from their validating owners rather than help prose."""

# Sources are verified by focused vocabulary-parity tests. Lifecycle search filters remain free-form.
DOMAINS = {
    "engine_mode": ("file", "span"),  # manage.engine_service._engine_create
    "engine_confirmation": ("yes", "no"),  # manage.engine_service._engine_delete
    "owner_confirmation": ("yes", "no"),  # manage.gotcha_permission.confirm_owner_permission
    "rule_create_target": ("item",),  # manage.rules_service._write
    "rule_edit_target": ("item", "number", "order", "move"),
    "publication_recovery": ("resume", "restore"),  # manage.rules_service._apply
    "executor": ("owner", "model", "either"),  # plan_task_support._EXECUTORS
    "answered_by": ("owner", "model", "joint"),  # scope.plan_qa_records._ANSWERED_BY
    "decision": ("approved", "rejected"),  # scope.plan_qa_records._answer
    "permission_mode": ("plan", "ask", "agent", "full"),  # session_records_support.PERMISSION_MODES
    "profile_action": ("list", "show", "set"),  # session_record_store.mode_profiles.mode_profile
    "plan_action": ("plan", "apply"),  # manage.record_purge_tables.PURGE_ACTIONS, manage.service._database
    "skill_action": ("status", "plan", "apply"),  # manage.skill_dispatch._skill_management_dispatch
    "plan_state": ("ready", "progressing", "implemented", "completed", "abandoned"),  # plan_records_schema
    "task_state": ("ready", "completed", "abandoned"),  # planning_schema_declarations tasks.state
    "blocker_state": ("open", "resolved", "superseded"),  # plan_records_schema.blocker
    "blocker_category": ("decision", "approval", "guidance", "dependency", "terminal_failure"),
    "delegation_status": ("unanswered", "answered"),  # delegation_reads.search_packets
    "priority": ("low", "normal", "high", "critical"),  # schemas.registry_vocabulary.KAIZEN_ENUMS
    "learning_category": ("code-error", "test-failure", "build-packaging", "tooling", "performance",
                          "data-integrity", "ux", "behavior", "process-workflow", "doc-drift",
                          "environment", "security", "agent-conduct", "external"),
    "authority_tier": ("normative", "official_docs", "implementation", "design_guidance"),
    "node_role": ("coordinator", "worker", "hub", "model-server"),
    "verdict": ("yes", "no"),  # schemas.registry.EVAL_VERDICTS
    "report_kind": ("task", "ledger", "learning", "evidence", "lab_case", "source", "anti_pattern",
                    "weekly", "monthly", "yearly", "topic"),  # manage.reports.REPORT_MAP
    "graph_mode": ("neighbourhood", "impact"),  # graph.knowledge.reads.MODES
    "content_role": ("ingest", "digest", "skill_digest", "vector"),  # manage.content_store_records
    "content_scope": ("project", "corpus", "skill_root"),
    "publication_posture": ("published", "unpublished"),
    "content_state": ("active", "retired"),
    "rule_scope": ("project", "machine"),  # manage.rule_context.command_context
    "definition_scope": ("project",),
    "publication_state": ("published", "draft", "history"),  # doctrine.item_queries.STATES
    "provider_session_state": ("active", "sealed"),  # session_import.session_reads.SESSION_STATES
    "kaizen_session_state": ("open", "closed", "canceled", "failed"),  # session_record_store.session_reads
    "session_settable_state": ("closed", "canceled"),
    "session_rating": ("poor", "acceptable", "excellent", "clear"),
    "model_action": ("check", "relink", "delete"),  # model_catalog_reconcile.reconcile_catalog
    "learning_revision_status": ("active", "superseded"),  # glld_records.REVISION_STATUSES
    "gotcha_revision_status": ("active", "resolved", "superseded"),
    "skill_host": ("codex", "claude", "both"),  # skill_context_management.inventory._hosts
    "backend_lane": ("embed", "text", "judge", "rerank"),  # backend_registry.LANES
    "annotation_target": ("code", "goal", "goal_revision", "plan", "plan_revision", "task",
                          "task_revision", "plan_qa", "blocker", "gotcha", "learning", "learned",
                          "retrospective", "research", "session_turn"),  # annotation_records.ANNOTATION_TARGETS
    "fleet_action": ("reconcile", "sweep", "status"),  # fleet.records.reconcile
}

PAYLOAD_CHOICES = {
    ("scope", "source", "assess"): {"authority_tier": "authority_tier"},
    ("adapt", "blocker", "create"): {"category": "blocker_category"},
    ("manage", "database", "purge"): {"action": "plan_action"},
    ("manage", "database", "restore"): {"action": "plan_action"},
    ("manage", "skills", "register"): {"action": "skill_action"},
    ("manage", "skills", "rebuild"): {"action": "skill_action"},
    ("manage", "skills", "reconcile"): {"action": "plan_action"},
    ("manage", "report", "create"): {"kind": "report_kind"},
    ("manage", "fleet", "register"): {"role": "node_role"},
    ("manage", "intake", "register"): {"role": "content_role", "scope_kind": "content_scope",
                                        "publication_posture": "publication_posture"},
    ("improve", "lab", "record"): {"verdict": "verdict", "priority": "priority"},
}
for _verb in ("create", "revise"):
    for _area in ("plan", "research"):
        PAYLOAD_CHOICES[("scope", _area, _verb)] = {"executor": "executor"}
    PAYLOAD_CHOICES[("scope", "answer", _verb)] = {"answered_by": "answered_by", "decision": "decision"}
    PAYLOAD_CHOICES[("adapt", "learning", _verb)] = {"category": "learning_category", "priority": "priority"}
for _verb in ("create", "revise", "select"):
    PAYLOAD_CHOICES[("manage", "profile", _verb)] = {"action": "profile_action", "permission_mode": "permission_mode"}
for _verb in ("resolve", "reopen", "supersede"):
    PAYLOAD_CHOICES[("adapt", "blocker", _verb)] = {"expected_state": "blocker_state"}

# Only these declared arrays translate elements; arbitrary nested data stays opaque.
LIST_VALUE_FIELDS = frozenset({
    ("manage", "model", "register", "lanes"),
    ("manage", "skills", "register", "host"),
    ("manage", "skills", "rebuild", "host"),
    ("manage", "skills", "reconcile", "host"),
})
LIST_ONLY_VALUE_FIELDS = LIST_VALUE_FIELDS - {("manage", "skills", "reconcile", "host")}
PAYLOAD_CHOICES[("manage", "model", "register")] = {"action": "model_action", "lanes": "backend_lane"}
PAYLOAD_CHOICES[("manage", "model", "reconcile")] = {"action": "model_action"}
PAYLOAD_CHOICES[("manage", "kaizen_session", "mutate")] = {
    "change_state": "session_settable_state", "change_rating": "session_rating",
}
PAYLOAD_CHOICES[("adapt", "learning", "revise")]["status"] = "learning_revision_status"
PAYLOAD_CHOICES[("manage", "gotcha", "revise")] = {"status": "gotcha_revision_status"}
PAYLOAD_CHOICES[("manage", "fleet", "reconcile")] = {"action": "fleet_action"}
for _verb in ("register", "rebuild", "reconcile"):
    PAYLOAD_CHOICES[("manage", "skills", _verb)]["host"] = "skill_host"
for _family in ("scope", "adapt", "verify", "manage", "improve"):
    for _verb in ("add", "revise"):
        PAYLOAD_CHOICES[(_family, "annotation", _verb)] = {"target_type": "annotation_target"}

for _area in ("rules", "definitions"):
    PAYLOAD_CHOICES[("manage", _area, "create")] = {"target": "rule_create_target"}
    PAYLOAD_CHOICES[("manage", _area, "edit")] = {"target": "rule_edit_target"}
    PAYLOAD_CHOICES[("manage", _area, "hash")] = {"recovery": "publication_recovery"}

PROMPT_CHOICES = {
    ("manage", "gotcha", "create", "owner_permission"): "owner_confirmation",
    ("manage", "gotcha", "revise", "owner_permission"): "owner_confirmation",
    ("manage", "engines", "reprose", "delete_campaign"): "engine_confirmation",
}

OPTION_CHOICES = {
    ("manage", "engines", "reprose"): {"--mode": "engine_mode"},
    ("scope", "plan", "search"): {"--status": "plan_state"},
    ("scope", "research", "search"): {"--status": "plan_state"},
    ("scope", "program", "search"): {"--status": "plan_state"},
    ("adapt", "blocker", "search"): {"--status": "blocker_state"},
    ("adapt", "task", "search"): {"--status": "task_state"},
    ("adapt", "delegation", "search"): {"--status": "delegation_status"},
    ("manage", "report", "search"): {"--kind": "report_kind"},
    ("manage", "graph", "search"): {"--mode": "graph_mode"},
    ("manage", "intake", "search"): {"--status": "content_state"},
}
for _area, _domain in (("provider_session", "provider_session_state"), ("kaizen_session", "kaizen_session_state")):
    OPTION_CHOICES[("manage", _area, "search")] = {"--status": _domain}
    OPTION_CHOICES[("manage", _area, "check")] = {"--in_state": _domain}
for _area in ("plan", "research", "program", "situation"):
    # adapt.service._typed_plan/_program/_situation all filter the closed planning states.
    OPTION_CHOICES[("adapt", _area, "search")] = {"--status": "plan_state"}
for _area, _scope in (("rules", "rule_scope"), ("definitions", "definition_scope")):
    for _verb in ("search", "return", "hash", "create", "edit", "sync"):
        _choices = {"--scope": _scope}
        if _verb in ("search", "return", "hash"):
            _choices["--state"] = "publication_state"
        OPTION_CHOICES[("manage", _area, _verb)] = _choices


def catalogue_domains() -> dict[str, tuple[str, ...]]:
    return {"choice." + domain: tuple(f"choice.{domain}.{value}" for value in values)
            for domain, values in DOMAINS.items()}
