"""Authoritative module ownership for the canonical test runner's explicit lanes."""

from __future__ import annotations

from pathlib import Path


TEST_ROOT = Path(__file__).resolve().parent

LANE_DESCRIPTIONS = {
    "core": "fast deterministic unit, static, schema, and contract tests (default)",
    "platform": "bounded Windows/POSIX filesystem, process, installer, and transport contracts",
    "slow": "subprocess-heavy, concurrency, timeout, benchmark, and integration tests (explicit only)",
    "live": "provider and live-service tests (explicit only; individual environment gates still apply)",
    "extension": "unreleased extension foundation tests (local explicit only)",
}

CORE_MODULES = {
    "test_apply_evidence",
    "test_artifact_cache",
    "test_aux",
    "test_claude_sdk_adapter",
    "test_claude_worker_protocol",
    "test_code_line_audit",
    "test_code_vectors_scope",
    "test_code_vectors_cli",
    "test_code_vector_config",
    "test_code_audit_rules",
    "test_code_audit_cli",
    "test_code_audit_reviewer",
    "test_code_audit_projection",
    "test_code_audit_typescript",
    "test_context_minify",
    "test_contract_contextifier",
    "test_continuation",
    "test_contract_lint",
    "test_connection_service",
    "test_conversation_service",
    "test_diff_snapshots",
    "test_fixture_isolation",
    "test_fleet_reducers",
    "test_history_service",
    "test_import_guard",
    "test_local_model_io",
    "test_local_runtime_pointer",
    "test_legacy_test_exclusion",
    "test_model_io",
    "test_model_pins",
    "test_orchestration_modes",
    "test_output",
    "test_policy",
    "test_provider_io",
    "test_retired_product_absence",
    "test_redaction",
    "test_repository_structure",
    "test_release_cleanup",
    "test_release_validation",
    "test_schema",
    "test_security_hardening",
    "test_capability_snapshot_read",
    "test_session_artifacts",
    "test_session_reads",
    "test_skill_ops",
    "test_skill_management",
    "test_skill_publication",
    "test_assembly_retirement",
    "test_streaming",
    "test_test_runner",
    "test_retained_test_data",
    "test_release_validation",
    "test_validate_dco",
    "test_vectors",
    "test_workspace_code_audit",
    "test_workflow_static",
    "test_workflow_control",
    "test_workflow_history",
    "test_workflow_service",
    "test_yt_transcript",
}

PLATFORM_MODULES = {
    "test_children",
    "test_claude_runtime_setup",
    "test_codex_observed_hooks",
    "test_composer_profile_store",
    "test_installer_claude_runtime",
    "test_installer_sh_static",
    "test_installer_static",
    "test_installer_repairs",
    "test_import_read_purity",
    "test_loopback_transport",
    "test_model_catalog",
    "test_otel_rx",
    "test_p0_transport_integration",
    "test_proposal_executor",
    "test_provider_targets",
    "test_provider_transport",
    "test_transcript_research",
    "test_workspace_path_authority",
    "test_workspace_allocation",
    "test_yt_transcript_migration",
}

SLOW_MODULES = {
    "test_agent_runs",
    "test_approval_broker",
    "test_backend_registry",
    "test_backends",
    "test_bench_smoke",
    "test_claude_runtime",
    "test_cli_wiring",
    "test_code_vectors_storage",
    "test_code_vectors_runtime",
    "test_code_vectors_reset",
    "test_codex_adapter",
    "test_comfy_mcp",
    "test_comfy_runtime",
    "test_comfyui",
    "test_control_http",
    "test_db_backup",
    "test_db_retry",
    "test_dedup",
    "test_diff_approval",
    "test_dispatch",
    "test_doc_examples",
    "test_fleet_authoritative",
    "test_fleet_coordination",
    "test_fleet_core",
    "test_fleet_hub",
    "test_fleet_metrics",
    "test_fleet_ops",
    "test_governed_mode",
    "test_hooked_governor",
    "test_input_hardening",
    "test_integration_chains",
    "test_irl_ops",
    "test_judge",
    "test_lab_misc_ops",
    "test_learning_ops",
    "test_local_llm_adapter",
    "test_migration_ops",
    "test_mirror",
    "test_mode_profiles",
    "test_model_candidates",
    "test_model_monitor",
    "test_model_monitor_gui",
    "test_multimodel_vectors",
    "test_observed_claude_hooks",
    "test_op_coverage",
    "test_output_validate",
    "test_pii_scan",
    "test_plan_packet_ops",
    "test_policy_ops",
    "test_pytorch",
    "test_quality_ops",
    "test_reconcile",
    "test_records",
    "test_remote_dispatch",
    "test_report_ops",
    "test_reports",
    "test_retrieval",
    "test_search_escaping",
    "test_session_artifact_flow",
    "test_session_drive",
    "test_session_records",
    "test_skill_context",
    "test_supervisor",
    "test_tool_gateway",
    "test_transformers_backend",
    "test_vector_funnel_lifecycle",
    "test_vendor_supervisor",
}

LIVE_MODULES = {
    "test_backends_live",
    "test_claude_live",
    "test_codex_live",
    "test_comfyui_live",
    "test_model_integration",
    "test_observed_claude_live",
    "test_session_artifacts_live",
}

LIVE_EXTRA_SELECTORS = {
    "test_session_drive.LiveDrivenSmokeTest",
    "test_streaming.LiveOllamaStreamingTest",
}

# Selectors pulled INTO core out of a slow module, the same shape LIVE_EXTRA_SELECTORS uses to pull
# a class out of test_session_drive. Plan items 2.1 and 2.6 had every proof inside a SLOW module, so
# "the core lane is green" was zero evidence for either. Promoting the modules wholesale was measured
# and rejected: test_cli_wiring 90.7s, test_op_coverage 53.5s, test_db_backup 41.8s, i.e. +81% on a
# 231s lane. These four selectors carry the proofs and cost 3.4s together (the two parity classes
# 0.001s, the coverage matrix 0.444s, the schema proof 2.919s), so core gains the evidence at +1.5%.
#
# What stays slow, so no claim reads wider than its evidence: the CLI dispatch matrix over every op
# (test_cli_wiring.DispatchTest) and the hermetic op-surface smoke (test_op_coverage's other two
# tests) are subprocess-per-op by construction, and 2.3/2.4/2.4a/2.7's restore, rollback and terminal
# drills are the rest of test_db_backup. Those items must be claimed with `--lane slow` or a named
# selector, never with "core lane green".
CORE_EXTRA_SELECTORS = {
    "test_cli_wiring.ParityTest",
    "test_cli_wiring.RegistryParityTest",
    "test_op_coverage.OpCoverageTest.test_every_alias_op_is_exercised_by_the_suite",
    "test_db_backup.BackupWithoutSchemaAdvancementTest",
}

EXTENSION_MODULES = {
    "extension.test_build_vsix",
}


def root_test_modules() -> set[str]:
    """Return root test modules; nested extension tests remain explicitly owned."""
    return {path.stem for path in TEST_ROOT.glob("test_*.py")}


def lane_modules(name: str) -> tuple[str, ...]:
    """Resolve a lane to sorted unittest module selectors."""
    configured = {
        "core": CORE_MODULES,
        "platform": PLATFORM_MODULES,
        "slow": SLOW_MODULES,
        "live": LIVE_MODULES,
        "extension": EXTENSION_MODULES,
    }
    selected = configured[name]
    if name == "live":
        selected = selected | LIVE_EXTRA_SELECTORS
    if name == "core":
        selected = selected | CORE_EXTRA_SELECTORS
    return tuple(sorted(selected))


def _undeclared_selectors(selectors: set[str]) -> list[str]:
    """``module.Class`` or ``module.Class.method`` selectors whose source no longer declares them."""
    absent = []
    for selector in sorted(selectors):
        module, _, rest = selector.partition(".")
        source = TEST_ROOT / f"{module}.py"
        text = source.read_text(encoding="utf-8") if source.is_file() else ""
        class_name, _, method = rest.partition(".")
        declared = bool(text) and f"class {class_name}(" in text
        if declared and method:
            declared = f"def {method}(" in text
        if not declared:
            absent.append(selector)
    return absent


def validate_manifest() -> None:
    """Fail if root ownership is missing, overlapping, or references a missing module."""
    explicit = {
        "core": CORE_MODULES,
        "platform": PLATFORM_MODULES,
        "slow": SLOW_MODULES,
        "live": LIVE_MODULES,
        "extension": EXTENSION_MODULES & root_test_modules(),
    }
    names = tuple(explicit)
    for index, left in enumerate(names):
        for right in names[index + 1:]:
            overlap = explicit[left] & explicit[right]
            if overlap:
                raise RuntimeError(f"test lane overlap {left}/{right}: {sorted(overlap)}")
    configured_root = set().union(*explicit.values())
    missing = root_test_modules() - configured_root
    if missing:
        raise RuntimeError(f"test lane modules are unclassified: {sorted(missing)}")
    unknown = configured_root - root_test_modules()
    if unknown:
        raise RuntimeError(f"test lane modules do not exist: {sorted(unknown)}")
    nested_missing = [
        selector for selector in EXTENSION_MODULES
        if selector not in root_test_modules() and not (TEST_ROOT / Path(*selector.split(".")).with_suffix(".py")).is_file()
    ]
    if nested_missing:
        raise RuntimeError(f"nested test lane modules do not exist: {nested_missing}")
    for lane, selectors in (("live", LIVE_EXTRA_SELECTORS), ("core", CORE_EXTRA_SELECTORS)):
        absent = _undeclared_selectors(selectors)
        if absent:
            raise RuntimeError(f"{lane} test selectors do not exist: {absent}")


validate_manifest()
