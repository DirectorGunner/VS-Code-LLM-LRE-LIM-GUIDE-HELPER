"""Static test mixins for supervisor."""

from __future__ import annotations

from tests._supervisor_support import (
    mock,
    supervisor_module,
    threading,
)
class ProgressiveCapabilityBootTestPart2:

    def test_claude_post_target_failures_preserve_proven_runtime_readiness(self) -> None:
        from kaizen_components.orchestration.adapters import claude_sdk

        sup = self.supervisor
        target = mock.Mock(command=("node", "worker.js"))
        unavailable = {"id": "claude", "drivable": False}
        with mock.patch.object(sup, "_frozen_claude_provider_target", return_value=target), \
                mock.patch.object(claude_sdk, "unavailable_capability", return_value=unavailable) as build:
            sup._gate_domains = {}
            sup._model_io_status = {"code": "DENIED_MODEL_IO_PERSISTENCE"}
            sup._claude_capability()
            build.assert_called_once_with("DENIED_MODEL_IO_PERSISTENCE", runtime_ready=True)

        sup._gate_domains = {"model_provider_writes": {"evaluated": True, "ready": True}}
        snapshot = mock.Mock()
        with mock.patch.object(sup, "_frozen_claude_provider_target", return_value=target), \
                mock.patch.object(sup, "_build_session_snapshot", return_value=snapshot), \
                mock.patch.object(sup, "_open_claude_capability_probe", side_effect=RuntimeError("record plane")), \
                mock.patch.object(claude_sdk, "unavailable_capability", return_value=unavailable) as build, \
                mock.patch.object(sup, "log"):
            sup._claude_capability()
            build.assert_called_once_with("DENIED_MODEL_IO_PERSISTENCE", runtime_ready=True)

        with mock.patch.object(sup, "_frozen_claude_provider_target", return_value=target), \
                mock.patch.object(sup, "_build_session_snapshot", return_value=snapshot), \
                mock.patch.object(sup, "_open_claude_capability_probe", return_value=("session", "run")), \
                mock.patch.object(sup, "_context_manifest_inputs", return_value={}), \
                mock.patch.object(sup, "_finalize_claude_capability_probe") as finalize, \
                mock.patch.object(claude_sdk, "probe_capability", side_effect=RuntimeError("provider")), \
                mock.patch.object(claude_sdk, "unavailable_capability", return_value=unavailable) as build, \
                mock.patch.object(sup, "log"):
            sup._claude_capability()
            build.assert_called_once_with("DENIED_SDK_UNAVAILABLE", runtime_ready=True)
        finalize.assert_called_once_with("session", "run", "failed")

    def test_explicit_refresh_serves_snapshot_instantly_while_background_pass_runs(self) -> None:
        # ARC-040: refresh:true returns the served snapshot IMMEDIATELY and runs the probe pass on a
        # background leader thread; it never gates the caller. A stale snapshot triggers one coalesced
        # concurrent probe pass; the follower coalesces onto the same pass (build runs once).
        sup = self.supervisor
        initial = [
            {"id": "local_llm", "drivable": True, "availability": {"state": "available"}},
            sup._vendor_pending_capability("codex"),
            sup._vendor_pending_capability("claude"),
        ]
        sup._capabilities = initial
        # Stale (older than the catalog TTL) so the background probe actually runs rather than short-circuiting.
        sup._capabilities_built_at = supervisor_module.time.monotonic() - (
            supervisor_module.MODEL_CATALOG_TTL_SECONDS + 1.0
        )
        sup._booted = True
        entered = threading.Event()
        release = threading.Event()
        outputs: list[dict] = []
        errors: list[BaseException] = []

        def build(*, refresh_claude_catalog=False):
            self.assertTrue(refresh_claude_catalog)
            entered.set()
            self.assertTrue(release.wait(2.0))
            return self._complete_catalog()

        def refresh() -> None:
            try:
                outputs.append(sup._handle_session_capabilities({"refresh": True}))
            except BaseException as error:  # noqa: BLE001 -- thread failures reach the assertion
                errors.append(error)

        with mock.patch.object(sup, "_build_capabilities", side_effect=build) as build_mock, \
                mock.patch.object(sup, "_merge_capability_diff", side_effect=lambda served, probed: (probed, {"local_llm", "codex", "claude"})), \
                mock.patch.object(sup, "log"):
            # The refresh:true caller returns immediately with the SERVED snapshot -- it does not block
            # on the probe (which is stuck on release). If it blocked, this join would time out.
            leader = threading.Thread(target=refresh)
            leader.start()
            leader.join(1.0)
            self.assertFalse(leader.is_alive(), "refresh:true blocked the caller on the background probe")
            self.assertEqual(len(outputs), 1)
            self.assertTrue(outputs[0]["engines"][0]["drivable"])
            self.assertEqual(outputs[0]["engines"][1]["availability"]["state"], "discovering")
            # The background pass is now running the probe.
            self.assertTrue(entered.wait(1.0))

            # A second refresh:true while the pass runs coalesces (no second build); it too returns instantly.
            second_out: list[dict] = []
            second = threading.Thread(target=lambda: second_out.append(sup._handle_session_capabilities({"refresh": True})))
            second.start()
            second.join(1.0)
            self.assertFalse(second.is_alive(), "coalesced refresh:true blocked the caller")

            # A plain read stays available while the vendor probe runs.
            read_result: list[dict] = []
            read_done = threading.Event()

            def read_cached() -> None:
                read_result.append(sup._handle_session_capabilities({}))
                read_done.set()

            reader = threading.Thread(target=read_cached)
            reader.start()
            self.assertTrue(read_done.wait(0.5), "cached local read blocked behind vendor refresh")
            self.assertTrue(read_result[0]["engines"][0]["drivable"])
            self.assertEqual(read_result[0]["engines"][1]["availability"]["state"], "discovering")
            release.set()
            for thread in (reader,):
                thread.join(2.0)
                self.assertFalse(thread.is_alive())
            # Let the background pass finish publishing the diffed catalog.
            deadline = supervisor_module.time.monotonic() + 2.0
            while supervisor_module.time.monotonic() < deadline:
                with sup._capabilities_lock:
                    if sup._capabilities == self._complete_catalog():
                        break

        self.assertEqual(errors, [])
        build_mock.assert_called_once_with(refresh_claude_catalog=True)
        with sup._capabilities_lock:
            self.assertEqual(sup._capabilities, self._complete_catalog())

    def test_first_ordinary_capability_call_coalesces_local_only_and_preserves_vendor_placeholders(self) -> None:
        sup = self.supervisor
        sup._capabilities = sup._materialize_capabilities([
            self._startup_local_descriptor(),
            sup._vendor_pending_capability("codex"),
            sup._vendor_pending_capability("claude"),
        ])
        sup._capabilities_built_at = supervisor_module.time.monotonic()
        sup._booted = True
        initial_vendors = sup._public_capability_value(sup._capabilities[1:])
        entered = threading.Event()
        release = threading.Event()
        outputs: list[dict] = []

        def discover() -> dict:
            entered.set()
            self.assertTrue(release.wait(2.0))
            return self._local_descriptor()

        def read() -> None:
            outputs.append(sup._handle_session_capabilities({}))

        with mock.patch.object(sup, "_local_llm_capability", side_effect=discover) as local, \
                mock.patch.object(sup, "_codex_capability", side_effect=AssertionError("Codex probe ran")), \
                mock.patch.object(sup, "_claude_capability", side_effect=AssertionError("Claude probe ran")), \
                mock.patch.object(sup, "_persist_capability_snapshots"), \
                mock.patch.object(sup, "log"):
            leader = threading.Thread(target=read)
            follower = threading.Thread(target=read)
            leader.start()
            self.assertTrue(entered.wait(1.0))
            follower.start()
            release.set()
            leader.join(2.0)
            follower.join(2.0)

        self.assertFalse(leader.is_alive())
        self.assertFalse(follower.is_alive())
        local.assert_called_once_with()
        self.assertEqual(len(outputs), 2)
        for output in outputs:
            self.assertEqual([model["id"] for model in output["engines"][0]["models"]], ["local-model"])
            self.assertEqual(output["engines"][1:], initial_vendors)

    def test_vendor_failure_is_isolated_and_stage_feedback_never_relays_exception_text(self) -> None:
        sup = self.supervisor
        logs: list[str] = []
        claude = {
            "id": "claude",
            "label": "Claude",
            "drivable": True,
            "availability": {"state": "available", "code": None, "message": ""},
            "models": [],
            "auth_modes": ["subscription"],
            "permission_modes": ["plan"],
            "warnings": [],
        }
        with mock.patch.object(sup, "_local_llm_capability", return_value=self._local_descriptor()), \
                mock.patch.object(sup, "_codex_capability", side_effect=RuntimeError("provider stderr payload SECRET")), \
                mock.patch.object(sup, "_claude_capability", return_value=claude), \
                mock.patch.object(sup, "_persist_capability_snapshots"), \
                mock.patch.object(sup, "log", side_effect=logs.append):
            catalog = {item["id"]: item for item in sup._build_capabilities()}

        self.assertEqual(catalog["codex"]["availability"]["code"], "DENIED_ENGINE_UNAVAILABLE")
        self.assertFalse(catalog["codex"]["drivable"])
        self.assertTrue(catalog["claude"]["drivable"])
        progress = "\n".join(line for line in logs if line.startswith("progress "))
        self.assertIn("stage=codex state=finish", progress)
        self.assertIn("code=DENIED_ENGINE_UNAVAILABLE", progress)
        self.assertNotIn("SECRET", progress)
        self.assertNotIn("stderr", progress.lower())
        self.assertNotIn("payload", progress.lower())

    def test_shutdown_prevents_new_vendor_refresh(self) -> None:
        sup = self.supervisor
        sup._capabilities = self._complete_catalog()
        sup._capabilities_built_at = supervisor_module.time.monotonic()
        sup._booted = True
        with mock.patch.object(sup, "_quiesce_for_shutdown", return_value=True):
            sup.shutdown()
        with mock.patch.object(sup, "_build_capabilities", side_effect=AssertionError("refresh after shutdown")) as build:
            result = sup._handle_session_capabilities({"refresh": True})
        build.assert_not_called()
        self.assertEqual(result["engines"], self._complete_catalog())

    def test_force_refresh_bypasses_the_ttl_fresh_gate_and_runs_a_probe(self) -> None:
        # fix glue-shutdown / PART A #1: a snapshot fresher than the TTL normally short-circuits the pass, but
        # refresh:true + force:true bypasses that gate and runs a real probe pass (an explicit user-driven
        # discovery must re-probe even a fresh snapshot recorded while a local runtime was down).
        sup = self.supervisor
        sup._capabilities = self._complete_catalog()
        # Fresh: built NOW (well within the TTL) -- without force this would short-circuit.
        sup._capabilities_built_at = supervisor_module.time.monotonic()
        sup._booted = True
        with mock.patch.object(sup, "_build_capabilities", return_value=self._complete_catalog()) as build, \
                mock.patch.object(sup, "_merge_capability_diff", side_effect=lambda served, probed: (probed, set())), \
                mock.patch.object(sup, "log"):
            sup._refresh_capabilities(wait=True, force=True)
        build.assert_called_once_with(refresh_claude_catalog=True)

    def test_ttl_short_circuits_the_refresh_pass_without_force(self) -> None:
        # fix glue-shutdown / PART A #1: the same fresh snapshot WITHOUT force short-circuits -- no probe runs.
        sup = self.supervisor
        sup._capabilities = self._complete_catalog()
        sup._capabilities_built_at = supervisor_module.time.monotonic()
        sup._booted = True
        with mock.patch.object(sup, "_build_capabilities", side_effect=AssertionError("probe ran on fresh TTL")) as build, \
                mock.patch.object(sup, "log"):
            sup._refresh_capabilities(wait=True, force=False)
        build.assert_not_called()

    def test_force_flag_only_takes_effect_with_refresh_true(self) -> None:
        # force is meaningless without refresh:true (a plain read never probes). The handler must not force-run
        # a pass on {force:true} alone.
        sup = self.supervisor
        sup._capabilities = self._complete_catalog()
        sup._capabilities_built_at = supervisor_module.time.monotonic()
        sup._booted = True
        with mock.patch.object(sup, "_refresh_capabilities", side_effect=AssertionError("refresh on force-only")) as refresh:
            sup._handle_session_capabilities({"force": True})
        refresh.assert_not_called()
        with mock.patch.object(sup, "_refresh_capabilities") as refresh:
            sup._handle_session_capabilities({"refresh": True, "force": True})
        refresh.assert_called_once_with(force=True)

    def test_widened_self_heal_reprobes_an_unavailable_local_descriptor_once_per_window(self) -> None:
        # fix glue-shutdown / PART A #2: a persisted-UNAVAILABLE local descriptor is re-probe-eligible on a
        # plain refresh:false poll, rate-limited to one re-probe per window. The 'discovering' pending path is
        # unaffected; a DENIED_PLATFORM_UNAVAILABLE local descriptor now heals within one poll of a runtime coming up.
        sup = self.supervisor
        unavailable = [
            {"id": "local_llm", "drivable": True,
             "availability": {"state": "unavailable", "code": "DENIED_PLATFORM_UNAVAILABLE"}},
            sup._vendor_pending_capability("codex"),
            sup._vendor_pending_capability("claude"),
        ]
        sup._capabilities = [dict(descriptor) for descriptor in unavailable]
        sup._capabilities_built_at = supervisor_module.time.monotonic()
        sup._booted = True
        with mock.patch.object(sup, "_refresh_local_capability") as heal, \
                mock.patch.object(sup, "_hydrate_capabilities_from_snapshot", return_value=None):
            # First refresh:false poll -> one re-probe granted.
            sup._handle_session_capabilities({})
            self.assertEqual(heal.call_count, 1)
            # Second poll within the rate window -> NO second re-probe (rate-limited).
            sup._handle_session_capabilities({})
            self.assertEqual(heal.call_count, 1)
            # Advancing past the window re-arms exactly one more re-probe.
            sup._local_self_heal_reprobe_at -= (supervisor_module._LOCAL_SELF_HEAL_REPROBE_SECONDS + 1.0)
            sup._handle_session_capabilities({})
            self.assertEqual(heal.call_count, 2)

    def test_available_local_descriptor_never_triggers_the_self_heal_reprobe(self) -> None:
        # A healthy (available) local descriptor is neither pending nor unavailable -> no self-heal probe.
        sup = self.supervisor
        sup._capabilities = self._complete_catalog()  # local_llm available
        sup._capabilities_built_at = supervisor_module.time.monotonic()
        sup._booted = True
        with mock.patch.object(sup, "_refresh_local_capability", side_effect=AssertionError("self-heal on healthy local")) as heal, \
                mock.patch.object(sup, "_hydrate_capabilities_from_snapshot", return_value=None):
            sup._handle_session_capabilities({})
        heal.assert_not_called()

    def test_capability_probe_threads_are_daemon_with_bounded_joins_and_late_results_merge(self) -> None:
        # fix glue-shutdown / PART B #1: every cap-probe-* thread is daemon (an abandoned probe can never keep
        # the interpreter alive) and each join is bounded, so a probe parked past the join cap leaves its
        # engine on the pending/startup descriptor rather than crashing on a missing result.
        # fix F3 #1: the outlived probe is NOT discarded. When it finally completes, its result persists and
        # merges into the served catalog (an honest demotion or real models -- never 'discovering' forever).
        sup = self.supervisor
        started: list[threading.Thread] = []
        release = threading.Event()

        def block_claude(*, refresh_catalog=False):
            self.assertTrue(release.wait(10.0), "the late probe release never arrived")
            return {
                "id": "claude", "label": "Claude", "drivable": False,
                "availability": {"state": "unavailable", "code": "DENIED_SDK_UNAVAILABLE", "message": ""},
                "models": [], "auth_modes": ["subscription"], "permission_modes": ["plan"], "warnings": [],
            }

        real_thread = supervisor_module.threading.Thread

        def record_thread(*args, **kwargs):
            thread = real_thread(*args, **kwargs)
            started.append(thread)
            return thread

        late_persisted = threading.Event()

        def persist(descriptors) -> None:
            for descriptor in descriptors:
                if descriptor.get("id") == "claude" \
                        and descriptor.get("availability", {}).get("code") == "DENIED_SDK_UNAVAILABLE":
                    late_persisted.set()

        logs: list[str] = []
        with mock.patch.object(supervisor_module, "_CAPABILITY_PROBE_JOIN_SECONDS", 0.2), \
                mock.patch.object(sup, "_local_llm_capability", return_value=self._local_descriptor()), \
                mock.patch.object(sup, "_codex_capability", return_value={"id": "codex", "availability": {"state": "unavailable"}, "drivable": False}), \
                mock.patch.object(sup, "_claude_capability", side_effect=block_claude), \
                mock.patch.object(sup, "_claude_endpoint_changed", return_value=True), \
                mock.patch.object(sup, "_persist_capability_snapshots", side_effect=persist), \
                mock.patch.object(supervisor_module.threading, "Thread", side_effect=record_thread), \
                mock.patch.object(sup, "log", side_effect=logs.append):
            catalog = {item["id"]: item for item in sup._build_capabilities(refresh_claude_catalog=True)}

            cap_probes = [thread for thread in started if thread.name.startswith("cap-probe-")]
            self.assertEqual({thread.name for thread in cap_probes}, {"cap-probe-local", "cap-probe-codex", "cap-probe-claude"})
            self.assertTrue(all(thread.daemon for thread in cap_probes), "every cap-probe-* thread must be daemon")
            # At the join cap the still-running Claude probe falls back to the honest pending placeholder.
            self.assertEqual(set(catalog), {"local_llm", "codex", "claude"})
            self.assertEqual(catalog["claude"]["availability"]["state"], "discovering")
            self.assertTrue(catalog["local_llm"]["drivable"])

            # Late-result merge and republication: release the outlived probe; its result persists BEFORE the
            # completion emission and replaces the 'discovering' placeholder in the served catalog.
            release.set()
            self.assertTrue(late_persisted.wait(5.0), "the late probe result was never persisted")
            claude_probe = next(thread for thread in cap_probes if thread.name == "cap-probe-claude")
            claude_probe.join(5.0)
            self.assertFalse(claude_probe.is_alive())
            with sup._capabilities_lock:
                by_id = {item["id"]: item for item in sup._capabilities or []}
            self.assertEqual(by_id["claude"]["availability"]["state"], "unavailable")
            self.assertEqual(by_id["claude"]["availability"]["code"], "DENIED_SDK_UNAVAILABLE")
        # The late merge emitted its own capability-refresh diff + completion stages (republication).
        late_diffs = [line for line in logs if "stage=diff" in line and "code=CAPABILITY_DIFF_CLAUDE" in line]
        completions = [
            line for line in logs
            if "scope=capability-refresh" in line and "stage=completion" in line and "state=finish" in line
        ]
        self.assertTrue(late_diffs, "the late merge must emit a per-engine diff stage")
        self.assertTrue(completions, "the late merge must emit a completion stage")
