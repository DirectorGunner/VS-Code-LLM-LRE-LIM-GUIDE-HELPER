"""Descriptor registry and four-domain partition for the versioned ``IntegrityReport``.

The K1 aggregate answers "is anything wrong anywhere". No consumer wants that question: the boot
model-I/O gate wants "may I write model and provider rows", the Bell wants "is derived vector data
trustworthy", and a manifest restamp wants "is the record plane sound". Under ARC-051 the derived
vector plane is rebuildable, so a dirty shard must not dark the provider plane, and under ARC-053 it
is not even in the same database. This module carries the mapping that lets each consumer ask its
own question: every named invariant and every ``REFERENCES`` pair is declared once, with a stable id,
one of the four domains, a severity, and the scan modes that evaluate it.

Four buckets, not per-invariant ``affects`` sets: every consumer of the retired ``_model_io_ready``
flag depended on exactly one thing (model and provider writes), so per-invariant dependency closures
would express distinctions no consumer can use.

The registry is declared EXHAUSTIVELY rather than by rule with exceptions. A rule with a default
bucket is precisely the failure this exists to prevent: a new ``provider_io_*`` reference pair would
land in ``record_reads`` and silently stop gating the provider plane. Everything unmapped is reported
in the report's ``unmapped`` list and attributed to no domain, and the contract test in
``tests/integrity_cases/domain_map.py`` fails when source grows an invariant, a reference pair, or a
gate site that nobody declared.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Iterable, Mapping, NamedTuple, Sequence

from ..code_line_audit_schema import CODE_AUDIT_REFERENCES

REPORT_VERSION = 1

# Four consumer-facing planes. `record_reads` is the general control-record graph;
# `model_provider_writes` is the D15 model/provider exchange store that gates provider use;
# `q11_inventory` is the control-side code-audit inventory and its reranker configuration;
# `derived_vectors` is the rebuildable Q12 shard plane (ARC-051/ARC-053).
DOMAINS = ("record_reads", "model_provider_writes", "q11_inventory", "derived_vectors")

# The RECORD plane: the domains the stored manifest hash actually describes. `schema_manifest()`
# hashes the control database's DDL text and its ordered table list (`db_schema.py:104-171`), and
# every table in that list -- `CODE_AUDIT_TABLES` and `code_vector_reranker_profiles` included --
# lives in `kaizen.db`. No shard object is in the hash. `derived_vectors` is outside it on both
# counts: rebuildable (ARC-051) and not even the same database (ARC-053).
RECORD_PLANE_DOMAINS = ("record_reads", "model_provider_writes", "q11_inventory")

# `startup-safe` validates only what the daemon needs to accept loopback and write records, and never
# opens or starts a corpus funnel. `operator-full` is the K1 operator sweep and may reach the shard.
SCAN_MODES = ("startup-safe", "operator-full")

SEVERITIES = ("error", "warning")

# `not_evaluated` is a statement about the OBSERVATION; `degraded` is a claim about the DATA and is
# reserved for a shard that was actually scanned and actually violated (D-05). Funnel unavailability
# keeps travelling on its own `vector-funnel-unavailable` warning, which is a true claim about the
# funnel; carrying it here instead would hold the notification badge lit in the steady state.
DERIVED_VECTOR_STATES = (
    "ready", "degraded", "absent", "quarantined", "rebuild_required", "not_evaluated",
)

# The absent-shard placeholder `scan_code_vector_shard_invariants` returns on a fresh workspace. It
# is a real emitted invariant name and therefore needs a descriptor like any other.
SHARD_PLACEHOLDER_INVARIANT = "code_vector_shard"

# Modules whose scanner results feed the report. Declared here so the contract test's static sweep
# has a closed input set: adding a scanner module is a deliberate registry edit.
SCANNER_MODULES = (
    "kaizen_components/agent_run_state/lifecycle.py",
    "kaizen_components/code_vectors/integrity.py",
    "kaizen_components/database_lifecycle/queries_and_integrity.py",
    "kaizen_components/orchestration/model_io_protocol.py",
    "kaizen_components/orchestration/provider_io_persistence/invariants.py",
)


class InvariantDescriptor(NamedTuple):
    """Stable identity and classification of one named invariant.

    ``id`` is a declared literal, not a slug derived from ``invariant``: a consumer that keys on the
    id survives a rename of the scanner's display name, and the rename still has to pass through this
    table.
    """

    id: str
    invariant: str
    domain: str
    severity: str
    modes: tuple[str, ...]


_BOTH_MODES = ("startup-safe", "operator-full")
_OPERATOR_ONLY = ("operator-full",)

INVARIANT_DESCRIPTORS: tuple[InvariantDescriptor, ...] = (
    InvariantDescriptor(
        "record.parent_completed_with_live_children", "parent_completed_with_live_children",
        "record_reads", "error", _BOTH_MODES,
    ),
    InvariantDescriptor(
        "mpw.model_io_integrity", "model_io_integrity",
        "model_provider_writes", "error", _BOTH_MODES,
    ),
    InvariantDescriptor(
        "mpw.provider_io_exact_append_only", "provider_io_exact_append_only",
        "model_provider_writes", "error", _BOTH_MODES,
    ),
    InvariantDescriptor(
        "q11.verification_code_singletons", "verification_code_singletons",
        "q11_inventory", "error", _BOTH_MODES,
    ),
    InvariantDescriptor(
        "q11.verification_code_directory_graph", "verification_code_directory_graph",
        "q11_inventory", "error", _BOTH_MODES,
    ),
    InvariantDescriptor(
        "q11.verification_code_file_line_metrics", "verification_code_file_line_metrics",
        "q11_inventory", "error", _BOTH_MODES,
    ),
    # Control-database table despite the vector-shaped name: the reranker profile rows live in
    # kaizen.db and are read on the control connection, so this is inventory, not derived state.
    InvariantDescriptor(
        "q11.code_vector_reranker_profiles", "code_vector_reranker_profiles",
        "q11_inventory", "error", _BOTH_MODES,
    ),
    InvariantDescriptor(
        "vec.code_vector_shard", SHARD_PLACEHOLDER_INVARIANT,
        "derived_vectors", "error", _OPERATOR_ONLY,
    ),
    InvariantDescriptor(
        "vec.code_vector_blank_absence", "code_vector_blank_absence",
        "derived_vectors", "error", _OPERATOR_ONLY,
    ),
    InvariantDescriptor(
        "vec.code_vector_native_shape", "code_vector_native_shape",
        "derived_vectors", "error", _OPERATOR_ONLY,
    ),
    InvariantDescriptor(
        "vec.code_vector_file_status", "code_vector_file_status",
        "derived_vectors", "error", _OPERATOR_ONLY,
    ),
    InvariantDescriptor(
        "vec.verification_code_profile_payloads", "verification_code_profile_payloads",
        "derived_vectors", "error", _OPERATOR_ONLY,
    ),
    InvariantDescriptor(
        "vec.verification_code_build_lease", "verification_code_build_lease",
        "derived_vectors", "error", _OPERATOR_ONLY,
    ),
    InvariantDescriptor(
        "vec.verification_code_capacity_arithmetic", "verification_code_capacity_arithmetic",
        "derived_vectors", "error", _OPERATOR_ONLY,
    ),
)

INVARIANT_BY_NAME: dict[str, InvariantDescriptor] = {
    descriptor.invariant: descriptor for descriptor in INVARIANT_DESCRIPTORS
}

# The eight D15 exchange-store pairs. Listed by hand precisely because this is the domain that darks
# the provider plane: a ninth pair must be classified deliberately, not inherited from a prefix rule.
_MODEL_PROVIDER_REFERENCES = (
    ("model_io_entries", "session_id", "agent_sessions", "id"),
    ("model_io_entries", "agent_run_id", "agent_runs", "id"),
    ("model_io_entries", "created_event_id", "agent_events", "id"),
    ("provider_io_entries", "session_id", "agent_sessions", "id"),
    ("provider_io_entries", "agent_run_id", "agent_runs", "id"),
    ("provider_io_entries", "created_event_id", "agent_events", "id"),
    ("provider_io_entries", "projected_event_id", "agent_events", "id"),
    ("provider_io_entries", "supersedes_provider_io_id", "provider_io_entries", "id"),
)

_RECORD_REFERENCES = (
    ("gotcha_revision", "gotcha_id", "gotcha", "id"),
    ("learning_revision", "learning_id", "learning", "id"),
    ("learned_revision", "learned_id", "learned", "id"),
    ("task_revision", "task_id", "tasks", "id"),
    ("plan_revision", "plan_id", "plans", "id"),
    ("private_policy_revision", "policy_id", "private_policy", "id"),
    ("learning", "source_gotcha_id", "gotcha", "id"),
    ("learned", "source_learning_id", "learning", "id"),
    ("evidence_documents", "source_lock_id", "source_locks", "id"),
    ("evidence_blocks", "document_id", "evidence_documents", "id"),
    ("evidence_chunks", "document_id", "evidence_documents", "id"),
    ("evidence_chunks", "source_lock_id", "source_locks", "id"),
    ("eval_runs", "eval_case_id", "eval_cases", "id"),
    ("eval_scores", "trace_event_id", "trace_events", "id"),
    ("eval_scores", "eval_run_id", "eval_runs", "id"),
    ("eval_scores", "verification_id", "verification_events", "id"),
    ("generative_runs", "workflow_artifact_id", "artifacts", "id"),
    ("generative_run_routes", "run_id", "generative_runs", "id"),
    ("agent_events", "agent_run_id", "agent_runs", "id"),
    ("user_instructions", "session_id", "agent_sessions", "id"),
    ("goals", "session_id", "agent_sessions", "id"),
    ("approval_requests", "session_id", "agent_sessions", "id"),
    ("skill_contexts", "sync_id", "skill_context_syncs", "id"),
    ("skill_context_surfaces", "context_id", "skill_contexts", "id"),
    ("skill_context_events", "sync_id", "skill_context_syncs", "id"),
)

# Membership of CODE_AUDIT_REFERENCES IS the Q11 claim -- that list exists to hold the code-audit
# inventory's own links, so restating its five rows here would create two places to disagree.
REFERENCE_DOMAINS: dict[tuple[str, str, str, str], str] = {
    **{pair: "record_reads" for pair in _RECORD_REFERENCES},
    **{pair: "model_provider_writes" for pair in _MODEL_PROVIDER_REFERENCES},
    **{tuple(pair): "q11_inventory" for pair in CODE_AUDIT_REFERENCES},
}

# Operations that gate themselves on one domain's readiness. The key is the gate SITE, not the
# consumer count: `boot_control._initialize_model_io` is one gate whose verdict every provider-write
# consumer then reads.
GATED_OPERATIONS: dict[str, str] = {
    "supervisor.model_io_boot_gate": "model_provider_writes",
}

# Accessor names the contract test greps for when it enumerates gate sites in source.
GATE_ACCESSOR_NAMES = ("integrity_domain",)


def _utc_now() -> str:
    """UTC ISO-8601 stamp, taken here so the report has no import edge into the schema lifecycle."""

    return datetime.now(timezone.utc).isoformat()


def code_vector_shard_present(corpus_id: str = "code-vectors") -> bool:
    """True when the corpus is registered AND its shard file exists. Never contacts a funnel.

    A filesystem stat plus one control-database read: the startup-safe scan needs to tell "there is
    no vector data at all" (``absent``) from "there is data nobody looked at" (``not_evaluated``)
    without the shard open that would spawn a funnel.
    """

    from ..vector_registry import corpus_row, shard_file

    try:
        return bool(shard_file(corpus_row(corpus_id)).exists())
    except Exception:  # noqa: BLE001 -- an unreadable registry is "no shard we can name", not a fault
        return False


def derived_vector_plane(
    results: Sequence[Mapping[str, Any]] | None,
    *,
    present: bool,
    evaluated_at: str | None = None,
) -> dict[str, Any]:
    """State of the derived-vector plane. ``results is None`` means the scan deliberately did not run.

    ``degraded`` is emitted only for a shard that was scanned and violated (D-05). A shard that exists
    but was not looked at is ``not_evaluated`` with ``evaluated_at`` null; no shard at all is
    ``absent``. Neither unevaluated case carries a readiness verdict: ARC-063 bars reporting an
    inferred clean OR degraded state about data that was not read.
    """

    unread = {"state": "not_evaluated", "evaluated": False, "evaluated_at": None}
    # `absent` IS a verdict: the corpus registry and the filesystem answered, and no funnel was
    # needed to hear them. Only a shard that exists and was not opened leaves the plane unread.
    empty = {"state": "absent", "evaluated": True, "evaluated_at": evaluated_at or _utc_now()}
    if results is None:
        return unread if present else empty
    if not results:
        return unread
    if (len(results) == 1
            and str(results[0].get("invariant")) == SHARD_PLACEHOLDER_INVARIANT
            and not int(results[0].get("violations") or 0)):
        return empty
    violations = sum(int(item.get("violations") or 0) for item in results)
    return {
        "state": "degraded" if violations else "ready",
        "evaluated": True,
        "evaluated_at": evaluated_at or _utc_now(),
    }


def _empty_block(domain: str, evaluated_at: str | None) -> dict[str, Any]:
    return {
        "domain": domain,
        "ready": True,
        "evaluated": True,
        "evaluated_at": evaluated_at,
        "checks": 0,
        "violations": 0,
        # ARC-066 requires the report to carry retryability. A counted violation is a stored-data
        # fact, so rescanning re-finds it: the remedy is repair, not retry. Only a domain nobody
        # evaluated is retryable, and it is retryable by rerunning in a mode that can reach it.
        "retryable": False,
        "failures": [],
    }


def partition(
    *,
    relationships: Iterable[Mapping[str, Any]],
    invariants: Iterable[Mapping[str, Any]],
    mode: str,
    derived: Mapping[str, Any] | None = None,
    evaluated_at: str | None = None,
) -> dict[str, Any]:
    """Split one scan's results into the four domain blocks, plus whatever it could not classify.

    Failure entries carry a name and a count and NOTHING else: the model/provider block is forwarded
    into the boot report and the daemon status payload, and a scanner ``sample`` holds row content.
    The samples stay in the report's aggregate ``invariants`` / ``orphaned_relationships`` lists,
    which only the operator's K1 output reads.
    """

    stamp = evaluated_at or _utc_now()
    blocks = {domain: _empty_block(domain, stamp) for domain in DOMAINS}
    unmapped: list[str] = []

    for entry in relationships:
        child = str(entry.get("child"))
        parent = str(entry.get("parent"))
        child_table, _, child_column = child.partition(".")
        parent_table, _, parent_column = parent.partition(".")
        domain = REFERENCE_DOMAINS.get((child_table, child_column, parent_table, parent_column))
        if domain is None:
            unmapped.append(f"reference:{child}->{parent}")
            continue
        orphans = int(entry.get("orphans") or 0)
        block = blocks[domain]
        block["checks"] += 1
        block["violations"] += orphans
        if orphans:
            block["failures"].append({
                "id": f"reference.{child}",
                "invariant": f"orphaned_reference:{child}->{parent}",
                "violations": orphans,
                "severity": "error",
                "retryable": False,
            })

    for item in invariants:
        name = str(item.get("invariant"))
        descriptor = INVARIANT_BY_NAME.get(name)
        if descriptor is None:
            unmapped.append(f"invariant:{name}")
            continue
        violations = int(item.get("violations") or 0)
        block = blocks[descriptor.domain]
        block["checks"] += 1
        block["violations"] += violations
        if violations:
            block["failures"].append({
                "id": descriptor.id,
                "invariant": descriptor.invariant,
                "violations": violations,
                "severity": descriptor.severity,
                "retryable": False,
            })

    for block in blocks.values():
        block["ready"] = not block["violations"]
        block["failures"].sort(key=lambda failure: (-failure["violations"], failure["invariant"]))

    vector_state = dict(derived) if derived is not None else derived_vector_plane(None, present=False)
    evaluated = bool(vector_state.get("evaluated"))
    blocks["derived_vectors"].update({
        "state": vector_state.get("state", "not_evaluated"),
        "evaluated": evaluated,
        "evaluated_at": vector_state.get("evaluated_at"),
        # No verdict at all when nothing was read (ARC-063), and retryable precisely then.
        "ready": blocks["derived_vectors"]["ready"] if evaluated else None,
        "retryable": not evaluated,
    })

    return {
        "report_version": REPORT_VERSION,
        "evaluated_at": stamp,
        "scan_mode": mode,
        "domains": blocks,
        "unmapped": unmapped,
    }


def integrity_domain(report: Mapping[str, Any], operation: str) -> dict[str, Any]:
    """The domain block ``operation`` gates on. Fails closed, loudly, on anything undeclared.

    ``KeyError`` on an operation nobody declared and on a report that carries no such block: a gate
    that cannot find its evidence must raise into its caller's failure branch rather than read a
    missing block as ready.
    """

    domain = GATED_OPERATIONS[operation]
    return dict(report["domains"][domain])


def record_plane(report: Mapping[str, Any]) -> dict[str, Any]:
    """The three ``RECORD_PLANE_DOMAINS`` blocks merged into one verdict, for the manifest restamp.

    Not a ``GATED_OPERATIONS`` entry: that table maps a gate site to ONE domain, and this gate reads
    a plane. Declaring a second single-member table for a single consumer would add a place to
    disagree without adding a fact; ``tests/integrity_cases/restamp_record_plane.py`` instead pins
    the membership by literal, so a fifth domain has to be classified deliberately.

    ``KeyError`` on a report missing a block, for the same reason ``integrity_domain`` raises: a gate
    that cannot find its evidence belongs in its caller's failure branch rather than reading absence
    as ready. An unevaluated block is likewise not ready -- ARC-063 bars inferring a clean state
    about data nobody read, and that bar binds the consumer as much as the reporter.
    """

    blocks = [report["domains"][domain] for domain in RECORD_PLANE_DOMAINS]
    evaluated = all(bool(block.get("evaluated")) for block in blocks)
    failures = [failure for block in blocks for failure in block.get("failures", ())]
    failures.sort(key=lambda failure: (-failure["violations"], failure["invariant"]))
    return {
        "domains": list(RECORD_PLANE_DOMAINS),
        "evaluated": evaluated,
        "ready": evaluated and all(block.get("ready") is True for block in blocks),
        "violations": sum(int(block.get("violations") or 0) for block in blocks),
        "failures": failures,
    }
