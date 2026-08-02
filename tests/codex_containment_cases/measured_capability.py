"""ARC-065 task 8.1: Codex reports MEASURED containment state, never an inferred label, and an
unmeasured or failed containment control makes the mutation-capable path unavailable.

Deliberately in-process and hermetic: no ``codex`` binary, no fake app-server subprocess, no database.
``CodexAdapter.__init__`` performs no I/O (``_LeaseRegistry.__init__`` only stores paths), so the
containment surface can be exercised directly. That is what lets this proof live in a CI-run lane
instead of the owner-run ``slow`` lane, where the fail-closed gate would go unchecked on every push.

The gate is asserted over the measured readiness status and the measured selected boundary, never over
``os.name`` -- so the POSIX branch is provable on Windows and the Windows branch on POSIX.
"""

from __future__ import annotations

import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

from tests._harness import REPO_ROOT

sys.path.insert(0, str(REPO_ROOT))

from kaizen_components.orchestration import policy  # noqa: E402
from kaizen_components.orchestration.adapters import codex as C  # noqa: E402
from kaizen_components.orchestration.adapters import codex_protocol_support  # noqa: E402
from kaizen_components.orchestration.adapters.codex_runtime import session as codex_session  # noqa: E402

# The seven field groups ARC-065 names: "sandbox readiness result, selected turn policy, network
# policy, bounded read and write roots, pre-hook and post-hook support and registration, and last
# attestation".
ARC065_FIELDS = (
    "sandbox_readiness",
    "turn_policy",
    "network_access",
    "read_roots",
    "write_roots",
    "pre_tool_use_hook",
    "post_tool_use_hook",
    "last_attestation",
)

# The labels ARC-065 forbids: asserted about a control that nothing measured.
INFERRED_LABELS = ("effectively-unsandboxed",)
BASE_PERMISSION_CAPABILITIES = {
    "pre_tool_command_hook": True,
    "bounded_read_access": True,
    "post_tool_command_hook": True,
}


class _StubRpc:
    """Minimal ``_JsonRpcClient`` stand-in: replays one canned ``hooks/list`` response."""

    def __init__(self, response: Any) -> None:
        self.response = response
        self.calls: list[tuple[str, Any]] = []

    def request(self, method: str, params: Any) -> Any:
        self.calls.append((method, params))
        return self.response


class _ProbeRpc:
    """``_JsonRpcClient`` stand-in that answers the readiness probe with one canned result.

    Every other method answers with an empty object, so ``_probe_runtime_catalog`` can be driven end to
    end without the readiness leg borrowing another method's reply."""

    def __init__(self, readiness: Any) -> None:
        self.readiness = readiness
        self.calls: list[tuple[str, Any]] = []

    def request(self, method: str, params: Any) -> Any:
        self.calls.append((method, params))
        return self.readiness if method == "windowsSandbox/readiness" else {}


class _OsProxy:
    """The real ``os`` with one forced ``name``, so both platform branches are provable on either host.

    Substituted for the adapter module's own ``os`` binding rather than for ``os.name`` itself: nothing
    outside the call under test ever observes a lie about the platform it is running on."""

    def __init__(self, name: str) -> None:
        self.name = name

    def __getattr__(self, attribute: str) -> Any:
        return getattr(os, attribute)


def _registered_hooks_response() -> dict[str, Any]:
    return {"data": [{"hooks": [{
        "eventName": "preToolUse",
        "handlerType": "command",
        "source": "sessionFlags",
        "enabled": True,
    }]}]}


class CodexContainmentTestPart1:
    """8.1 exit criterion: containment status is measured, and unmeasured containment fails closed."""

    def _adapter(self) -> C.CodexAdapter:
        root = Path(tempfile.mkdtemp(prefix="codex-containment-"))
        self.addCleanup(shutil.rmtree, root)
        return C.CodexAdapter(
            policy.PolicyEngine([], [], []),
            cmd=[sys.executable, "-c", "pass"],
            recorder=lambda _event: None,
            logger=lambda _msg: None,
            lease_path=root / "leases.json",
        )

    # --- the label is measured, never inferred ---------------------------------------------------

    def test_unprobed_adapter_reports_unmeasured_rather_than_an_inferred_label(self):
        # start_session emits sandbox_mode BEFORE _probe_runtime_catalog ever runs, so at this point
        # no measurement exists and "unmeasured" is the only truthful value.
        adapter = self._adapter()
        self.assertEqual(adapter.sandbox_mode, "unmeasured")
        self.assertEqual(adapter.containment_status()["sandbox_readiness"]["status"], "unmeasured")

    def test_measured_ready_sandbox_is_reported_as_sandboxed(self):
        adapter = self._adapter()
        adapter._runtime_readiness = {"status": "ready"}
        self.assertEqual(adapter.sandbox_mode, "vendor-sandboxed")

    def test_measured_not_ready_sandbox_is_never_reported_as_sandboxed(self):
        adapter = self._adapter()
        adapter._runtime_readiness = {"status": "unavailable"}
        self.assertEqual(adapter.sandbox_mode, "unmeasured")

    def test_no_inferred_label_survives_anywhere_in_the_adapter_source(self):
        from tests._codex_adapter_support import codex_source_text

        source = codex_source_text()
        for label in INFERRED_LABELS:
            self.assertNotIn(label, source, f"ARC-065 forbids the inferred label {label!r}")

    # --- the report carries every ARC-065 field ---------------------------------------------------

    def test_containment_status_reports_every_arc065_field(self):
        adapter = self._adapter()
        status = adapter.containment_status()
        for field in ARC065_FIELDS:
            self.assertIn(field, status, f"ARC-065 requires containment status to report {field}")

    def test_containment_status_reports_the_measured_boundary_not_the_requested_mode(self):
        adapter = self._adapter()
        adapter._boundary = adapter._boundary_for_mode("agent")
        status = adapter.containment_status()
        self.assertEqual(status["turn_policy"], "workspace-write")
        self.assertIs(status["network_access"], False)
        self.assertTrue(status["mutation_capable"])
        # An unopened adapter has no policy snapshot, so there are no measured roots to claim.
        self.assertEqual(status["write_roots"], [])

    def test_containment_status_reports_read_only_boundary_as_non_mutating(self):
        adapter = self._adapter()
        adapter._boundary = adapter._boundary_for_mode("plan")
        status = adapter.containment_status()
        self.assertEqual(status["turn_policy"], "read-only")
        self.assertFalse(status["mutation_capable"])

    def test_post_hook_and_attestation_are_reported_unmeasured_not_omitted(self):
        # 8.1 landed these three as placeholders; 8.2 supplies the probe and the attestation, so
        # ``supported`` stays None until a schema probe runs and ``registered`` is now the same
        # measured bool the pre-hook field already used. ``last_attestation`` stays None until the
        # daemon publishes one.
        adapter = self._adapter()
        status = adapter.containment_status()
        self.assertIsNone(status["post_tool_use_hook"]["supported"])
        self.assertFalse(status["post_tool_use_hook"]["registered"])
        self.assertIsNone(status["last_attestation"])

    def test_capabilities_carries_the_measured_containment_report(self):
        adapter = self._adapter()
        caps = adapter.capabilities()
        self.assertEqual(caps["sandbox_mode"], "unmeasured")
        self.assertEqual(caps["containment"], adapter.containment_status())
        self.assertEqual(caps["permission_modes"], [])

    def test_active_capabilities_use_the_shared_permission_predicate(self):
        self._forced_platform("nt")
        adapter = self._adapter()
        adapter._schema_capabilities = dict(BASE_PERMISSION_CAPABILITIES)
        adapter._runtime_readiness = {"status": "ready"}
        expected = C.permission_modes_for_capabilities(
            adapter._schema_capabilities,
            runtime_readiness=adapter._runtime_readiness,
        )
        self.assertEqual(adapter.capabilities()["permission_modes"], expected)
        self.assertIn("agent", expected)
        adapter._runtime_readiness = {"status": "unavailable"}
        self.assertEqual(adapter.capabilities()["permission_modes"], [])

    # --- the MEASUREMENT itself: the probe result is what gets reported ------------------------------

    def _forced_platform(self, name: str) -> None:
        """Force the platform branch of the readiness measurement for the rest of one test.

        Both modules that decide the branch are forced together, because the descriptor half and the
        containment half read the SAME predicate: forcing only one of them would let this fixture prove
        an agreement the code does not actually have."""
        for module in (codex_session, codex_protocol_support):
            self.addCleanup(setattr, module, "os", module.os)
            module.os = _OsProxy(name)

    def _measured(self, readiness: Any, *, platform: str) -> tuple[dict[str, Any], _ProbeRpc]:
        """Take one readiness measurement against a canned probe answer on a forced platform."""
        adapter = self._adapter()
        rpc = _ProbeRpc(readiness)
        adapter._rpc = rpc
        self._forced_platform(platform)
        return adapter._measure_sandbox_readiness(), rpc

    def test_a_platform_without_a_probe_measures_unmeasured_without_asking_the_runtime(self):
        # The canned answer is "ready" precisely so a measurement that reached the runtime anyway would
        # be visible: the sentinel here must come from the absent probe, not from a vendor reply.
        result, rpc = self._measured({"status": "ready"}, platform="posix")
        self.assertEqual(result["status"], "unmeasured")
        self.assertIn("no sandbox readiness probe", result["detail"])
        self.assertEqual(rpc.calls, [])

    def test_a_measured_ready_probe_result_is_reported_verbatim(self):
        result, rpc = self._measured({"status": "ready", "engine": "windowsSandbox"}, platform="nt")
        self.assertEqual(result, {"status": "ready", "engine": "windowsSandbox"})
        self.assertEqual(rpc.calls, [("windowsSandbox/readiness", {})])

    def test_a_measured_failure_keeps_the_vendor_status_so_the_denial_can_name_it(self):
        result, _rpc = self._measured({"status": "unavailable", "reason": "off"}, platform="nt")
        self.assertEqual(result["status"], "unavailable")

    def test_a_non_object_probe_result_is_measured_malformed(self):
        for answer in (None, "ready", ["ready"], 7):
            with self.subTest(answer=answer):
                result, _rpc = self._measured(answer, platform="nt")
                self.assertEqual(result, {"status": "malformed"})

    def test_a_probe_result_without_a_usable_status_is_measured_malformed(self):
        for answer in ({}, {"detail": "x"}, {"status": None}, {"status": ""}, {"status": True},
                       {"status": 1}):
            with self.subTest(answer=answer):
                result, _rpc = self._measured(answer, platform="nt")
                self.assertEqual(result, {"status": "malformed"})

    def test_a_probe_cannot_forge_the_unmeasured_sentinel(self):
        # ``unmeasured`` is reserved for "nothing was measured". A runtime that answers with it HAS
        # been measured, so honouring the literal would let a probe downgrade its own failure into the
        # weaker rule that leaves plan and ask open.
        result, _rpc = self._measured({"status": "unmeasured"}, platform="nt")
        self.assertEqual(result, {"status": "malformed"})

    def test_a_malformed_measurement_denies_at_the_probe_call_site(self):
        # Pins the CALL, not just the function: _probe_runtime_catalog measures and then asserts, so a
        # measured failure refuses before any catalog is returned.
        adapter = self._adapter()
        adapter._rpc = _ProbeRpc("not-an-object")
        adapter._boundary = adapter._boundary_for_mode("plan")
        self._forced_platform("nt")
        with self.assertRaises(C.CodexAdapterError) as ctx:
            adapter._probe_runtime_catalog()
        self.assertEqual(ctx.exception.code, C.DENIED_POLICY_GATE_UNAVAILABLE)
        self.assertEqual(ctx.exception.fields.get("sandbox_readiness"), "malformed")
        self.assertEqual(adapter.sandbox_mode, "unmeasured")

    def test_an_unprobed_platform_denies_only_the_mutation_capable_path_at_the_probe_call_site(self):
        adapter = self._adapter()
        adapter._rpc = _ProbeRpc({"status": "ready"})
        adapter._boundary = adapter._boundary_for_mode("agent")
        self._forced_platform("posix")
        with self.assertRaises(C.CodexAdapterError) as ctx:
            adapter._probe_runtime_catalog()
        self.assertEqual(ctx.exception.fields.get("sandbox_readiness"), "unmeasured")
        adapter._boundary = adapter._boundary_for_mode("plan")
        self.assertEqual(adapter._probe_runtime_catalog(), ([], {}))
        self.assertEqual(adapter._runtime_readiness["status"], "unmeasured")

    # --- fail closed --------------------------------------------------------------------------------

    def test_unmeasured_sandbox_denies_the_mutation_capable_path(self):
        adapter = self._adapter()
        adapter._runtime_readiness = {"status": "unmeasured"}
        adapter._boundary = adapter._boundary_for_mode("agent")
        with self.assertRaises(C.CodexAdapterError) as ctx:
            adapter._assert_sandbox_containment()
        self.assertEqual(ctx.exception.code, C.DENIED_POLICY_GATE_UNAVAILABLE)
        self.assertEqual(ctx.exception.fields.get("sandbox_readiness"), "unmeasured")

    def test_unmeasured_sandbox_leaves_the_non_mutating_path_available(self):
        # ARC-065 bars a silent downgrade, so agent is REFUSED rather than demoted -- and plan/ask,
        # which select a readOnly turn sandbox, keep working.
        adapter = self._adapter()
        adapter._runtime_readiness = {"status": "unmeasured"}
        for mode in ("plan", "ask"):
            adapter._boundary = adapter._boundary_for_mode(mode)
            adapter._assert_sandbox_containment()

    def test_measured_not_ready_sandbox_denies_every_path(self):
        # A probe that ran and reported a failure is stronger evidence than no probe: it denies the
        # non-mutating path too, which is the landed Windows behaviour and is preserved exactly.
        adapter = self._adapter()
        adapter._runtime_readiness = {"status": "unavailable"}
        adapter._boundary = adapter._boundary_for_mode("plan")
        with self.assertRaises(C.CodexAdapterError) as ctx:
            adapter._assert_sandbox_containment()
        self.assertEqual(ctx.exception.code, C.DENIED_POLICY_GATE_UNAVAILABLE)

    def test_measured_ready_sandbox_admits_the_mutation_capable_path(self):
        adapter = self._adapter()
        adapter._runtime_readiness = {"status": "ready"}
        adapter._boundary = adapter._boundary_for_mode("agent")
        adapter._assert_sandbox_containment()

    def test_malformed_readiness_result_denies_rather_than_raising_attributeerror(self):
        adapter = self._adapter()
        adapter._runtime_readiness = {"status": "malformed"}
        adapter._boundary = adapter._boundary_for_mode("plan")
        with self.assertRaises(C.CodexAdapterError) as ctx:
            adapter._assert_sandbox_containment()
        self.assertEqual(ctx.exception.code, C.DENIED_POLICY_GATE_UNAVAILABLE)

    # --- the advertisement never promises what containment refuses -----------------------------------
    #
    # ARC-065 sentence 1 forbids the aspirational label, and a capability descriptor is a label. A
    # platform with no readiness probe measures ``unmeasured``, which refuses the mutation-capable path
    # and only that path -- so advertising ``agent`` there promises a mode ``open`` always denies.
    # Both branches are forced, so the POSIX answer is proved on Windows and the Windows answer on POSIX.

    def test_a_platform_without_a_readiness_probe_does_not_advertise_agent(self):
        self._forced_platform("posix")
        modes = C.permission_modes_for_capabilities(BASE_PERMISSION_CAPABILITIES)
        self.assertNotIn("agent", modes)
        self.assertEqual(["plan", "ask"], [mode for mode in modes if mode in ("plan", "ask")])

    def test_no_mode_is_advertised_without_each_runtime_schema_gate(self):
        for missing in ("pre_tool_command_hook", "bounded_read_access"):
            with self.subTest(missing=missing):
                capabilities = dict(BASE_PERMISSION_CAPABILITIES)
                capabilities[missing] = False
                self.assertEqual(C.permission_modes_for_capabilities(capabilities), [])

    def test_a_platform_with_a_readiness_probe_still_advertises_agent(self):
        self._forced_platform("nt")
        self.assertIn("agent", C.permission_modes_for_capabilities(BASE_PERMISSION_CAPABILITIES))

    def test_the_advertised_agent_mode_is_exactly_what_the_containment_gate_admits(self):
        """The two halves asserted against EACH OTHER, so they cannot drift apart again unnoticed."""
        for platform in ("posix", "nt"):
            with self.subTest(platform=platform):
                self._forced_platform(platform)
                advertised = "agent" in C.permission_modes_for_capabilities(
                    BASE_PERMISSION_CAPABILITIES,
                )
                adapter = self._adapter()
                adapter._rpc = _ProbeRpc({"status": "ready"})
                adapter._boundary = adapter._boundary_for_mode("agent")
                try:
                    adapter._probe_runtime_catalog()
                    admitted = True
                except C.CodexAdapterError as error:
                    self.assertEqual(error.fields.get("sandbox_readiness"), "unmeasured")
                    admitted = False
                self.assertEqual(advertised, admitted)

    def test_the_read_only_modes_are_advertised_on_every_platform(self):
        # The non-vacuity guard: the readiness gate closes ``agent`` alone, exactly as
        # ``_assert_sandbox_containment`` does, rather than reporting the build wholly undrivable.
        for platform in ("posix", "nt"):
            with self.subTest(platform=platform):
                self._forced_platform(platform)
                modes = C.permission_modes_for_capabilities(BASE_PERMISSION_CAPABILITIES)
                self.assertEqual(["plan", "ask"], [m for m in modes if m in ("plan", "ask")])

    def test_the_installed_descriptor_names_the_readiness_probe_as_the_reason(self):
        """A warning that blamed the post-hook where the platform is at fault would misdirect the fix."""
        capable = {
            "missing_methods": [], "pre_tool_command_hook": True, "bounded_read_access": True,
            "post_tool_command_hook": True, "read_only_fields": [], "workspace_write_fields": [],
        }
        original = C.schema_capabilities_from_installed
        self.addCleanup(setattr, C, "schema_capabilities_from_installed", original)
        C.schema_capabilities_from_installed = lambda *_args, **_kwargs: dict(capable)
        self._forced_platform("posix")
        descriptor = C.installed_capability("codex")
        self.assertNotIn("agent", descriptor["permission_modes"])
        blamed = " ".join(descriptor["warnings"])
        self.assertIn("sandbox readiness probe", blamed)
        self.assertNotIn("PostToolUse", blamed)

    def test_the_installed_descriptor_still_blames_the_post_hook_when_that_is_the_fault(self):
        capable = {
            "missing_methods": [], "pre_tool_command_hook": True, "bounded_read_access": True,
            "post_tool_command_hook": False, "read_only_fields": [], "workspace_write_fields": [],
        }
        original = C.schema_capabilities_from_installed
        self.addCleanup(setattr, C, "schema_capabilities_from_installed", original)
        C.schema_capabilities_from_installed = lambda *_args, **_kwargs: dict(capable)
        self._forced_platform("nt")
        descriptor = C.installed_capability("codex")
        self.assertNotIn("agent", descriptor["permission_modes"])
        self.assertIn("PostToolUse", " ".join(descriptor["warnings"]))

    # --- pre-hook registration is measured, not assumed ----------------------------------------------

    def test_pre_hook_registration_is_recorded_from_the_live_hooks_list(self):
        adapter = self._adapter()
        self.assertFalse(adapter.containment_status()["pre_tool_use_hook"]["registered"])
        adapter._rpc = _StubRpc(_registered_hooks_response())
        adapter._verify_policy_hook(str(REPO_ROOT))
        self.assertTrue(adapter.containment_status()["pre_tool_use_hook"]["registered"])

    def test_missing_pre_hook_registration_denies_and_stays_unregistered(self):
        adapter = self._adapter()
        adapter._rpc = _StubRpc({"data": []})
        with self.assertRaises(C.CodexAdapterError) as ctx:
            adapter._verify_policy_hook(str(REPO_ROOT))
        self.assertEqual(ctx.exception.code, C.DENIED_POLICY_GATE_UNAVAILABLE)
        self.assertFalse(adapter.containment_status()["pre_tool_use_hook"]["registered"])

    def test_pre_hook_support_is_reported_from_the_measured_schema_probe(self):
        adapter = self._adapter()
        self.assertIsNone(adapter.containment_status()["pre_tool_use_hook"]["supported"])
        adapter._schema_capabilities = {"pre_tool_command_hook": True}
        self.assertTrue(adapter.containment_status()["pre_tool_use_hook"]["supported"])


if __name__ == "__main__":
    unittest.main()
