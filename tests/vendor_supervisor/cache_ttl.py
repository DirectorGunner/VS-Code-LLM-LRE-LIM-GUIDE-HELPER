"""Static test mixins for vendor_supervisor_integration."""

from __future__ import annotations

from tests.vendor_supervisor.support import (
    REPO_ROOT,
    mock,
)
from kaizen_components.workspace_allocation import (
    allocate_test_component,
    cleanup_test_component,
    cleanup_test_context,
    resolve_test_context,
)


def _isolated_supervisor(test, supervisor_type):
    context = resolve_test_context(REPO_ROOT)
    if context.outer:
        test.addCleanup(cleanup_test_context, context)
    repo_root = allocate_test_component(context, "repositories", "vendor-supervisor-")
    test.addCleanup(cleanup_test_component, context, repo_root)
    supervisor = supervisor_type(repo_root=repo_root, workspace_root=repo_root)
    test.addCleanup(supervisor.shutdown)
    return supervisor


class CapabilityCacheTtlTestPart1:
    @classmethod
    def setUpClass(cls) -> None:
        from kaizen_components.orchestration.supervisor import Supervisor

        cls._target_snapshot_persistence_patch = mock.patch.object(
            Supervisor, "_persist_provider_target_capabilities", autospec=True,
        )
        cls._target_snapshot_persistence_block = cls._target_snapshot_persistence_patch.start()
        cls.addClassCleanup(cls._target_snapshot_persistence_patch.stop)

    @staticmethod
    def _catalog(model_id: str) -> list[dict]:
        return [{"id": "claude", "models": [{"id": model_id}]}]

    def test_capabilities_refresh_is_explicit_and_ttl_boundary_uses_startup_catalog(self) -> None:
        # ARC-039/040 landed contract (see supervisor._handle_session_capabilities / _refresh_capabilities
        # and the authoritative force/TTL tests in tests/test_supervisor.py):
        #   * refresh:false WITHIN the catalog TTL serves the cache and never builds.
        #   * refresh:false AT/PAST the TTL on a pre-boot supervisor synchronously rebuilds (no args).
        #   * refresh:true WITHIN the TTL serves instantly and short-circuits the probe pass -- no build --
        #     UNLESS force:true bypasses the fresh-gate.
        #   * force is meaningful only with refresh:true; {force:true} alone never refreshes.
        from kaizen_components.orchestration import supervisor as supervisor_module
        from kaizen_components.orchestration.claude_worker_protocol import MODEL_CATALOG_TTL_SECONDS
        from kaizen_components.orchestration.supervisor import Supervisor

        self.assertEqual(MODEL_CATALOG_TTL_SECONDS, 300)

        sup = _isolated_supervisor(self, Supervisor)
        sup._capabilities = self._catalog("cached")
        sup._capabilities_built_at = 10.0

        # Within TTL (309.999 - 10.0 = 299.999 < 300), refresh:false serves the cache with no build.
        with mock.patch.object(supervisor_module.time, "monotonic", return_value=309.999), \
             mock.patch.object(sup, "_build_capabilities", side_effect=AssertionError("early rebuild")):
            cached = sup._handle_session_capabilities({})
        self.assertEqual(cached["engines"][0]["models"][0]["id"], "cached")

        # At the TTL boundary (310.0 - 10.0 = 300.0 >= 300) on a pre-boot supervisor, refresh:false
        # synchronously rebuilds via _build_capabilities() (no args) and restamps _capabilities_built_at.
        with mock.patch.object(supervisor_module.time, "monotonic", side_effect=[310.0, 311.0]), \
             mock.patch.object(sup, "_build_capabilities", return_value=self._catalog("ttl")) as build:
            ttl = sup._handle_session_capabilities({})
        build.assert_called_once_with()
        self.assertEqual(ttl["engines"][0]["models"][0]["id"], "ttl")
        self.assertEqual(sup._capabilities_built_at, 311.0)

        # refresh:true WITHIN the TTL (312.0 - 311.0 = 1.0 < 300) short-circuits the probe pass: it serves
        # the fresh cache instantly and never builds. The pass runs on a leader thread only past the TTL.
        with mock.patch.object(supervisor_module.time, "monotonic", side_effect=[312.0, 313.0]), \
             mock.patch.object(sup, "_build_capabilities", side_effect=AssertionError("probe on fresh TTL")) as build:
            fresh = sup._handle_session_capabilities({"refresh": True})
        build.assert_not_called()
        self.assertEqual(fresh["engines"][0]["models"][0]["id"], "ttl")

        # force:true (only meaningful with refresh:true) bypasses the fresh-gate: the handler delegates to
        # _refresh_capabilities(force=True), which runs the real probe pass even against a within-TTL snapshot.
        with mock.patch.object(sup, "_refresh_capabilities") as refresh:
            forced = sup._handle_session_capabilities({"refresh": True, "force": True})
        refresh.assert_called_once_with(force=True)
        self.assertEqual(forced["engines"][0]["models"][0]["id"], "ttl")

        # {force:true} without refresh:true is inert -- a plain read never probes.
        with mock.patch.object(sup, "_refresh_capabilities", side_effect=AssertionError("refresh on force-only")) as refresh, \
             mock.patch.object(supervisor_module.time, "monotonic", return_value=313.5), \
             mock.patch.object(sup, "_build_capabilities", side_effect=AssertionError("build on force-only")):
            force_only = sup._handle_session_capabilities({"force": True})
        refresh.assert_not_called()
        self.assertEqual(force_only["engines"][0]["models"][0]["id"], "ttl")

        # Direct force:true probe pass on the pre-boot supervisor actually rebuilds (bypassing the fresh-gate),
        # confirming force drives the build rather than merely serving stale truth.
        from kaizen_components import capability_snapshots

        target_writes_before = self._target_snapshot_persistence_block.call_count
        with mock.patch.object(
                 capability_snapshots, "upsert_provider_target_snapshot",
                 side_effect=AssertionError("production provider-target persistence reached"),
             ) as target_snapshot_write, \
             mock.patch.object(sup, "_build_capabilities", return_value=self._catalog("forced")) as build, \
             mock.patch.object(sup, "_merge_capability_diff", side_effect=lambda served, probed: (probed, {"claude"})), \
             mock.patch.object(sup, "log"):
            sup._refresh_capabilities(wait=True, force=True)
        build.assert_called_once_with(refresh_claude_catalog=True)
        target_snapshot_write.assert_not_called()
        # The forced pass spawns provider-target discovery on its own daemon thread, and wait=True
        # joins only the leader's refresh event -- so the persistence call is ordered AFTER this
        # returns, not before it. Poll for the side effect instead of racing it.
        import time as _time

        deadline = _time.monotonic() + 10.0
        while (self._target_snapshot_persistence_block.call_count <= target_writes_before
               and _time.monotonic() < deadline):
            _time.sleep(0.02)
        self.assertEqual(
            self._target_snapshot_persistence_block.call_count,
            target_writes_before + 1,
            "the forced pass must persist provider-target capabilities exactly once",
        )
        self.assertEqual(sup._capabilities[0]["models"][0]["id"], "forced")

    def test_start_gate_cache_read_enforces_the_same_exact_ttl_boundary(self) -> None:
        from kaizen_components.orchestration import supervisor as supervisor_module
        from kaizen_components.orchestration.supervisor import Supervisor

        sup = _isolated_supervisor(self, Supervisor)
        sup._capabilities = self._catalog("cached")
        sup._capabilities_built_at = 10.0
        with mock.patch.object(supervisor_module.time, "monotonic", return_value=309.999), \
             mock.patch.object(sup, "_build_capabilities", side_effect=AssertionError("early rebuild")):
            cached = sup._capability_for_engine("claude")
        self.assertEqual(cached["models"][0]["id"], "cached")

        with mock.patch.object(supervisor_module.time, "monotonic", side_effect=[310.0, 311.0]), \
             mock.patch.object(sup, "_build_capabilities", return_value=self._catalog("ttl")) as build:
            ttl = sup._capability_for_engine("claude")
        build.assert_called_once_with()
        self.assertEqual(ttl["models"][0]["id"], "ttl")
        self.assertEqual(sup._capabilities_built_at, 311.0)

class AdapterConstructionBranchTestPart1:
    def _snapshot(self, engine: str):
        from kaizen_components.orchestration import policy

        return policy.build_policy_snapshot(
            engine=engine,
            permission_mode="ask",
            workspace_root=str(REPO_ROOT),
            designated_write_roots=[],
            rules=[],
            protected_paths=[],
            vendor_config_paths=[],
        )

    def test_vendor_constructor_kwargs_are_engine_specific(self) -> None:
        from kaizen_components.orchestration import policy
        from kaizen_components.orchestration import adapters
        from kaizen_components.orchestration.supervisor import Supervisor

        sup = _isolated_supervisor(self, Supervisor)
        fake_codex = mock.Mock()
        with mock.patch.object(adapters, "create_adapter", return_value=fake_codex) as create:
            codex_adapter = sup._build_driven_adapter(
                "preflight-codex",
                {"engine_name": "codex", "model": "must-not-pass", "max_turns": 7,
                 "approval_timeout": 9.0, "tools": {"bad": object()}},
                snapshot=self._snapshot("codex"),
                recorder_override=lambda _event: None,
            )
        args, kwargs = create.call_args
        self.assertEqual(args[0], "codex")
        self.assertIsInstance(args[1], policy.PolicyEngine)
        self.assertNotIn("model", kwargs)
        self.assertNotIn("max_turns", kwargs)
        self.assertNotIn("tools", kwargs)
        self.assertIn("codex_home", kwargs)
        self.assertIn("env", kwargs)
        sup._cleanup_vendor_runtime(codex_adapter)

        fake_claude = mock.Mock()
        with mock.patch.object(adapters, "create_adapter", return_value=fake_claude) as create:
            claude_adapter = sup._build_driven_adapter(
                "preflight-claude",
                {"engine_name": "claude", "model": "must-not-pass", "max_turns": 7,
                 "approval_timeout": 9.0, "tools": {"bad": object()}},
                snapshot=self._snapshot("claude"),
                recorder_override=lambda _event: None,
            )
        args, kwargs = create.call_args
        self.assertEqual(args, ("claude",))
        self.assertNotIn("model", kwargs)
        self.assertNotIn("max_turns", kwargs)
        self.assertNotIn("tools", kwargs)
        self.assertNotIn("codex_home", kwargs)
        self.assertIn("env", kwargs)
        self.assertEqual(kwargs["workspace_root"], sup.repo_root)
        self.assertEqual(kwargs["runtime_root"], sup.repo_root)
        sup._cleanup_vendor_runtime(claude_adapter)
