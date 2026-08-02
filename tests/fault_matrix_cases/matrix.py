"""The consolidated fault-injection matrix as data, resolvable against the tests that carry it.

CLAUDE's plan carried a cross-cutting view CODEX lacked -- a single table answering "which crash
boundaries are covered overall" -- and memo P-06b adopted it, with the D-01/D-02/D-03 rulings adding
rows (restore asymmetry, torn promotion, drift window, payload bound). This module is that table.

It is data rather than prose because a coverage map that merely *lists* boundaries rots the first
time a test is renamed, and reads as reassurance while proving nothing. Every claim here resolves:
each ``covers`` selector must name a class and method that exist and that a lane actually runs; each
``gaps`` selector must name a test that exists and that no lane reaches, so an honest gap stays a
live record rather than a comment; each ``elsewhere`` path must exist on disk. ``binding.py`` makes
those resolutions assertions, in both directions -- a crash-seam consumer added later without a row
here fails.

Resolution is static (``ast``) rather than by import: the matrix must be readable without importing
seventy lane modules, and a sibling module that is temporarily broken must not turn this contract
red for a reason that has nothing to do with coverage.

Render the human-readable view with ``python -m tests.fault_matrix_cases.matrix``. It is generated
from the same rows the assertions check, so the table and the contract cannot drift apart.
"""

from __future__ import annotations

import ast
from dataclasses import dataclass
from pathlib import Path

from tests import lane_manifest

TESTS_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = TESTS_ROOT.parent

SEAM_MODULE = "tests._crash_seams"

PACKAGE = "tests.fault_matrix_cases"

# This module names the seam in source in order to scan for it, and ``binding`` imports this module.
# Neither consumes a seam, so the sweep skips the package. That exemption would otherwise be a hole
# -- anything dropped in here could reach the seams without owing a row -- so the package's own
# contents are declared and asserted instead: a module that appears here and is not in this tuple
# fails, which is also how a duplicated second matrix would announce itself.
PACKAGE_MODULES: tuple[str, ...] = ("matrix", "binding")

LANE_OF_MODULE = {
    module: lane
    for lane, modules in (
        ("core", lane_manifest.CORE_MODULES),
        ("platform", lane_manifest.PLATFORM_MODULES),
        ("slow", lane_manifest.SLOW_MODULES),
        ("live", lane_manifest.LIVE_MODULES),
    )
    for module in modules
}


@dataclass(frozen=True)
class Row:
    """One fault-injection area: what is injected, what must hold, and what proves it."""

    area: str
    origin: str
    injected: str
    proof: str
    covers: tuple[str, ...] = ()
    gaps: tuple[str, ...] = ()
    elsewhere: tuple[str, ...] = ()
    note: str = ""


@dataclass(frozen=True)
class Mount:
    """Where a declared test is actually collected from, and therefore which lane runs it."""

    lane: str
    module: str
    shape: str


# ``origin`` values. CLAUDE's own table is the base; the three rulings extend it; and the tree is
# allowed to grow boundaries the memo never anticipated, which is what the reverse sweep is for.
CLAUDE_11 = "CLAUDE 11"  # section 11 of Claude_Fix_Everything_Plan.md; ASCII so render() is console-safe
D01, D02, D03 = "D-01", "D-02", "D-03"
POST_MEMO = "post-memo"
ORIGINS = (CLAUDE_11, D01, D02, D03, POST_MEMO)

MATRIX: tuple[Row, ...] = (
    Row(
        area="Integrity partition",
        origin=CLAUDE_11,
        injected="Q11-only, Q12-only, model-only and provider-only faults; a corrupt control database; an explicit recheck",
        proof="unrelated domains stay usable; only the affected operations fail closed, each naming its invariant",
        covers=(
            "tests.integrity_cases.domain_map:IntegrityDomainMapPart",
            "tests.integrity_cases.startup_safe:StartupSafeScanPart",
            "tests.integrity_recheck_cases.recheck_modes:IntegrityRecheckPart",
            "tests.readiness_cases.consumer_map:ModelIOConsumerMapPart",
        ),
    ),
    Row(
        area="Wire ids",
        origin=CLAUDE_11,
        injected="every engine, every alias, an unknown adapter",
        proof="only public ids reach a serialized payload; wire order is not registry order",
        covers=(
            "tests.test_orchestration_modes:EnginePublicOrderTest.test_public_engine_order_is_wire_order_not_registry_order",
            "tests.test_connection_service:ConnectionServiceTest.test_bright_route_serializes_the_real_wire_shape",
        ),
    ),
    Row(
        area="Active profiles",
        origin=CLAUDE_11,
        injected="an active pair that differs from the default for the embedding scope, the reranker scope, and both at once",
        proof="promotion moves both scopes in one transaction; a short scope is refused; a failed smoke restores the previous pair",
        covers=(
            "tests.vector_atomicity_cases.converted_writes:ConvertedShardWriteTest.test_promotion_activates_both_scopes_and_prunes_the_previous_pair",
            "tests.vector_atomicity_cases.converted_writes:ConvertedShardWriteTest.test_complete_active_update_denies_when_one_scope_is_short",
            "tests.vector_atomicity_cases.converted_writes:ConvertedShardWriteTest.test_failed_smoke_restores_the_previous_pair_in_one_transaction",
        ),
        note="the write side is bound; CLAUDE's read-side leg -- search opening the active snapshots and reporting their revisions -- is not bound here",
    ),
    Row(
        area="Extension projection",
        origin=CLAUDE_11,
        injected="1..N panels, unchanged polls, bursts, backoff, disposal, trust revocation",
        proof="one single-flight read; no subprocess on unchanged state; full cancellation; no spawn in an untrusted workspace",
        covers=(
            "tests.status_projection_cases.projection:StatusProjectionWiringTest",
            "tests.status_projection_cases.projection:StatusProjectionNoStartTest",
        ),
        elsewhere=(
            "tests/extension/healthProjection.test.ts",
            "tests/extension/workspaceTrust.test.ts",
        ),
        note="the panel-count, burst and disposal legs are TypeScript in the owner-run extension lane; only their files are bound from here",
    ),
    Row(
        area="Child environment",
        origin=CLAUDE_11,
        injected="exact keys, classifier-only names, casing, OAuth and proxy credentials, per-provider selection, a funnel spawn",
        proof="only the selected credential and the allowlisted ambient environment reach a child",
        covers=(
            "tests.test_security_hardening:ChildEnvironmentClassifierTest",
            "tests.test_security_hardening:CrossProviderCredentialAbsenceTest",
            "tests.test_security_hardening:FunnelChildEnvironmentTest",
        ),
    ),
    Row(
        area="Q11 to Q12 handoff",
        origin=CLAUDE_11,
        injected="a crash before and after the control commit, inside the funnel transaction, and before the watermark update; a rerun of the sweep",
        proof="no lost invalidation; replay is idempotent; every leg converges on the next sweep",
        covers=(
            "tests.reconcile_derived_cases.sweep:ReconcileDerivedCrashSeamTest",
            "tests.reconcile_derived_cases.sweep:ReconcileDerivedLegsTest",
            "tests.reconcile_derived_cases.sweep:ReconcileDerivedBoundTest",
            "tests.reconcile_derived_cases.sweep:ReconcileDerivedAuditPart",
        ),
    ),
    Row(
        area="Vector transaction",
        origin=CLAUDE_11,
        injected="a killed statement at each write boundary; a moved build lease; a rolled-back line batch",
        proof="all or nothing; a rollback removes exactly its own rows; no derived count drifts",
        covers=(
            "tests.vector_atomicity_cases.shard_write_atomicity:ShardWriteAtomicityDrills",
            "tests.vector_atomicity_cases.converted_writes:ConvertedShardWriteTest.test_commit_line_batch_rollback_removes_exactly_its_own_rows",
            "tests.vector_atomicity_cases.converted_writes:ConvertedShardWriteTest.test_commit_file_vector_denies_on_a_moved_build_lease",
        ),
    ),
    Row(
        area="Funnel ownership",
        origin=CLAUDE_11,
        injected="a stale identity naming a live pid, a reused pid, a wrong nonce or corpus, a successor start",
        proof="exactly one owner; no unrelated process is killed; the successor survives",
        covers=(
            "tests.test_loopback_transport:FunnelLifetimeLockTest.test_a_stale_identity_naming_a_live_pid_no_longer_blocks_a_successor",
            "tests.test_loopback_transport:FunnelAuthenticatedIdentityTest.test_ping_binds_protocol_corpus_pid_and_nonce",
            "tests.test_loopback_transport:LegacyResetFunnelOwnershipTest.test_wait_for_shutdown_returns_once_the_identity_file_is_gone_despite_a_reused_pid",
        ),
    ),
    Row(
        area="No-start status",
        origin=CLAUDE_11,
        injected="absent, stopped, starting, stale, idle and live shard states read through the status path",
        proof="a read never starts and never prolongs a funnel",
        covers=(
            "tests.no_start_status_cases.routing:NoStartStatusRoutingTest",
            "tests.no_start_status_cases.routing:ProjectedStatusPayloadTest",
            "tests.status_projection_cases.projection:StatusProjectionNoStartTest",
        ),
    ),
    Row(
        area="K3 backup and K4 restore",
        origin=CLAUDE_11,
        injected="behind schema, live shard, omitted shard, path escape, tampered hash, newer or older schema, interrupted staging and swap, sidecars, a failed rescue",
        proof="a consistent snapshot without advancement; a deterministic plan hash; control restore independent of shards; evidence preserved on terminal failure",
        covers=(
            "tests.recovery_drill_cases.schema_and_source:SchemaAndSourceDrills",
            "tests.recovery_drill_cases.shards_and_process:ShardAndProcessDrills",
            "tests.recovery_drill_cases.interruption_and_rollback:InterruptionAndRollbackDrills",
            "tests.db_backup_cases.restore_apply_cases:RestoreApplyInterruptionCases",
            "tests.db_recovery.plan_determinism:RestorePlanDeterminismPart",
            "tests.db_recovery.path_refusal:RestorePlanPathRefusalPart",
            "tests.db_recovery.hash_and_schema_refusal:RestorePlanHashAndSchemaRefusalPart",
        ),
        note="the thirteen-case R-04 matrix is owner-run per D-07; the deterministic half of it sits in core through tests.db_recovery",
    ),
    Row(
        area="Control durability",
        origin=CLAUDE_11,
        injected="an acknowledged commit followed by a statement-boundary kill, under synchronous=FULL on the control connection",
        proof="the acknowledged write survives a killed process and the interrupted one never landed",
        covers=(
            "tests.test_schema:ControlDurabilityDrillTest.test_acknowledged_commit_survives_an_interrupted_follow_up_write",
            "tests.test_schema:ControlDurabilityPolicyTest",
        ),
        note="the drill revokes a process, not an fsync; power loss stays outside what any in-process fixture can prove",
    ),
    Row(
        area="Session receipts",
        origin=CLAUDE_11,
        injected="first, exact replay, changed hash, concurrent duplicate, restart, transport loss after acceptance, terminal replay, stale claim; and a statement-boundary kill between the vendor child opening and the claim committing",
        proof="exactly one authoritative effect; recovery is deterministic; no receipt or intent row carries request or reply content; a crash inside the two-phase window leaves an intent a retry is refused against",
        covers=(
            "tests.session_receipt_cases.replay_matrix:ReceiptC7ProjectionPart",
            "tests.session_receipt_cases.replay_matrix:ReceiptManifestGatePart",
            "tests.session_receipt_cases.replay_matrix:ReceiptReplayMatrixTest",
            "tests.session_receipt_cases.replay_matrix:ReceiptSingleTransactionTest",
            "tests.session_receipt_cases.replay_matrix:ReceiptContentTest",
            "tests.session_receipt_cases.replay_matrix:ReceiptOrderingTest",
            "tests.session_receipt_cases.two_phase_intent:RequestIntentCrashTest",
            "tests.session_receipt_cases.two_phase_intent:RequestIntentReconcileTest",
            "tests.session_receipt_cases.two_phase_intent:RequestIntentContentTest",
            "tests.session_receipt_cases.two_phase_intent:RequestIntentOrderingTest",
        ),
        note="the eight-case replay matrix and the content rule were written but bound by no lane module, so no lane ran them; tests/test_session_reads.py collects all four classes since task 7.3's gap closure, and the two-phase intent classes since its ordering gap closure",
    ),
    Row(
        area="Codex containment",
        origin=CLAUDE_11,
        injected="an unready sandbox, a missing hook, a pre-denial, valid and missing post evidence, a hash or policy mismatch",
        proof="fail-closed entry; truthful capability reporting; the next mutation is blocked until recovery",
        covers=(
            "tests.codex_containment_cases.measured_capability:CodexContainmentTestPart1",
            "tests.codex_containment_cases.post_attestation:CodexPostAttestationTestPart1",
            "tests.codex_containment_cases.recovery_required:CodexRecoveryRequiredTestPart1",
        ),
    ),
    Row(
        area="Restore asymmetry",
        origin=D01,
        injected="a control database restored older than the shard it points at, then a sweep",
        proof="convergence without replaying a deletion the restored control plane no longer knows about",
        covers=(
            "tests.reconcile_derived_cases.sweep:ReconcileDerivedCrashSeamTest.test_a_control_restored_older_than_its_shard_converges_without_a_stale_replay",
        ),
        note="the window a durable outbox would have owned; D-01 rejected the outbox precisely because this window falsifies it",
    ),
    Row(
        area="Drift window",
        origin=D01,
        injected="a shard behind, level with, ahead of, and unread by the control revision while search keeps serving",
        proof="the lag is disclosed as signed metadata and one warning row; it never becomes a denial and costs the funnel no round trip",
        covers=(
            "tests.watermark_lag_cases.status_lag:WatermarkLagStatusTest",
            "tests.watermark_lag_cases.status_lag:WatermarkLagBellRowTest",
            "tests.watermark_lag_cases.status_lag:WatermarkLagFunnelCostTest",
            "tests.watermark_lag_cases.status_lag:MaintenancePendingDenialAbsenceTest",
        ),
    ),
    Row(
        area="Torn promotion",
        origin=D02,
        injected="a kill mid-promotion, mid-file-vector commit, and mid-inventory rollback",
        proof="no torn active scope pair and no committed-count drift survives the kill",
        covers=(
            "tests.vector_atomicity_cases.shard_write_atomicity:ShardWriteAtomicityDrills.test_kill_mid_promotion_leaves_no_torn_active_scope_pair",
            "tests.vector_atomicity_cases.shard_write_atomicity:ShardWriteAtomicityDrills.test_kill_mid_file_vector_commit_leaves_no_committed_count_drift",
            "tests.vector_atomicity_cases.shard_write_atomicity:ShardWriteAtomicityDrills.test_kill_mid_inventory_rollback_leaves_no_committed_count_drift",
        ),
    ),
    Row(
        area="Payload bound",
        origin=D02,
        injected="an unbounded shard-id enumeration over a corpus too large for one frame, and the paged form of the same read",
        proof="the unbounded form is refused rather than short-read; the paged form completes and enumerates every id",
        covers=(
            "tests.paged_enumeration_cases.frame_bound:IdFrameBoundTest",
            "tests.paged_enumeration_cases.frame_bound:PagedShardEnumerationTest",
            "tests.typed_read_cases.enumeration_bound:GenerationPagedEnumerationTest",
        ),
    ),
    Row(
        area="Schema difference",
        origin=D03,
        injected="a declared object the database lacks, an object the engine did not declare, and a declared object of divergent shape",
        proof="additive differences apply and restamp in one K1; unexpected objects report and deny nothing; only divergent shape fails closed, and K3 still succeeds there",
        covers=("tests.schema_difference_cases.classification:SchemaDifferencePart",),
        note="assigned to D-03 by inference: the memo names four added rows across three rulings, and P-05(c) anchors the drift window to D-01, leaving this plan delta as D-03's own",
    ),
    Row(
        area="Shard cutover",
        origin=POST_MEMO,
        injected="an interruption before the retire rename, before the install rename, and after it; a failed reopen; a failed replacement; retired residue beside a present and an absent shard",
        proof="one usable owner survives every interruption; residue is restored, removed, or reported, never guessed at",
        covers=(
            "tests.swap_hardening_cases.cutover_faults:SwapCutoverInterruptionTest",
            "tests.swap_hardening_cases.cutover_faults:SwapReopenFailureTest",
            "tests.swap_hardening_cases.cutover_faults:SwapReplacementFailureTest",
            "tests.swap_hardening_cases.cutover_faults:RetiredResidueSweepTest",
            "tests.swap_hardening_cases.cutover_faults:SweepRunsBeforeTheShardIsOpenedTest",
        ),
        note="found by this matrix's own reverse sweep rather than by the memo: task 6.4 landed this crash-seam consumer while task 9.1 was running, and the sweep refused to stay silent about it",
    ),
    Row(
        area="Seam fidelity",
        origin=POST_MEMO,
        injected="each named boundary of tests/_crash_seams.py, reached and missed, in and out of scope",
        proof="a boundary trips deterministically where it is named, is counted rather than timed, and records whether it was reached at all",
        covers=("tests.test_fixture_isolation:CrashSeamTest",),
        note="the matrix's own floor: every row above is only as good as the seam that injects its fault",
    ),
)

# Crash-seam consumers that carry no test of their own and therefore own no row. Membership is
# asserted, not assumed: a module here must still consume a seam and must declare no test method.
SEAM_SUPPORT: tuple[str, ...] = ("tests.vector_atomicity_cases.support",)


# --- static resolution ------------------------------------------------------------------------

_TREES: dict[str, ast.Module | None] = {}


def module_path(dotted: str) -> Path:
    """Map a ``tests.`` dotted module to its file."""
    parts = dotted.split(".")
    if parts[0] != "tests":
        raise ValueError(f"only tests modules resolve here: {dotted!r}")
    return TESTS_ROOT.joinpath(*parts[1:]).with_suffix(".py")


def tree(dotted: str) -> ast.Module | None:
    """Parse a tests module once, or ``None`` when there is no such file."""
    if dotted not in _TREES:
        path = module_path(dotted)
        _TREES[dotted] = (
            ast.parse(path.read_text(encoding="utf-8"), filename=str(path)) if path.is_file() else None
        )
    return _TREES[dotted]


def parse_selector(selector: str) -> tuple[str, str, str | None]:
    """Split ``module:Class`` or ``module:Class.method`` into its three parts."""
    module, _, qualified = selector.partition(":")
    if not module or not qualified:
        raise ValueError(f"malformed selector {selector!r}: expected 'module:Class[.method]'")
    class_name, _, method = qualified.partition(".")
    return module, class_name, method or None


def class_node(dotted: str, name: str) -> ast.ClassDef | None:
    """Find a top-level class by name."""
    parsed = tree(dotted)
    if parsed is None:
        return None
    for node in parsed.body:
        if isinstance(node, ast.ClassDef) and node.name == name:
            return node
    return None


def method_names(node: ast.ClassDef) -> set[str]:
    """Return the test methods a class declares itself."""
    return {
        child.name
        for child in node.body
        if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)) and child.name.startswith("test")
    }


def _base_name(node: ast.expr) -> str | None:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return node.attr
    return None


def module_level_imports(dotted: str) -> dict[str, tuple[str, str]]:
    """Map each module-level name imported from another ``tests`` module to its origin."""
    parsed = tree(dotted)
    bindings: dict[str, tuple[str, str]] = {}
    if parsed is None:
        return bindings
    for node in parsed.body:
        if isinstance(node, ast.ImportFrom) and node.level == 0 and (node.module or "").startswith("tests"):
            for alias in node.names:
                bindings[alias.asname or alias.name] = (node.module or "", alias.name)
    return bindings


def module_aliases(dotted: str) -> dict[str, str]:
    """Map imported local module aliases to their exact ``tests`` module."""
    parsed = tree(dotted)
    bindings: dict[str, str] = {}
    if parsed is None:
        return bindings
    for node in parsed.body:
        if isinstance(node, ast.ImportFrom) and node.level == 0 and (node.module or "").startswith("tests"):
            for alias in node.names:
                candidate = f"{node.module}.{alias.name}"
                if tree(candidate) is not None:
                    bindings[alias.asname or alias.name] = candidate
        elif isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name.startswith("tests.") and alias.asname and tree(alias.name) is not None:
                    bindings[alias.asname] = alias.name
    return bindings


def _base_reference(dotted: str, base: ast.expr) -> tuple[str, str] | None:
    """Resolve one local or imported class base without importing test modules."""
    if isinstance(base, ast.Name):
        if class_node(dotted, base.id) is not None:
            return dotted, base.id
        origin = module_level_imports(dotted).get(base.id)
        if origin is not None and class_node(*origin) is not None:
            return origin
    if isinstance(base, ast.Attribute) and isinstance(base.value, ast.Name):
        origin_module = module_aliases(dotted).get(base.value.id)
        if origin_module is not None and class_node(origin_module, base.attr) is not None:
            return origin_module, base.attr
    return None


def is_test_case(dotted: str, name: str, seen: frozenset[str] = frozenset()) -> bool:
    """Report whether a class is a ``unittest.TestCase``, following bases across tests modules."""
    key = f"{dotted}:{name}"
    if key in seen:
        return False
    seen = seen | {key}
    node = class_node(dotted, name)
    if node is None:
        return False
    for base in node.bases:
        spelled = _base_name(base)
        if spelled == "TestCase":
            return True
        origin = _base_reference(dotted, base)
        if origin is not None and is_test_case(origin[0], origin[1], seen):
            return True
    return False


def inherits_from(
    dotted: str,
    name: str,
    target_dotted: str,
    target_name: str,
    seen: frozenset[str] = frozenset(),
) -> bool:
    """Report whether one statically declared class derives from another."""
    key = f"{dotted}:{name}"
    target = f"{target_dotted}:{target_name}"
    if key == target:
        return True
    if key in seen:
        return False
    node = class_node(dotted, name)
    if node is None:
        return False
    seen = seen | {key}
    return any(
        origin is not None
        and inherits_from(origin[0], origin[1], target_dotted, target_name, seen)
        for origin in (_base_reference(dotted, base) for base in node.bases)
    )


def root_lane_modules() -> tuple[str, ...]:
    """Dotted names of the root test modules a lane owns, in manifest order."""
    return tuple(
        f"tests.{stem}" for stem in sorted(LANE_OF_MODULE) if (TESTS_ROOT / f"{stem}.py").is_file()
    )


def mounts(selector: str) -> tuple[Mount, ...]:
    """Return every lane-owned root module that actually collects the selector's class.

    Two shapes exist in this repository and both make the class run: a lane module imports a
    ``TestCase`` subclass into its own namespace, where ``unittest`` collects it; or it composes a
    mixin as a base of a case it declares. A class reachable by neither is written but never run.
    """
    dotted, class_name, _ = parse_selector(selector)
    found: list[Mount] = []
    stem = dotted.split(".", 1)[1] if dotted.count(".") == 1 else ""
    if stem and stem in LANE_OF_MODULE:
        if is_test_case(dotted, class_name):
            found.append(Mount(LANE_OF_MODULE[stem], dotted, "declared"))
        return tuple(found)
    for lane_module in root_lane_modules():
        bound = [
            local
            for local, origin in module_level_imports(lane_module).items()
            if origin == (dotted, class_name)
        ]
        lane = LANE_OF_MODULE[lane_module.split(".", 1)[1]]
        if bound and is_test_case(dotted, class_name):
            found.append(Mount(lane, lane_module, "imported"))
            continue
        parsed = tree(lane_module)
        composed = [
            node.name
            for node in (parsed.body if parsed else [])
            if isinstance(node, ast.ClassDef)
            and is_test_case(lane_module, node.name)
            and inherits_from(lane_module, node.name, dotted, class_name)
        ]
        if composed:
            found.append(Mount(lane, lane_module, f"composed into {composed[0]}"))
    return tuple(found)


def crash_seam_consumers() -> dict[str, str]:
    """Every tests module that reaches ``tests/_crash_seams.py``, and how it reaches it.

    Both routes count. ``import`` is an ordinary import at any depth. ``embedded`` is an import
    inside a string literal -- this repository runs several drills as subprocess scripts held in
    module constants (``tests/test_schema.py:720``), and a scan that saw only real imports would
    miss them exactly as an earlier grep-based proof in this plan was missed.
    """
    consumers: dict[str, str] = {}
    for path in sorted(TESTS_ROOT.rglob("*.py")):
        if "__pycache__" in path.parts:
            continue
        dotted = "tests." + ".".join(path.relative_to(TESTS_ROOT).with_suffix("").parts)
        if dotted == SEAM_MODULE or dotted.startswith(PACKAGE):
            continue
        parsed = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        kind = ""
        for node in ast.walk(parsed):
            if isinstance(node, ast.ImportFrom) and node.module == SEAM_MODULE:
                kind = "import"
            elif isinstance(node, ast.Import) and any(alias.name == SEAM_MODULE for alias in node.names):
                kind = "import"
            elif not kind and isinstance(node, ast.Constant) and isinstance(node.value, str):
                if SEAM_MODULE in node.value:
                    kind = "embedded"
        if kind:
            consumers[dotted] = kind
    return consumers


def package_modules_on_disk() -> tuple[str, ...]:
    """Every module beside this one, which the seam sweep skips and must therefore account for."""
    return tuple(
        sorted(
            path.stem
            for path in Path(__file__).resolve().parent.glob("*.py")
            if path.stem != "__init__"
        )
    )


def cited_modules() -> set[str]:
    """Every tests module a row names, whether as coverage or as a declared gap."""
    return {
        parse_selector(selector)[0]
        for row in MATRIX
        for selector in row.covers + row.gaps
    }


# --- rendered view ------------------------------------------------------------------------------


def _lanes_for(row: Row) -> str:
    lanes = sorted({mount.lane for selector in row.covers for mount in mounts(selector)})
    return ", ".join(lanes) if lanes else "-"


def render() -> str:
    """Render the matrix as markdown, generated from the rows the assertions check."""
    lines = [
        "# Consolidated fault-injection matrix",
        "",
        "Generated from `tests/fault_matrix_cases/matrix.py`. Do not hand-edit; edit the rows.",
        "",
        "| Area | Origin | Injected | Proof | Lane | Bound | Gaps |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for row in MATRIX:
        lines.append(
            f"| {row.area} | {row.origin} | {row.injected} | {row.proof} | {_lanes_for(row)} "
            f"| {len(row.covers) + len(row.elsewhere)} | {len(row.gaps)} |"
        )
    gaps = [(row, selector) for row in MATRIX for selector in row.gaps]
    lines += ["", f"{len(MATRIX)} boundaries; "
              f"{sum(len(row.covers) for row in MATRIX)} bound selectors; {len(gaps)} declared gaps."]
    if gaps:
        lines += ["", "## Declared gaps -- written but reached by no lane", ""]
        lines += [f"- `{selector}` ({row.area}) -- {row.note}" for row, selector in gaps]
    notes = [row for row in MATRIX if row.note and not row.gaps]
    if notes:
        lines += ["", "## Row notes", ""]
        lines += [f"- **{row.area}** -- {row.note}" for row in notes]
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    print(render())
