"""ARC-065 task 8.2: measured PostToolUse support and registration, bounded post-action attestation,
and the five detections the Stage 8 proof obligation names.

Plan `Opus5_Resolutions_for_Ultimate_Fix_Plan.md:827`: "missing hook, timeout, path escape, unexpected
path, and hash or policy mismatch are each detected". Five clauses; the fifth names two triggers, so it
carries two codes.

Deliberately in-process and hermetic, for the same reason 8.1's sibling module is: no ``codex`` binary,
no fake app-server subprocess, no database, no daemon. ``CodexAdapter.__init__`` performs no I/O and
``Supervisor.__new__`` skips ``__init__`` entirely, so both halves of the attestation path are
exercisable in a CI-run lane rather than the owner-run ``slow`` lane.

The classifier is a pure function over the recorded pre-state and the observed post-state, so every
injection is deterministic and needs neither a filesystem race nor a real vendor build.
"""

from __future__ import annotations

import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

from tests._harness import REPO_ROOT
from tests._fixture_isolation import inherited_test_root

sys.path.insert(0, str(REPO_ROOT))

from kaizen_components.orchestration import codex_hook_shim  # noqa: E402
from kaizen_components.orchestration import policy  # noqa: E402
from kaizen_components.orchestration.adapters import codex as C  # noqa: E402
from kaizen_components.orchestration.adapters.codex_protocol_support import (  # noqa: E402
    probe_schema_capabilities,
)
from kaizen_components.orchestration.supervision import codex_attestation as AL  # noqa: E402
from kaizen_components.orchestration.supervision.adapter_lifecycle import (  # noqa: E402
    attestation_targets,
)
from kaizen_components.orchestration.supervisor import Supervisor  # noqa: E402
from kaizen_components.orchestration.supervisor_core import _SessionPolicyGate  # noqa: E402

ATTEST_FLAG = "--agent-kaizen-attest-v1"
BASE_PERMISSION_CAPABILITIES = {
    "pre_tool_command_hook": True,
    "bounded_read_access": True,
}


class _DrivenSession:
    """The live driven-session record the supervisor reads back; only ``adapter`` is consulted."""

    def __init__(self, adapter: Any) -> None:
        self.adapter = adapter


class _RecordingLease:
    """Task 8.3 made a recorded mismatch poison the writer lease (ARC-065 sentence 3), so the 8.2
    detection fixture needs one. Deliberately a recorder, not a real lease: 8.2 proves DETECTION, and
    the durable half is proved against a real ``WorkspaceWriterLease`` in the 8.3 sibling module."""

    def __init__(self) -> None:
        self.reasons: list[str] = []

    def require_recovery(self, reason: str, **_kwargs: Any) -> bool:
        self.reasons.append(reason)
        return True

    @property
    def recovery_required(self) -> bool:
        return bool(self.reasons)


class _StubRpc:
    """Minimal ``_JsonRpcClient`` stand-in: replays one canned ``hooks/list`` response."""

    def __init__(self, response: Any) -> None:
        self.response = response
        self.calls: list[tuple[str, Any]] = []

    def request(self, method: str, params: Any) -> Any:
        self.calls.append((method, params))
        return self.response


def _hook_entry(event: str) -> dict[str, Any]:
    return {
        "eventName": event,
        "handlerType": "command",
        "source": "sessionFlags",
        "enabled": True,
    }


def _hooks_list(*events: str) -> dict[str, Any]:
    return {"data": [{"hooks": [_hook_entry(event) for event in events]}]}


def _schema_bundle(root: Path, *, post_tool_use: bool) -> Path:
    """Write the four schema files ``probe_schema_capabilities`` reads."""

    events = ["preToolUse"] + (["postToolUse"] if post_tool_use else [])
    methods = {"definitions": {"ClientRequest": {"oneOf": []}}}
    (root / "v2").mkdir(parents=True, exist_ok=True)
    (root / "ClientRequest.json").write_text(json.dumps(methods), encoding="utf-8")
    (root / "ServerRequest.json").write_text(json.dumps(methods), encoding="utf-8")
    (root / "v2" / "TurnStartParams.json").write_text(json.dumps({"definitions": {"SandboxPolicy": {
        "oneOf": [
            {"properties": {"type": {"enum": ["readOnly"]}, "access": {"type": "object"}}},
            {"properties": {"type": {"enum": ["workspaceWrite"]}, "readOnlyAccess": {"type": "object"}}},
        ]}}}), encoding="utf-8")
    (root / "v2" / "HooksListResponse.json").write_text(json.dumps({"definitions": {
        "HookEventName": {"enum": events},
        "HookHandlerType": {"enum": ["command"]},
    }}), encoding="utf-8")
    return root


class CodexPostAttestationTestPart1:
    """8.2 exit criterion: post-hook capability is measured, its absence closes the mutation-capable
    path, and every one of the five injected mismatches is detected."""

    # --- fixtures -------------------------------------------------------------------------------

    def _tmp(self, prefix: str) -> Path:
        root = Path(tempfile.mkdtemp(prefix=prefix))
        self.addCleanup(shutil.rmtree, root)
        return root

    def _adapter(self) -> C.CodexAdapter:
        return C.CodexAdapter(
            policy.PolicyEngine([], [], []),
            cmd=[sys.executable, "-c", "pass"],
            recorder=lambda _event: None,
            logger=lambda _msg: None,
            lease_path=self._tmp("codex-attest-") / "leases.json",
        )

    def _snapshot(self, workspace: str, write_roots: tuple[str, ...] = ()) -> policy.PolicySnapshot:
        return policy.PolicySnapshot(
            engine="codex",
            permission_mode="agent",
            workspace_root=workspace,
            designated_write_roots=write_roots,
            rules=(),
            protected_paths=(),
            vendor_config_paths=(),
            permission_mode_version=1,
            protected_path_version=1,
            profile_hash="a" * 64,
        )

    def _binding(self, workspace: str) -> _SessionPolicyGate:
        return _SessionPolicyGate(
            gate_id="gate-8-2",
            profile_hash="a" * 64,
            agent_run_id="ar_attest",
            session_id="as_attest",
            snapshot=self._snapshot(workspace),
        )

    def _supervisor(self) -> Any:
        sup = Supervisor.__new__(Supervisor)
        sup._session_policy_gates = {}
        sup._policy_gate_by_run = {}
        sup._session_policy_attestations = {}
        import threading

        sup._session_policy_gates_lock = threading.RLock()
        sup.log = lambda _message: None
        sup._writer_lease = _RecordingLease()
        # never the real T6 append: these cases must not reach a database (AGENT_BRIEF constraint 1)
        sup.funnel_event = lambda *_args, **_kwargs: {"status": "OK"}
        return sup

    def _payload(self, path: str, *, tool: str = "Write", cwd: str | None = None,
                 tool_use_id: str = "tu-1") -> dict[str, Any]:
        return {
            "hook_event_name": "PostToolUse",
            "tool_name": tool,
            "tool_input": {"file_path": path, "content": "x"},
            "tool_use_id": tool_use_id,
            "session_id": "as_attest",
            "cwd": cwd,
        }

    # --- A. the post-hook capability is MEASURED --------------------------------------------------

    def test_probe_reports_post_tool_command_hook_when_the_build_declares_it(self):
        bundle = _schema_bundle(self._tmp("codex-schema-"), post_tool_use=True)
        self.assertTrue(probe_schema_capabilities(bundle)["post_tool_command_hook"])

    def test_probe_reports_no_post_tool_command_hook_when_the_build_lacks_it(self):
        bundle = _schema_bundle(self._tmp("codex-schema-"), post_tool_use=False)
        self.assertFalse(probe_schema_capabilities(bundle)["post_tool_command_hook"])

    def test_containment_status_reports_the_measured_post_hook_support(self):
        adapter = self._adapter()
        self.assertIsNone(adapter.containment_status()["post_tool_use_hook"]["supported"])
        adapter._schema_capabilities = {"post_tool_command_hook": True}
        self.assertTrue(adapter.containment_status()["post_tool_use_hook"]["supported"])

    # --- B. missing hook -> the mutation-capable path fails closed (detection 1) -------------------

    def test_missing_post_hook_support_denies_the_mutation_capable_path(self):
        adapter = self._adapter()
        adapter._boundary = adapter._boundary_for_mode("agent")
        with self.assertRaises(C.CodexAdapterError) as ctx:
            adapter._assert_schema_safety({
                "missing_methods": [], "pre_tool_command_hook": True,
                "bounded_read_access": True, "post_tool_command_hook": False,
            })
        self.assertEqual(ctx.exception.code, C.DENIED_POLICY_GATE_UNAVAILABLE)

    def test_missing_post_hook_support_leaves_the_read_only_path_available(self):
        adapter = self._adapter()
        for mode in ("plan", "ask"):
            adapter._boundary = adapter._boundary_for_mode(mode)
            adapter._assert_schema_safety({
                "missing_methods": [], "pre_tool_command_hook": True,
                "bounded_read_access": True, "post_tool_command_hook": False,
            })

    def test_missing_post_hook_registration_denies_the_mutation_capable_path(self):
        adapter = self._adapter()
        adapter._boundary = adapter._boundary_for_mode("agent")
        adapter._rpc = _StubRpc(_hooks_list("preToolUse"))
        with self.assertRaises(C.CodexAdapterError) as ctx:
            adapter._verify_policy_hook(str(REPO_ROOT))
        self.assertEqual(ctx.exception.code, C.DENIED_POLICY_GATE_UNAVAILABLE)
        self.assertFalse(adapter.containment_status()["post_tool_use_hook"]["registered"])

    def test_post_hook_registration_is_recorded_from_the_live_hooks_list(self):
        adapter = self._adapter()
        adapter._boundary = adapter._boundary_for_mode("agent")
        adapter._rpc = _StubRpc(_hooks_list("preToolUse", "postToolUse"))
        adapter._verify_policy_hook(str(REPO_ROOT))
        self.assertTrue(adapter.containment_status()["post_tool_use_hook"]["registered"])

    def test_read_only_boundary_does_not_require_post_hook_registration(self):
        adapter = self._adapter()
        adapter._boundary = adapter._boundary_for_mode("plan")
        adapter._rpc = _StubRpc(_hooks_list("preToolUse"))
        adapter._verify_policy_hook(str(REPO_ROOT))
        self.assertFalse(adapter.containment_status()["post_tool_use_hook"]["registered"])

    def test_installed_capability_drops_agent_when_the_post_hook_is_unsupported(self):
        # The post-hook is one of two gates on ``agent``; the sandbox readiness probe is the other, and
        # it is proved on both forced platform branches in the 8.1 sibling module. Naming it here keeps
        # this case about the hook axis rather than about the host it happens to run on.
        with_post = C.permission_modes_for_capabilities({
            **BASE_PERMISSION_CAPABILITIES,
            "post_tool_command_hook": True,
        })
        without = C.permission_modes_for_capabilities({
            **BASE_PERMISSION_CAPABILITIES,
            "post_tool_command_hook": False,
        })
        self.assertEqual("agent" in with_post, C.sandbox_readiness_probe_exists())
        self.assertNotIn("agent", without)
        self.assertEqual(["plan", "ask"], [mode for mode in without if mode in ("plan", "ask")])

    # --- C. the DRIVEN lane registers the post-hook, with its own bound ----------------------------

    def test_policy_hook_config_registers_post_tool_use_on_the_mutation_capable_boundary(self):
        adapter = self._adapter()
        adapter._boundary = adapter._boundary_for_mode("agent")
        hooks = adapter._policy_hook_config()["hooks"]
        self.assertIn("PostToolUse", hooks)
        handler = hooks["PostToolUse"][0]["hooks"][0]
        self.assertIn(ATTEST_FLAG, handler["command"])
        self.assertIsInstance(handler["timeout"], int)
        self.assertGreater(handler["timeout"], 0)

    def test_policy_hook_config_omits_post_tool_use_on_the_read_only_boundary(self):
        adapter = self._adapter()
        adapter._boundary = adapter._boundary_for_mode("plan")
        hooks = adapter._policy_hook_config()["hooks"]
        self.assertIn("PreToolUse", hooks)
        self.assertNotIn("PostToolUse", hooks)

    def test_the_pre_hook_command_never_carries_the_attest_flag(self):
        adapter = self._adapter()
        adapter._boundary = adapter._boundary_for_mode("agent")
        hooks = adapter._policy_hook_config()["hooks"]
        self.assertNotIn(ATTEST_FLAG, hooks["PreToolUse"][0]["hooks"][0]["command"])

    # --- D. the shim's third mode is EVIDENCE, never a decision -------------------------------------

    def test_shim_attest_mode_sends_a_bounded_payload_to_the_attest_op(self):
        seen: list[tuple] = []
        payload = self._payload("D:/ws/a.txt")
        payload["transcript_path"] = "D:/secret/transcript.jsonl"
        code = codex_hook_shim.run_attest(
            "gate-8-2", "a" * 64,
            read_payload=lambda: payload,
            send=lambda gate, phash, body, timeout: seen.append((gate, phash, body, timeout))
            or {"status": "OK", "attested": True},
            write=lambda _text: None,
        )
        self.assertEqual(code, 0)
        self.assertEqual(len(seen), 1)
        body = seen[0][2]
        self.assertEqual(body["tool_use_id"], "tu-1")
        self.assertEqual(body["tool_name"], "Write")
        self.assertNotIn("transcript_path", body)

    def test_shim_attest_mode_never_emits_a_permission_decision(self):
        written: list[str] = []
        codex_hook_shim.run_attest(
            "gate-8-2", "a" * 64,
            read_payload=lambda: self._payload("D:/ws/a.txt"),
            send=lambda *_args: {"status": "OK", "attested": True},
            write=written.append,
        )
        body = json.loads(written[0])
        self.assertNotIn("permissionDecision", json.dumps(body))
        self.assertEqual(body["hookSpecificOutput"]["hookEventName"], "PostToolUse")

    def test_shim_attest_mode_reports_a_refused_attestation_without_denying(self):
        written: list[str] = []
        code = codex_hook_shim.run_attest(
            "gate-8-2", "a" * 64,
            read_payload=lambda: self._payload("D:/ws/a.txt"),
            send=lambda *_args: {"status": "DENIED", "code": "DENIED_POLICY_GATE_UNAVAILABLE"},
            write=written.append,
        )
        self.assertEqual(code, 1)
        self.assertNotIn("permissionDecision", written[0])

    def test_main_routes_the_attest_flag_to_run_attest(self):
        seen: list[tuple] = []
        original = codex_hook_shim.run_attest
        codex_hook_shim.run_attest = lambda gate, phash, **kw: seen.append((gate, phash)) or 0
        try:
            rc = codex_hook_shim.main([ATTEST_FLAG, "--gate-id", "g", "--profile-hash", "p"])
        finally:
            codex_hook_shim.run_attest = original
        self.assertEqual(rc, 0)
        self.assertEqual(seen, [("g", "p")])

    # --- E. the five injections, each detected -----------------------------------------------------

    def _sanctioned(self, targets: tuple[str, ...], identity: str, *, deadline: float = 100.0,
                    mode: str = "agent") -> dict[str, Any]:
        return {
            "tool_use_id": "tu-1",
            "identity": identity,
            "targets": targets,
            "verb": "file_write",
            "permission_mode": mode,
            "deadline": deadline,
        }

    def test_a_matching_attestation_records_no_mismatch(self):
        payload = self._payload("D:/ws/a.txt")
        identity = AL.attestation_identity(payload)
        targets = attestation_targets(payload)
        codes = AL.classify_attestation(
            self._sanctioned(targets, identity),
            payload,
            targets=attestation_targets(payload),
            write_roots=("D:/ws",),
            now=1.0,
        )
        self.assertEqual(codes, ())

    def test_timeout_is_detected_when_the_attestation_arrives_past_its_bound(self):
        payload = self._payload("D:/ws/a.txt")
        codes = AL.classify_attestation(
            self._sanctioned(attestation_targets(payload), AL.attestation_identity(payload),
                             deadline=5.0),
            payload,
            targets=attestation_targets(payload),
            write_roots=("D:/ws",),
            now=6.0,
        )
        self.assertIn(AL.ATTEST_TIMEOUT, codes)

    def test_timeout_is_detected_when_a_sanctioned_mutation_is_never_attested(self):
        sup = self._supervisor()
        binding = self._binding("D:/ws")
        state = sup._attestation_state(binding.gate_id)
        state["pending"]["tu-1"] = self._sanctioned(("D:/ws/a.txt",), "deadbeef", deadline=5.0)
        sup._sweep_expired_attestations(binding.gate_id, now=6.0)
        self.assertEqual(state["pending"], {})
        self.assertIn(AL.ATTEST_TIMEOUT, state["last"]["mismatches"])
        self.assertEqual(state["mismatch_count"], 1)

    def test_path_escape_is_detected(self):
        payload = self._payload("D:/elsewhere/a.txt")
        codes = AL.classify_attestation(
            self._sanctioned(attestation_targets(payload), AL.attestation_identity(payload)),
            payload,
            targets=attestation_targets(payload),
            write_roots=("D:/ws",),
            now=1.0,
        )
        self.assertIn(AL.ATTEST_PATH_ESCAPE, codes)

    def test_unexpected_path_is_detected(self):
        payload = self._payload("D:/ws/b.txt")
        codes = AL.classify_attestation(
            self._sanctioned(("D:/ws/a.txt",), AL.attestation_identity(payload)),
            payload,
            targets=attestation_targets(payload),
            write_roots=("D:/ws",),
            now=1.0,
        )
        self.assertIn(AL.ATTEST_UNEXPECTED_PATH, codes)

    def test_hash_mismatch_is_detected_when_the_executed_action_is_not_the_sanctioned_one(self):
        sanctioned_payload = self._payload("D:/ws/a.txt")
        executed = self._payload("D:/ws/a.txt")
        executed["tool_input"]["content"] = "substituted"
        codes = AL.classify_attestation(
            self._sanctioned(attestation_targets(sanctioned_payload),
                             AL.attestation_identity(sanctioned_payload)),
            executed,
            targets=attestation_targets(executed),
            write_roots=("D:/ws",),
            now=1.0,
        )
        self.assertIn(AL.ATTEST_HASH_MISMATCH, codes)

    def test_policy_mismatch_is_detected_for_an_unsanctioned_action(self):
        codes = AL.classify_attestation(
            None,
            self._payload("D:/ws/a.txt"),
            targets=attestation_targets(self._payload("D:/ws/a.txt")),
            write_roots=("D:/ws",),
            now=1.0,
        )
        self.assertEqual(codes, (AL.ATTEST_POLICY_MISMATCH,))

    def test_policy_mismatch_is_detected_when_the_mode_differs_from_the_sanctioned_snapshot(self):
        payload = self._payload("D:/ws/a.txt")
        payload["permission_mode"] = "plan"
        codes = AL.classify_attestation(
            self._sanctioned(attestation_targets(payload), AL.attestation_identity(payload),
                             mode="agent"),
            payload,
            targets=attestation_targets(payload),
            write_roots=("D:/ws",),
            now=1.0,
        )
        self.assertIn(AL.ATTEST_POLICY_MISMATCH, codes)

    # --- F. bounded, and the evidence stays readable -------------------------------------------------

    def test_the_pending_intent_map_is_bounded_and_evicts_as_a_timeout(self):
        sup = self._supervisor()
        state = sup._attestation_state("gate-8-2")
        for index in range(AL.ATTEST_PENDING_LIMIT + 4):
            state["pending"][f"tu-{index}"] = self._sanctioned(("D:/ws/a.txt",), "d", deadline=1e9)
            sup._bound_pending_attestations("gate-8-2")
        self.assertLessEqual(len(state["pending"]), AL.ATTEST_PENDING_LIMIT)
        self.assertGreaterEqual(state["mismatch_count"], 4)

    def test_the_attestation_history_is_bounded_but_the_mismatch_count_survives_eviction(self):
        sup = self._supervisor()
        state = sup._attestation_state("gate-8-2")
        for index in range(AL.ATTEST_HISTORY_LIMIT + 5):
            sup._append_attestation("gate-8-2", {
                "tool_use_id": f"tu-{index}", "mismatches": (AL.ATTEST_TIMEOUT,),
            })
        self.assertEqual(len(state["history"]), AL.ATTEST_HISTORY_LIMIT)
        self.assertEqual(state["mismatch_count"], AL.ATTEST_HISTORY_LIMIT + 5)
        # containment must not destroy the evidence a human needs: the newest records stay readable.
        self.assertEqual(state["history"][-1]["tool_use_id"], f"tu-{AL.ATTEST_HISTORY_LIMIT + 4}")

    def _oversized_payload(self) -> dict[str, Any]:
        """One PostToolUse payload whose ``tool_input`` alone exceeds the serialized-size bound."""
        payload = self._payload("D:/ws/a.txt")
        payload["tool_input"] = {
            "file_path": "D:/ws/a.txt",
            "content": "x" * (codex_hook_shim.MAX_ATTEST_PAYLOAD_BYTES + 1),
        }
        return payload

    def test_a_payload_inside_the_size_bound_forwards_its_tool_input_whole(self):
        # The non-vacuity guard for the three cases below: within the bound nothing is dropped, so a
        # drop observed there is the bound acting rather than the projection losing a field.
        bounded = codex_hook_shim.bounded_attest_payload(self._payload("D:/ws/a.txt"))
        self.assertEqual(bounded["tool_input"], {"file_path": "D:/ws/a.txt", "content": "x"})
        self.assertNotIn("payload_overflow", bounded)

    def test_an_oversized_payload_drops_tool_input_and_is_flagged_rather_than_forwarded(self):
        bounded = codex_hook_shim.bounded_attest_payload(self._oversized_payload())
        self.assertNotIn("tool_input", bounded)
        self.assertTrue(bounded["payload_overflow"])
        # the action is still identified, and this frame is now inside the bound rather than unbounded
        self.assertEqual(bounded["tool_use_id"], "tu-1")
        self.assertEqual(bounded["tool_name"], "Write")
        encoded = json.dumps(bounded, ensure_ascii=True, sort_keys=True, default=str)
        self.assertLessEqual(
            len(encoded.encode("utf-8")), codex_hook_shim.MAX_ATTEST_PAYLOAD_BYTES,
        )

    def test_the_shim_sends_the_bounded_payload_rather_than_the_raw_one(self):
        # Pins the WIRING: an unbounded frame reaching send is a log-flooding and denial-of-service
        # surface regardless of how the projection behaves when called directly.
        seen: list[dict[str, Any]] = []
        codex_hook_shim.run_attest(
            "gate-8-2", "a" * 64,
            read_payload=self._oversized_payload,
            send=lambda _gate, _phash, body, _timeout: seen.append(body)
            or {"status": "OK", "attested": True},
            write=lambda _text: None,
        )
        self.assertEqual(len(seen), 1)
        self.assertNotIn("tool_input", seen[0])
        self.assertTrue(seen[0]["payload_overflow"])

    def test_crossing_the_size_bound_is_classified_rather_than_silently_accepted(self):
        # Every other leg is made to agree, so the single code proves the overflow leg alone fired:
        # a bound that discarded evidence without classifying it would pass the two cases above.
        payload = codex_hook_shim.bounded_attest_payload(self._oversized_payload())
        codes = AL.classify_attestation(
            self._sanctioned(attestation_targets(payload), AL.attestation_identity(payload)),
            payload,
            targets=attestation_targets(payload),
            write_roots=("D:/ws",),
            now=1.0,
        )
        self.assertEqual(codes, (AL.ATTEST_UNEXPECTED_PATH,))

    def test_an_overflowing_attestation_is_classified_rather_than_silently_truncated(self):
        payload = self._payload("D:/ws/a.txt")
        payload["tool_input"] = {"file_path": [f"D:/ws/f{i}.txt" for i in range(AL.ATTEST_MAX_TARGETS + 3)]}
        sanctioned = self._sanctioned(
            tuple(attestation_targets(payload)), AL.attestation_identity(payload),
        )
        codes = AL.classify_attestation(
            sanctioned, payload, targets=attestation_targets(payload),
            write_roots=("D:/ws",), now=1.0,
        )
        self.assertIn(AL.ATTEST_UNEXPECTED_PATH, codes)

    # --- G. the loopback op, the report, and teardown -------------------------------------------------

    def test_the_attest_op_authenticates_the_gate_before_recording_anything(self):
        sup = self._supervisor()
        answer = sup._handle_session_policy_attest({
            "gate_id": "unknown", "profile_hash": "a" * 64, "payload": self._payload("D:/ws/a.txt"),
        })
        self.assertEqual(answer["status"], "DENIED")
        self.assertEqual(sup._session_policy_attestations, {})

    def test_the_attest_op_refuses_a_mismatched_profile_hash(self):
        sup = self._supervisor()
        binding = self._binding("D:/ws")
        sup._session_policy_gates[binding.gate_id] = binding
        answer = sup._handle_session_policy_attest({
            "gate_id": binding.gate_id, "profile_hash": "b" * 64,
            "payload": self._payload("D:/ws/a.txt"),
        })
        self.assertEqual(answer["code"], "DENIED_PROFILE_MISMATCH")

    def test_the_attest_op_records_a_mismatch_and_publishes_it_to_the_adapter(self):
        sup = self._supervisor()
        binding = self._binding("D:/ws")
        sup._session_policy_gates[binding.gate_id] = binding
        adapter = self._adapter()
        sup._get_driven = lambda _run: _DrivenSession(adapter)
        answer = sup._handle_session_policy_attest({
            "gate_id": binding.gate_id, "profile_hash": binding.profile_hash,
            "payload": self._payload("D:/escape/a.txt"),
        })
        self.assertEqual(answer["status"], "OK")
        self.assertFalse(answer["attested"])
        self.assertIn(AL.ATTEST_POLICY_MISMATCH, answer["mismatches"])
        last = adapter.containment_status()["last_attestation"]
        self.assertEqual(last["mismatches"], tuple(answer["mismatches"]))

    def test_a_sanctioned_mutation_round_trips_clean_through_both_ops(self):
        sup = self._supervisor()
        binding = self._binding(str(REPO_ROOT))
        sup._session_policy_gates[binding.gate_id] = binding
        adapter = self._adapter()
        sup._get_driven = lambda _run: _DrivenSession(adapter)
        target = str(inherited_test_root() / "attest-probe.txt")
        payload = self._payload(target)
        sup._record_policy_intent(binding, payload)
        answer = sup._handle_session_policy_attest({
            "gate_id": binding.gate_id, "profile_hash": binding.profile_hash, "payload": payload,
        })
        self.assertTrue(answer["attested"], answer)
        self.assertEqual(answer["mismatches"], [])

    def test_attestation_state_is_torn_down_with_its_gate(self):
        sup = self._supervisor()
        binding = self._binding("D:/ws")
        sup._session_policy_gates[binding.gate_id] = binding
        sup._policy_gate_by_run[binding.agent_run_id] = binding.gate_id
        sup._attestation_state(binding.gate_id)
        sup._unregister_session_policy_gate(binding.agent_run_id)
        self.assertEqual(sup._session_policy_gates, {})
        self.assertEqual(sup._session_policy_attestations, {})


if __name__ == "__main__":
    unittest.main()
