"""ARC-065 task 8.3: recovery-required continuation after a post-action attestation mismatch.

Plan `Opus5_Resolutions_for_Ultimate_Fix_Plan.md:827`, third clause: "every injected mismatch blocks the
next mutation while history and recovery evidence stay readable". ARC-065 sentence 3 states the three
obligations verbatim -- "A post-action attestation mismatch MUST record a durable recovery event, mark
the run recovery-required, and block further mutation until owner reconciliation."

Each obligation is proved separately, and the "stay readable" half is proved against the same fault that
does the blocking: containment that destroyed its own evidence would satisfy the block and fail the task.

Hermetic. A real ``WorkspaceWriterLease`` over a temp workspace supplies the durable half (the same
fixture shape ``tests/supervisor_cases/registry_concurrency.py`` uses), ``Supervisor.__new__`` skips
``__init__``, and ``CodexAdapter.__init__`` performs no I/O -- so there is no database, no daemon, no
funnel, no subprocess and no ``codex`` binary anywhere in this module.
"""

from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from typing import Any

from tests._harness import REPO_ROOT

sys.path.insert(0, str(REPO_ROOT))

from kaizen_components.orchestration import policy  # noqa: E402
from kaizen_components.orchestration.adapters import codex as C  # noqa: E402
from kaizen_components.orchestration.supervision import codex_attestation as AL  # noqa: E402
from kaizen_components.orchestration.supervisor import Supervisor  # noqa: E402
from kaizen_components.orchestration.supervisor_core import _SessionPolicyGate  # noqa: E402
from kaizen_components.orchestration.writer_lease import (  # noqa: E402
    WRITER_MARKER_KEY,
    OwnershipRegistry,
    WorkspaceWriterLease,
)
from kaizen_components.schemas.registry import AGENT_EVENT_KIND_MARKERS  # noqa: E402

RECOVERY_CODE = "DENIED_WORKSPACE_RECOVERY_REQUIRED"
CONTAINMENT_CODE = "DENIED_POLICY_GATE_UNAVAILABLE"

# The five detections 8.2 classifies. 8.3's obligation is that EVERY one of them blocks the next
# mutation, so the proof iterates this set rather than sampling it.
INJECTIONS = (
    AL.ATTEST_POLICY_MISMATCH,
    AL.ATTEST_TIMEOUT,
    AL.ATTEST_HASH_MISMATCH,
    AL.ATTEST_PATH_ESCAPE,
    AL.ATTEST_UNEXPECTED_PATH,
)


class _DrivenSession:
    """The live driven-session record the supervisor reads back through ``_get_driven``."""

    def __init__(self, adapter: Any, *, permission_mode: str = "agent",
                 agent_run_id: str = "ar_recover", session_id: str = "as_recover",
                 writer_claim_token: str | None = None) -> None:
        self.adapter = adapter
        self.permission_mode = permission_mode
        self.agent_run_id = agent_run_id
        self.session_id = session_id
        self.writer_claim_token = writer_claim_token


class CodexRecoveryRequiredTestPart1:
    """8.3 exit criterion: every injected attestation mismatch marks the run recovery-required through a
    durable record, blocks the next mutation, and leaves the history and the recovery evidence readable."""

    # --- fixtures -------------------------------------------------------------------------------

    def _tmp(self, prefix: str) -> Path:
        root = Path(tempfile.mkdtemp(prefix=prefix))
        self.addCleanup(shutil.rmtree, root, ignore_errors=True)
        return root

    def _lease(self) -> WorkspaceWriterLease:
        """A REAL writer lease over a temp workspace: the durable half must not be faked."""
        root = self._tmp("codex-recover-")
        runtime = root / "AI" / "work" / "orchestration" / "runtime"
        runtime.mkdir(parents=True, exist_ok=True)
        registry = OwnershipRegistry(runtime / "owned_runs.json", workspace_root=root)
        self.addCleanup(registry.close)
        lease = WorkspaceWriterLease(
            registry, pid=os.getpid(), nonce="n83", clock=lambda: "t1", workspace_root=root,
        )
        self.addCleanup(lease.close)
        self.registry = registry
        self.workspace = root
        return lease

    def _adapter(self) -> C.CodexAdapter:
        return C.CodexAdapter(
            policy.PolicyEngine([], [], []),
            cmd=[sys.executable, "-c", "pass"],
            recorder=lambda _event: None,
            logger=lambda _msg: None,
            lease_path=self._tmp("codex-recover-lease-") / "leases.json",
        )

    def _snapshot(self, workspace: str) -> policy.PolicySnapshot:
        return policy.PolicySnapshot(
            engine="codex",
            permission_mode="agent",
            workspace_root=policy.canonicalize_path(workspace),
            designated_write_roots=(),
            rules=(),
            protected_paths=(),
            vendor_config_paths=(),
            permission_mode_version=1,
            protected_path_version=1,
            profile_hash="a" * 64,
        )

    def _binding(self, workspace: str) -> _SessionPolicyGate:
        return _SessionPolicyGate(
            gate_id="gate-8-3",
            profile_hash="a" * 64,
            agent_run_id="ar_recover",
            session_id="as_recover",
            snapshot=self._snapshot(workspace),
        )

    def _supervisor(self, lease: WorkspaceWriterLease) -> Any:
        sup = Supervisor.__new__(Supervisor)
        sup._session_policy_gates = {}
        sup._policy_gate_by_run = {}
        sup._session_policy_attestations = {}
        sup._session_policy_gates_lock = threading.RLock()
        sup.log = lambda _message: None
        sup._writer_lease = lease
        self.events: list[dict[str, Any]] = []

        def record(agent_run_id, event_kind, marker, **kwargs):
            self.events.append({
                "agent_run_id": agent_run_id, "event_kind": event_kind, "marker": marker, **kwargs,
            })
            return {"status": "OK"}

        sup.funnel_event = record
        return sup

    def _payload(self, path: str, *, tool_use_id: str = "tu-1",
                 event: str = "PostToolUse") -> dict[str, Any]:
        return {
            "hook_event_name": event,
            "tool_name": "Write",
            "tool_input": {"file_path": path, "content": "x"},
            "tool_use_id": tool_use_id,
            "session_id": "as_recover",
            "cwd": None,
        }

    def _bound(self, *, claim: bool = True) -> tuple[Any, _SessionPolicyGate, Any, Any]:
        """One supervisor + gate + adapter + live driven session, with the writer claim held."""
        lease = self._lease()
        sup = self._supervisor(lease)
        binding = self._binding(str(self.workspace))
        sup._session_policy_gates[binding.gate_id] = binding
        sup._policy_gate_by_run[binding.agent_run_id] = binding.gate_id
        adapter = self._adapter()
        token = None
        if claim:
            held, denial = lease.acquire(
                "agent", session_id=binding.session_id, agent_run_id=binding.agent_run_id,
            )
            self.assertIsNone(denial)
            token = held.claim_id
        session = _DrivenSession(adapter, writer_claim_token=token)
        sup._get_driven = lambda _run: session
        return sup, binding, adapter, lease

    def _inject(self, sup: Any, binding: _SessionPolicyGate, code: str) -> dict[str, Any]:
        """Seed the exact pre-state that makes ``classify_attestation`` emit ``code``, then attest."""
        inside = str(self.workspace / "a.txt")
        outside = str(self._tmp("codex-outside-") / "a.txt")
        target = outside if code == AL.ATTEST_PATH_ESCAPE else inside
        payload = self._payload(target)
        from kaizen_components.orchestration.supervision.adapter_lifecycle import attestation_targets

        observed = attestation_targets(payload)
        if code != AL.ATTEST_POLICY_MISMATCH:
            state = sup._attestation_state(binding.gate_id)
            state["pending"]["tu-1"] = {
                "tool_use_id": "tu-1",
                "identity": ("mismatched-identity" if code == AL.ATTEST_HASH_MISMATCH
                             else AL.attestation_identity(payload)),
                "targets": (() if code == AL.ATTEST_UNEXPECTED_PATH else observed),
                "permission_mode": "agent",
                "deadline": 0.0 if code == AL.ATTEST_TIMEOUT else time.monotonic() + 600.0,
            }
        answer = sup._handle_session_policy_attest({
            "gate_id": binding.gate_id, "profile_hash": binding.profile_hash, "payload": payload,
        })
        self.assertIn(code, answer["mismatches"], answer)
        return answer

    def _pre_tool_check(self, sup: Any, binding: _SessionPolicyGate) -> dict[str, Any]:
        """Ask the pre-tool gate to sanction the NEXT mutation."""
        return sup._handle_session_policy_check({
            "gate_id": binding.gate_id,
            "profile_hash": binding.profile_hash,
            "payload": self._payload(
                str(self.workspace / "next.txt"), tool_use_id="tu-next", event="PreToolUse",
            ),
        })

    # --- A. the mismatch marks the run recovery-required ------------------------------------------

    def test_an_attestation_mismatch_marks_the_run_recovery_required(self):
        sup, binding, _adapter, lease = self._bound()
        self.assertFalse(lease.recovery_required)
        answer = self._inject(sup, binding, AL.ATTEST_POLICY_MISMATCH)
        self.assertFalse(answer["attested"])
        self.assertTrue(lease.recovery_required)

    def test_a_clean_attestation_never_marks_recovery_required(self):
        sup, binding, _adapter, lease = self._bound()
        payload = self._payload(str(self.workspace / "a.txt"))
        sup._record_policy_intent(binding, payload)
        answer = sup._handle_session_policy_attest({
            "gate_id": binding.gate_id, "profile_hash": binding.profile_hash, "payload": payload,
        })
        self.assertTrue(answer["attested"], answer)
        self.assertFalse(lease.recovery_required)
        self.assertEqual(self.events, [])

    def test_an_unauthenticated_attestation_never_marks_recovery_required(self):
        sup, binding, _adapter, lease = self._bound()
        answer = sup._handle_session_policy_attest({
            "gate_id": "unknown", "profile_hash": binding.profile_hash,
            "payload": self._payload(str(self.workspace / "a.txt")),
        })
        self.assertEqual(answer["status"], "DENIED")
        self.assertFalse(lease.recovery_required)

    # --- B. the mark is DURABLE ---------------------------------------------------------------------

    def test_the_recovery_mark_survives_a_daemon_restart(self):
        sup, binding, _adapter, lease = self._bound()
        self._inject(sup, binding, AL.ATTEST_POLICY_MISMATCH)
        restarted = WorkspaceWriterLease(
            self.registry, pid=os.getpid(), nonce="n83b", clock=lambda: "t2",
            workspace_root=self.workspace,
        )
        self.addCleanup(restarted.close)
        # the owner pid is reported DEAD, so a refusal here can only come from the containment mark
        self.assertFalse(restarted.reconcile_after_orphan_sweep(lambda _pid: False))
        self.assertTrue(restarted.recovery_required)
        self.assertIn(
            AL.ATTEST_POLICY_MISMATCH, restarted.recovery_denial()["required_action"],
        )
        self.assertEqual(restarted.acquire("agent")[1]["code"], RECOVERY_CODE)

    def test_the_durable_marker_names_the_containment_fault(self):
        sup, binding, _adapter, _lease = self._bound()
        self._inject(sup, binding, AL.ATTEST_PATH_ESCAPE)
        marker = self.registry.writer_marker()
        self.assertTrue(marker["recovery_required"], marker)
        reason = str(marker["recovery_reason"])
        self.assertIn("attestation", reason)
        self.assertIn(AL.ATTEST_PATH_ESCAPE, reason)

    # --- C. the durable recovery EVENT ---------------------------------------------------------------

    def test_a_mismatch_records_one_durable_recovery_event_on_the_run_stream(self):
        sup, binding, _adapter, _lease = self._bound()
        self._inject(sup, binding, AL.ATTEST_HASH_MISMATCH)
        self.assertEqual(len(self.events), 1, self.events)
        event = self.events[0]
        self.assertEqual(event["agent_run_id"], binding.agent_run_id)
        self.assertEqual(event["code"], RECOVERY_CODE)

    def test_the_recovery_event_is_a_legal_t6_kind_and_marker_pair(self):
        sup, binding, _adapter, _lease = self._bound()
        self._inject(sup, binding, AL.ATTEST_TIMEOUT)
        event = self.events[0]
        self.assertIn(
            event["marker"], AGENT_EVENT_KIND_MARKERS.get(event["event_kind"], ()),
        )

    def test_the_recovery_event_carries_the_codes_and_no_workspace_path(self):
        sup, binding, _adapter, _lease = self._bound()
        self._inject(sup, binding, AL.ATTEST_PATH_ESCAPE)
        blob = json.dumps(self.events[0], default=str)
        self.assertIn(AL.ATTEST_PATH_ESCAPE, blob)
        self.assertNotIn(str(self.workspace).replace("\\", "\\\\"), blob)
        self.assertNotIn("a.txt", blob)

    def test_recovery_is_still_marked_when_the_durable_event_cannot_be_written(self):
        sup, binding, _adapter, lease = self._bound()

        def explode(*_args, **_kwargs):
            raise RuntimeError("control database unavailable")

        sup.funnel_event = explode
        self._inject(sup, binding, AL.ATTEST_POLICY_MISMATCH)
        self.assertTrue(lease.recovery_required)
        self.assertTrue(self.registry.writer_marker()["recovery_required"])

    # --- D. the next mutation is BLOCKED --------------------------------------------------------------

    def test_the_pre_tool_gate_sanctions_a_mutation_before_any_mismatch(self):
        sup, binding, _adapter, _lease = self._bound()
        answer = self._pre_tool_check(sup, binding)
        self.assertEqual(answer["result"], policy.ALLOW, answer)

    def test_every_injected_mismatch_blocks_the_next_mutation(self):
        for code in INJECTIONS:
            with self.subTest(injection=code):
                sup, binding, _adapter, _lease = self._bound()
                self._inject(sup, binding, code)
                answer = self._pre_tool_check(sup, binding)
                self.assertEqual(answer["result"], policy.DENY, answer)
                self.assertEqual(answer["code"], RECOVERY_CODE, answer)

    def test_a_sanctioned_mutation_that_is_never_attested_blocks_the_next_mutation(self):
        """The strongest injection: the post-hook never reports at all, so nothing calls the attest op.

        The detection is the deadline sweep, and the sweep must run BEFORE the writer guard -- otherwise
        the outstanding fault blocks the mutation after next instead of the next one."""
        sup, binding, _adapter, lease = self._bound()
        sup._attestation_state(binding.gate_id)["pending"]["tu-silent"] = {
            "tool_use_id": "tu-silent", "identity": "x", "targets": (),
            "permission_mode": "agent", "deadline": 0.0,
        }
        answer = self._pre_tool_check(sup, binding)
        self.assertEqual(answer["result"], policy.DENY, answer)
        self.assertEqual(answer["code"], RECOVERY_CODE, answer)
        self.assertTrue(lease.recovery_required)

    def test_an_unattested_intent_evicted_by_the_pending_bound_also_blocks(self):
        sup, binding, _adapter, lease = self._bound()
        state = sup._attestation_state(binding.gate_id)
        for index in range(AL.ATTEST_PENDING_LIMIT + 1):
            state["pending"][f"tu-{index}"] = {
                "tool_use_id": f"tu-{index}", "identity": "x", "targets": (),
                "permission_mode": "agent", "deadline": time.monotonic() + 600.0,
            }
        sup._bound_pending_attestations(binding.gate_id)
        self.assertTrue(lease.recovery_required)
        self.assertEqual(self._pre_tool_check(sup, binding)["code"], RECOVERY_CODE)

    def test_the_adapter_seam_blocks_the_next_mutation_too(self):
        sup, binding, adapter, lease = self._bound()
        session = sup._get_driven(binding.agent_run_id)
        action = policy.RequestedAction(
            policy.Actor("codex", binding.session_id, 0, "t1"),
            "file_write",
            targets=(policy.canonicalize_path(str(self.workspace / "next.txt")),),
            raw={"cwd": str(self.workspace), "tool": "Write"},
        )
        self.assertIsNone(sup._guard_session_mutation(session, binding.snapshot, action))
        self._inject(sup, binding, AL.ATTEST_UNEXPECTED_PATH)
        denial = sup._guard_session_mutation(session, binding.snapshot, action)
        self.assertEqual(denial["code"], RECOVERY_CODE, denial)

    def test_the_block_is_reported_as_non_retryable(self):
        sup, binding, _adapter, lease = self._bound()
        self._inject(sup, binding, AL.ATTEST_TIMEOUT)
        self.assertIs(lease.recovery_denial()["retryable"], False)

    # --- E. the mutation-capable CONTINUATION is refused ----------------------------------------------

    def _opened_adapter(self, mode: str) -> C.CodexAdapter:
        adapter = self._adapter()
        adapter._boundary = adapter._boundary_for_mode(mode)
        adapter._opened = True
        adapter._rpc = object()
        adapter.thread_id = "th-1"
        return adapter

    def test_a_mutation_capable_turn_refuses_to_continue_after_a_mismatch(self):
        adapter = self._opened_adapter("agent")
        adapter.record_attestation({
            "tool_use_id": "tu-1", "mismatches": (AL.ATTEST_HASH_MISMATCH,),
            "attested": False, "recovery_required": True,
        })
        result = adapter.run_turn("continue")
        self.assertEqual(result.status, "FAILED")
        self.assertEqual(result.error_code, CONTAINMENT_CODE)
        self.assertFalse(result.fatal)

    def test_a_read_only_turn_is_not_refused_by_the_containment_block(self):
        for mode in ("plan", "ask"):
            with self.subTest(mode=mode):
                adapter = self._opened_adapter(mode)
                adapter.record_attestation({
                    "tool_use_id": "tu-1", "mismatches": (AL.ATTEST_HASH_MISMATCH,),
                    "attested": False, "recovery_required": True,
                })
                result = adapter.run_turn("continue")
                self.assertNotEqual(result.error_code, CONTAINMENT_CODE)

    def test_a_clean_attestation_never_refuses_the_next_turn(self):
        adapter = self._opened_adapter("agent")
        adapter.record_attestation({
            "tool_use_id": "tu-1", "mismatches": (), "attested": True, "recovery_required": False,
        })
        self.assertNotEqual(adapter.run_turn("continue").error_code, CONTAINMENT_CODE)

    # --- F. the containment REPORT stops claiming what it cannot do -----------------------------------

    def test_containment_status_reports_the_recovery_required_fact(self):
        adapter = self._opened_adapter("agent")
        self.assertFalse(adapter.containment_status()["recovery_required"])
        adapter.record_attestation({
            "tool_use_id": "tu-1", "mismatches": (AL.ATTEST_TIMEOUT,), "attested": False,
            "recovery_required": True,
        })
        self.assertTrue(adapter.containment_status()["recovery_required"])

    def test_containment_status_stops_claiming_mutation_capable_while_recovery_is_outstanding(self):
        adapter = self._opened_adapter("agent")
        self.assertTrue(adapter.containment_status()["mutation_capable"])
        adapter.record_attestation({
            "tool_use_id": "tu-1", "mismatches": (AL.ATTEST_TIMEOUT,), "attested": False,
            "recovery_required": True,
        })
        self.assertFalse(adapter.containment_status()["mutation_capable"])
        # the SELECTED boundary is unchanged -- only the effective report is
        self.assertTrue(adapter.mutation_capable)

    def test_recovery_required_latches_until_owner_reconciliation(self):
        adapter = self._opened_adapter("agent")
        adapter.record_attestation({
            "tool_use_id": "tu-1", "mismatches": (AL.ATTEST_TIMEOUT,), "attested": False,
            "recovery_required": True,
        })
        adapter.record_attestation({
            "tool_use_id": "tu-2", "mismatches": (), "attested": True, "recovery_required": False,
        })
        self.assertTrue(adapter.containment_status()["recovery_required"])

    def test_the_supervisor_publishes_the_recovery_fact_to_the_live_adapter(self):
        sup, binding, adapter, _lease = self._bound()
        self._inject(sup, binding, AL.ATTEST_POLICY_MISMATCH)
        self.assertTrue(adapter.containment_status()["recovery_required"])

    def _mutation_capable_bound(self) -> tuple[Any, _SessionPolicyGate, Any, Any]:
        """``_bound`` with the adapter carrying the mutation-capable boundary it would have when open."""
        sup, binding, adapter, lease = self._bound()
        adapter._boundary = adapter._boundary_for_mode("agent")
        status = adapter.containment_status()
        self.assertTrue(status["mutation_capable"])
        self.assertIsNone(status["last_attestation"])
        return sup, binding, adapter, lease

    def _silent_intent(self, sup: Any, binding: _SessionPolicyGate) -> None:
        """Seed one sanctioned mutation whose post-hook never reports, already past its deadline."""
        sup._attestation_state(binding.gate_id)["pending"]["tu-silent"] = {
            "tool_use_id": "tu-silent", "identity": "x", "targets": (),
            "permission_mode": "agent", "deadline": 0.0,
        }

    def test_a_never_attested_mutation_is_reported_to_the_live_adapter(self):
        """The deadline sweep produces mismatches too, and the report must not stay silent for it.

        A daemon refusing every mutation while ``containment_status`` still advertises the
        mutation-capable path and no last attestation is the aspirational label ARC-065 sentence 1
        forbids -- and this producer, not the attest handler, is the strongest containment failure."""
        sup, binding, adapter, _lease = self._mutation_capable_bound()
        self._silent_intent(sup, binding)
        self.assertEqual(self._pre_tool_check(sup, binding)["code"], RECOVERY_CODE)
        status = adapter.containment_status()
        self.assertTrue(status["recovery_required"])
        self.assertFalse(status["mutation_capable"])
        self.assertIn(AL.ATTEST_TIMEOUT, status["last_attestation"]["mismatches"])

    def test_an_intent_evicted_by_the_pending_bound_is_reported_to_the_live_adapter(self):
        sup, binding, adapter, _lease = self._mutation_capable_bound()
        state = sup._attestation_state(binding.gate_id)
        for index in range(AL.ATTEST_PENDING_LIMIT + 1):
            state["pending"][f"tu-{index}"] = {
                "tool_use_id": f"tu-{index}", "identity": "x", "targets": (),
                "permission_mode": "agent", "deadline": time.monotonic() + 600.0,
            }
        sup._bound_pending_attestations(binding.gate_id)
        status = adapter.containment_status()
        self.assertTrue(status["recovery_required"])
        self.assertFalse(status["mutation_capable"])
        self.assertIn(AL.ATTEST_TIMEOUT, status["last_attestation"]["mismatches"])

    def test_a_never_attested_mutation_also_refuses_the_next_mutation_capable_turn(self):
        # D-5's defence in depth is the adapter's own latch, so it has to fire for every producer, not
        # only for the one that happens to run through the attest handler.
        sup, binding, adapter, _lease = self._mutation_capable_bound()
        adapter._opened = True
        adapter._rpc = object()
        adapter.thread_id = "th-1"
        self._silent_intent(sup, binding)
        sup._sweep_expired_attestations(binding.gate_id, now=time.monotonic())
        result = adapter.run_turn("continue")
        self.assertEqual(result.status, "FAILED")
        self.assertEqual(result.error_code, CONTAINMENT_CODE)

    def test_a_clean_attestation_is_reported_without_claiming_recovery(self):
        # The non-vacuity guard for the three cases above: publishing is not "always recovery-required",
        # so a report that simply latched on every append would fail here.
        sup, binding, adapter, _lease = self._mutation_capable_bound()
        payload = self._payload(str(self.workspace / "a.txt"))
        sup._record_policy_intent(binding, payload)
        sup._handle_session_policy_attest({
            "gate_id": binding.gate_id, "profile_hash": binding.profile_hash, "payload": payload,
        })
        status = adapter.containment_status()
        self.assertEqual(status["last_attestation"]["mismatches"], ())
        self.assertFalse(status["recovery_required"])
        self.assertTrue(status["mutation_capable"])

    # --- G. containment must NOT destroy the evidence -------------------------------------------------

    def test_the_attestation_history_stays_readable_after_the_block(self):
        sup, binding, _adapter, _lease = self._bound()
        self._inject(sup, binding, AL.ATTEST_PATH_ESCAPE)
        state = sup._session_policy_attestations[binding.gate_id]
        self.assertEqual(state["mismatch_count"], 1)
        self.assertIn(AL.ATTEST_PATH_ESCAPE, state["last"]["mismatches"])
        self.assertEqual(len(state["history"]), 1)

    def test_the_recovery_evidence_is_readable_as_a_plain_file_with_nothing_running(self):
        sup, binding, _adapter, _lease = self._bound()
        self._inject(sup, binding, AL.ATTEST_HASH_MISMATCH)
        raw = json.loads(self.registry.path.read_text(encoding="utf-8"))
        marker = raw[WRITER_MARKER_KEY]
        self.assertTrue(marker["recovery_required"])
        self.assertIn(AL.ATTEST_HASH_MISMATCH, marker["recovery_reason"])

    def test_the_block_leaves_the_gate_readable_rather_than_tearing_it_down(self):
        sup, binding, _adapter, _lease = self._bound()
        self._inject(sup, binding, AL.ATTEST_TIMEOUT)
        self.assertIn(binding.gate_id, sup._session_policy_gates)
        self.assertIn(binding.gate_id, sup._session_policy_attestations)

    # --- H. the mark is durable even when the turn already released its claim -------------------------
    #
    # The writer claim is released per turn in ``_writer_turn_finally``, so an attestation can land after
    # its own turn gave the claim back. ``_require_attestation_recovery`` promises the mark "survives the
    # session close that drops this gate, and the daemon restart that drops the whole map" -- a promise
    # that has to hold for the claimless arrival too, or the block dies with the process that made it.

    def test_a_claimless_mismatch_persists_the_recovery_requirement(self):
        sup, binding, _adapter, lease = self._bound(claim=False)
        self.assertIsNone(self.registry.writer_marker())
        self._inject(sup, binding, AL.ATTEST_POLICY_MISMATCH)
        self.assertTrue(lease.recovery_required)
        marker = self.registry.writer_marker()
        self.assertIsNotNone(marker, "the recovery requirement never reached the durable marker")
        self.assertTrue(marker["recovery_required"], marker)
        self.assertIn(AL.ATTEST_POLICY_MISMATCH, str(marker["recovery_reason"]))

    def test_a_claimless_recovery_mark_survives_a_daemon_restart(self):
        sup, binding, _adapter, _lease = self._bound(claim=False)
        self._inject(sup, binding, AL.ATTEST_HASH_MISMATCH)
        restarted = WorkspaceWriterLease(
            self.registry, pid=os.getpid(), nonce="n83d", clock=lambda: "t2",
            workspace_root=self.workspace,
        )
        self.addCleanup(restarted.close)
        self.assertFalse(restarted.reconcile_after_orphan_sweep(lambda _pid: False))
        self.assertTrue(restarted.recovery_required)
        self.assertIn(AL.ATTEST_HASH_MISMATCH, restarted.recovery_denial()["required_action"])
        self.assertEqual(restarted.acquire("agent")[1]["code"], RECOVERY_CODE)

    def test_a_claimless_mark_adds_to_the_prior_marker_rather_than_erasing_it(self):
        """A prior writer's marker is the crash authority, so the mark must be additive.

        Trading a silent gap for a destroyed apply journal would be the worse bug: the staged temps in
        that journal are the only record of what a crashed writer left behind."""
        sup, binding, _adapter, _lease = self._bound(claim=False)
        prior = {
            "pid": 999_999, "nonce": "prior", "claim_id": "b" * 32, "permission_mode": "agent",
            "acquired_at": "t0", "session_id": "as_prior", "agent_run_id": "ar_prior",
            "spawn_pending": False, "child_pids": [4242],
            "workspace_root": str(self.workspace),
            "recovery_required": False, "cleanup_paths": [], "apply_recovery": None,
        }
        self.registry.put_writer_marker(prior)
        self._inject(sup, binding, AL.ATTEST_PATH_ESCAPE)
        marker = self.registry.writer_marker()
        self.assertTrue(marker["recovery_required"], marker)
        self.assertIn(AL.ATTEST_PATH_ESCAPE, str(marker["recovery_reason"]))
        for field in ("pid", "nonce", "claim_id", "child_pids", "agent_run_id"):
            self.assertEqual(marker[field], prior[field], field)

    def test_a_recovery_mark_that_cannot_be_persisted_is_reported_rather_than_discarded(self):
        """The one case that genuinely cannot be made durable must be LOUD, never silent.

        The in-memory refusal still closes this daemon, so the fault is not that the turn continues --
        it is that nothing would ever say the durable half of the documented guarantee did not land."""
        sup, binding, adapter, lease = self._bound(claim=False)

        def refuse(_marker):
            raise OSError("owned-run registry write path is unavailable")

        self.registry.put_writer_marker = refuse
        self._inject(sup, binding, AL.ATTEST_TIMEOUT)
        self.assertTrue(lease.recovery_required)
        self.assertFalse(adapter.containment_status()["last_attestation"]["recovery_marked_durably"])
        self.assertEqual(len(self.events), 1, self.events)
        self.assertIn('"recovery_marked_durably":false', self.events[0]["body"])

    def test_a_persisted_recovery_mark_is_reported_as_durable(self):
        # The non-vacuity guard for the case above: the flag is a measurement, not a constant.
        sup, binding, adapter, _lease = self._bound(claim=False)
        self._inject(sup, binding, AL.ATTEST_TIMEOUT)
        self.assertTrue(adapter.containment_status()["last_attestation"]["recovery_marked_durably"])
        self.assertIn('"recovery_marked_durably":true', self.events[0]["body"])


if __name__ == "__main__":
    unittest.main()
