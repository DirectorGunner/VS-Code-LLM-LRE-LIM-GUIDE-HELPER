"""Static test mixins for supervisor."""

from __future__ import annotations

from tests._supervisor_support import (
    Path,
    json,
    mock,
    shutil,
    supervisor_module,
    tempfile,
    threading,
)
class ProgressiveCapabilityBootTestPart3:

    def test_each_engine_publishes_incrementally_and_emits_completion_in_probe_order(self) -> None:
        # fix F3 #1 per-engine incremental publish: each probe merges its descriptor under the cache lock
        # the moment it completes and emits its diff + completion stages THEN. The local catalog publishes
        # without waiting on the vendor join slices, and the per-engine diff codes appear in completion order.
        sup = self.supervisor
        release_codex = threading.Event()
        release_claude = threading.Event()
        local_published = threading.Event()
        codex_published = threading.Event()
        claude_published = threading.Event()
        logs: list[str] = []

        def log(line: str) -> None:
            logs.append(line)
            if "CAPABILITY_DIFF_LOCAL_LLM" in line:
                local_published.set()
            elif "CAPABILITY_DIFF_CODEX" in line:
                codex_published.set()
            elif "CAPABILITY_DIFF_CLAUDE" in line:
                claude_published.set()

        def codex():
            self.assertTrue(release_codex.wait(10.0))
            return {"id": "codex", "availability": {"state": "unavailable"}, "drivable": False}

        def claude(*, refresh_catalog=False):
            self.assertTrue(release_claude.wait(10.0))
            return {"id": "claude", "availability": {"state": "unavailable"}, "drivable": False}

        done = threading.Event()

        def run_build() -> None:
            sup._build_capabilities(refresh_claude_catalog=True)
            done.set()

        with mock.patch.object(sup, "_local_llm_capability", return_value=self._local_descriptor()), \
                mock.patch.object(sup, "_codex_capability", side_effect=codex), \
                mock.patch.object(sup, "_claude_capability", side_effect=claude), \
                mock.patch.object(sup, "_claude_endpoint_changed", return_value=True), \
                mock.patch.object(sup, "_persist_capability_snapshots"), \
                mock.patch.object(sup, "log", side_effect=log):
            worker = threading.Thread(target=run_build, daemon=True)
            worker.start()
            # The local publish lands while BOTH vendor probes are still in flight (~2s target, not ~7s).
            self.assertTrue(local_published.wait(2.0), "the local catalog publish waited on the vendor joins")
            self.assertFalse(codex_published.is_set())
            self.assertFalse(claude_published.is_set())
            with sup._capabilities_lock:
                by_id = {item["id"]: item for item in sup._capabilities or []}
            self.assertTrue(by_id["local_llm"]["drivable"])
            self.assertEqual([model["id"] for model in by_id["local_llm"]["models"]], ["local-model"])
            self.assertNotIn("codex", by_id, "an unfinished vendor probe must not invent a published entry")
            release_codex.set()
            self.assertTrue(codex_published.wait(2.0))
            self.assertFalse(claude_published.is_set())
            release_claude.set()
            self.assertTrue(claude_published.wait(2.0))
            self.assertTrue(done.wait(5.0))
            worker.join(2.0)

        diff_codes = [
            line.split("code=", 1)[1].split()[0]
            for line in logs
            if "scope=capability-refresh" in line and "stage=diff" in line and "state=finish" in line
        ]
        self.assertEqual(
            [code for code in diff_codes if code != "CAPABILITY_DIFF_NONE"],
            ["CAPABILITY_DIFF_LOCAL_LLM", "CAPABILITY_DIFF_CODEX", "CAPABILITY_DIFF_CLAUDE"],
        )
        completions = [
            line for line in logs
            if "scope=capability-refresh" in line and "stage=completion" in line and "state=finish" in line
        ]
        self.assertGreaterEqual(len(completions), 3, "each engine publish emits its own completion stage")

    def test_forced_refresh_coalescing_into_an_unforced_pass_rearms_one_forced_reprobe(self) -> None:
        # fix F3 #2 force-bit carry: a forced refresh coalescing into an in-flight UNFORCED pass must not
        # lose its force bit -- exactly ONE forced re-probe re-arms after that pass releases. The re-armed
        # pass runs against the TTL the first pass just stamped, proving force bypasses the fresh gate in
        # this ordering too (fix F3 #3).
        sup = self.supervisor
        sup._capabilities = self._complete_catalog()
        sup._capabilities_built_at = 0.0  # stale: the unforced pass genuinely runs
        sup._booted = True
        entered = threading.Event()
        release = threading.Event()
        second_build = threading.Event()
        build_calls: list[bool] = []
        target_probe_ran = threading.Event()

        def build(*, refresh_claude_catalog=False):
            build_calls.append(True)
            if len(build_calls) == 1:
                entered.set()
                self.assertTrue(release.wait(5.0))
            else:
                second_build.set()
            return self._complete_catalog()

        with mock.patch.object(sup, "_build_capabilities", side_effect=build), \
                mock.patch.object(sup, "_refresh_provider_target_capabilities", side_effect=target_probe_ran.set) as targets, \
                mock.patch.object(sup, "log"):
            sup._refresh_capabilities(force=False)  # leader: unforced pass, parked inside build
            self.assertTrue(entered.wait(2.0))
            sup._refresh_capabilities(force=True)  # follower: the force bit must carry, not drop
            self.assertTrue(sup._capabilities_refresh_force_pending)
            release.set()
            self.assertTrue(second_build.wait(5.0), "no forced re-probe re-armed after the unforced pass")
            self.assertTrue(target_probe_ran.wait(5.0), "the re-armed pass must be FORCED (provider-target lane)")
            deadline = supervisor_module.time.monotonic() + 5.0
            while supervisor_module.time.monotonic() < deadline and sup._capabilities_refresh_event is not None:
                supervisor_module.time.sleep(0.01)
            self.assertIsNone(sup._capabilities_refresh_event)
        self.assertEqual(len(build_calls), 2, "exactly one forced re-probe, not zero and not a storm")
        targets.assert_called_once()
        self.assertFalse(sup._capabilities_refresh_force_pending)

    def test_forced_refresh_coalescing_into_a_forced_pass_rearms_nothing(self) -> None:
        # fix F3 #2: a forced request coalescing into an already-FORCED in-flight pass is satisfied by that
        # pass -- no second pass re-arms.
        sup = self.supervisor
        sup._capabilities = self._complete_catalog()
        sup._capabilities_built_at = 0.0
        sup._booted = True
        entered = threading.Event()
        release = threading.Event()
        build_calls: list[bool] = []

        def build(*, refresh_claude_catalog=False):
            build_calls.append(True)
            entered.set()
            self.assertTrue(release.wait(5.0))
            return self._complete_catalog()

        with mock.patch.object(sup, "_build_capabilities", side_effect=build), \
                mock.patch.object(sup, "_refresh_provider_target_capabilities"), \
                mock.patch.object(sup, "log"):
            sup._refresh_capabilities(force=True)
            self.assertTrue(entered.wait(2.0))
            sup._refresh_capabilities(force=True)  # coalesces into the forced in-flight pass
            self.assertFalse(sup._capabilities_refresh_force_pending)
            release.set()
            deadline = supervisor_module.time.monotonic() + 5.0
            while supervisor_module.time.monotonic() < deadline and sup._capabilities_refresh_event is not None:
                supervisor_module.time.sleep(0.01)
            self.assertIsNone(sup._capabilities_refresh_event)
        self.assertEqual(len(build_calls), 1)

    def test_forced_request_recorded_during_the_fresh_gate_window_still_forces_a_probe(self) -> None:
        # fix F3 #3 ordering: an unforced leader about to TTL-short-circuit consumes a coalesced forced
        # request by re-entering as a FORCED leader -- force bypasses the TTL fresh-gate in ALL orderings.
        sup = self.supervisor
        sup._capabilities = self._complete_catalog()
        sup._capabilities_built_at = supervisor_module.time.monotonic()  # FRESH: unforced short-circuits
        sup._booted = True
        with mock.patch.object(sup, "_build_capabilities", return_value=self._complete_catalog()) as build, \
                mock.patch.object(sup, "_refresh_provider_target_capabilities") as targets, \
                mock.patch.object(sup, "_merge_capability_diff", side_effect=lambda served, probed: (probed, set())), \
                mock.patch.object(sup, "log"):
            # A forced follower recorded its bit during the fresh-gate window of an unforced leader.
            sup._capabilities_refresh_force_pending = True
            sup._refresh_capabilities(wait=True, force=False)
        build.assert_called_once_with(refresh_claude_catalog=True)
        targets.assert_called_once()
        self.assertFalse(sup._capabilities_refresh_force_pending)

    def test_detached_target_probe_does_not_delay_or_demote_late_engine_result(self) -> None:
        # Secondary target discovery cannot delay the main completion lane. An engine probe that publishes
        # after that completion still replaces its pending placeholder.
        sup = self.supervisor
        release_claude = threading.Event()
        release_target = threading.Event()
        target_started = threading.Event()
        claude_persisted = threading.Event()
        pass_done = threading.Event()
        self.addCleanup(release_claude.set)
        self.addCleanup(release_target.set)

        def block_claude(*, refresh_catalog=False):
            self.assertTrue(release_claude.wait(10.0))
            return {
                "id": "claude", "label": "Claude", "drivable": False,
                "availability": {"state": "unavailable", "code": "DENIED_SDK_UNAVAILABLE", "message": ""},
                "models": [], "auth_modes": ["subscription"], "permission_modes": ["plan"], "warnings": [],
            }

        def persist(descriptors) -> None:
            for descriptor in descriptors:
                if descriptor.get("id") == "claude" \
                        and descriptor.get("availability", {}).get("code") == "DENIED_SDK_UNAVAILABLE":
                    claude_persisted.set()

        def run_pass() -> None:
            sup._refresh_capabilities(wait=True, force=True)
            pass_done.set()

        def block_target() -> None:
            target_started.set()
            self.assertTrue(release_target.wait(10.0))

        with mock.patch.object(supervisor_module, "_CAPABILITY_PROBE_JOIN_SECONDS", 0.2), \
                mock.patch.object(sup, "_local_llm_capability", return_value=self._local_descriptor()), \
                mock.patch.object(sup, "_codex_capability", return_value={"id": "codex", "availability": {"state": "unavailable"}, "drivable": False}), \
                mock.patch.object(sup, "_claude_capability", side_effect=block_claude), \
                mock.patch.object(sup, "_claude_endpoint_changed", return_value=True), \
                mock.patch.object(sup, "_persist_capability_snapshots", side_effect=persist), \
                mock.patch.object(sup, "_refresh_provider_target_capabilities", side_effect=block_target), \
                mock.patch.object(sup, "log"):
            worker = threading.Thread(target=run_pass, daemon=True)
            worker.start()
            self.assertTrue(target_started.wait(2.0))
            self.assertTrue(pass_done.wait(5.0), "secondary target discovery delayed main completion")
            release_target.set()
            # The abandoned Claude probe completes after pass-end reconciliation.
            release_claude.set()
            self.assertTrue(claude_persisted.wait(5.0))
            deadline = supervisor_module.time.monotonic() + 5.0
            merged_late = False
            while supervisor_module.time.monotonic() < deadline and not merged_late:
                with sup._capabilities_lock:
                    merged_late = any(
                        item.get("id") == "claude"
                        and item.get("availability", {}).get("code") == "DENIED_SDK_UNAVAILABLE"
                        for item in sup._capabilities or []
                    )
                supervisor_module.time.sleep(0.01)
            self.assertTrue(merged_late, "the late Claude publish never reached the served catalog")
            worker.join(2.0)
            with sup._capabilities_lock:
                by_id = {item["id"]: item for item in sup._capabilities or []}
        self.assertEqual(
            by_id["claude"]["availability"]["code"], "DENIED_SDK_UNAVAILABLE",
            "the pass-end merge demoted a published late result back to 'discovering'",
        )

    def test_stop_mid_pass_abandons_unstarted_probes_and_returns_promptly(self) -> None:
        # fix glue-shutdown / PART B #2: a Stop observed between engines abandons the un-started probes and
        # the pass returns immediately (each un-started engine falls back to its pending/startup descriptor).
        sup = self.supervisor
        sup._stop.set()  # already stopping before the pass starts
        started_names: list[str] = []
        real_thread = supervisor_module.threading.Thread

        def record_thread(*args, **kwargs):
            thread = real_thread(*args, **kwargs)
            if str(kwargs.get("name", "")).startswith("cap-probe-"):
                started_names.append(kwargs["name"])
            return thread

        done = threading.Event()
        result: dict = {}

        def run_pass() -> None:
            with mock.patch.object(sup, "_local_llm_capability", side_effect=AssertionError("probe started while stopping")), \
                    mock.patch.object(sup, "_codex_capability", side_effect=AssertionError("probe started while stopping")), \
                    mock.patch.object(sup, "_claude_capability", side_effect=AssertionError("probe started while stopping")), \
                    mock.patch.object(sup, "_claude_endpoint_changed", return_value=True), \
                    mock.patch.object(supervisor_module.threading, "Thread", side_effect=record_thread), \
                    mock.patch.object(sup, "_persist_capability_snapshots"), \
                    mock.patch.object(sup, "log"):
                result["catalog"] = {item["id"]: item for item in sup._build_capabilities(refresh_claude_catalog=True)}
            done.set()

        worker = threading.Thread(target=run_pass)
        worker.start()
        self.assertTrue(done.wait(2.0), "a stop mid-pass must let _build_capabilities return promptly")
        self.assertEqual(started_names, [], "no cap-probe-* thread starts once stop is set")
        self.assertEqual(set(result["catalog"]), {"local_llm", "codex", "claude"})
        self.assertEqual(result["catalog"]["claude"]["availability"]["state"], "discovering")

class StatusFeedRingTestPart1:

    def setUp(self) -> None:
        self.root = Path(tempfile.mkdtemp(prefix="kaizen-status-feed-"))
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        self.supervisor = supervisor_module.Supervisor(self.root)
        self.addCleanup(self._close)

    def _close(self) -> None:
        self.supervisor._booted = False
        self.supervisor.shutdown()

    def test_stage_start_and_finish_append_monotonic_sanitized_ring_entries(self) -> None:
        sup = self.supervisor
        started = sup._stage_start("capability-refresh", "snapshot")
        sup._stage_finish("capability-refresh", "snapshot", started, "OK")
        # Prose codes are rejected by the _progress_code sanitizer -> UNKNOWN (ids + params only).
        started2 = sup._stage_start("turn:run-1", "envelope")
        sup._stage_finish("turn:run-1", "envelope", started2, "not a machine code")
        entries = list(sup._progress_ring)
        self.assertEqual([e["seq"] for e in entries], [1, 2, 3, 4], "seq is monotonically increasing")
        self.assertEqual(
            [(e["scope"], e["stage"], e["state"], e["code"]) for e in entries],
            [
                ("capability-refresh", "snapshot", "start", "IN_PROGRESS"),
                ("capability-refresh", "snapshot", "finish", "OK"),
                ("turn:run-1", "envelope", "start", "IN_PROGRESS"),
                ("turn:run-1", "envelope", "finish", "UNKNOWN"),  # prose is never relayed
            ],
        )
        self.assertTrue(all("elapsed_ms" in e and "at" in e for e in entries))
        # No prose leaks into the sanitized code column.
        self.assertNotIn("not a machine code", json.dumps(entries))

    def test_status_payload_since_filters_and_reports_current_seq(self) -> None:
        sup = self.supervisor
        for _ in range(3):
            started = sup._stage_start("daemon-start", "core")
            sup._stage_finish("daemon-start", "core", started, "OK")
        full = sup.status_payload()
        self.assertEqual(full["progress_seq"], 6)
        self.assertEqual([e["seq"] for e in full["progress"]], [1, 2, 3, 4, 5, 6])
        # A caller advancing its cursor gets only the newer entries.
        tail = sup.status_payload(since=4)
        self.assertEqual([e["seq"] for e in tail["progress"]], [5, 6])
        self.assertEqual(tail["progress_seq"], 6)
        # since at or beyond the head returns an empty delta but still the max seq.
        empty = sup.status_payload(since=6)
        self.assertEqual(empty["progress"], [])
        self.assertEqual(empty["progress_seq"], 6)

    def test_status_op_coerces_the_since_argument(self) -> None:
        sup = self.supervisor
        started = sup._stage_start("daemon-start", "core")
        sup._stage_finish("daemon-start", "core", started, "OK")
        # A bad/negative/boolean since is coerced to 0 (full replay) rather than crashing the status op.
        for bad in (None, -1, True, "3"):
            resp = sup._handle_control({"op": "status", "args": {"since": bad}})
            self.assertEqual([e["seq"] for e in resp["progress"]], [1, 2])
        resp = sup._handle_control({"op": "status", "args": {"since": 1}})
        self.assertEqual([e["seq"] for e in resp["progress"]], [2])

    def test_ring_is_bounded_and_drops_oldest_while_seq_keeps_climbing(self) -> None:
        sup = self.supervisor
        for _ in range(150):
            started = sup._stage_start("capability-refresh", "snapshot")
            sup._stage_finish("capability-refresh", "snapshot", started, "OK")
        # 300 appends into a maxlen-200 ring: the oldest are gone but seq never rewinds.
        self.assertEqual(len(sup._progress_ring), 200)
        seqs = [e["seq"] for e in sup._progress_ring]
        self.assertEqual(seqs[0], 101)
        self.assertEqual(seqs[-1], 300)
        self.assertEqual(sup.status_payload()["progress_seq"], 300)

    def test_materialize_capabilities_brackets_the_snapshot_write(self) -> None:
        sup = self.supervisor
        with mock.patch.object(sup, "_persist_capability_snapshots") as persist:
            sup._materialize_capabilities([{"id": "local_llm", "drivable": True}])
        persist.assert_called_once()
        pairs = [(e["scope"], e["stage"], e["state"]) for e in sup._progress_ring]
        self.assertIn(("capability-refresh", "snapshot", "start"), pairs)
        self.assertIn(("capability-refresh", "snapshot", "finish"), pairs)

    def test_snapshot_write_bracket_finishes_with_failure_code_and_reraises(self) -> None:
        sup = self.supervisor
        with mock.patch.object(sup, "_persist_capability_snapshots", side_effect=RuntimeError("boom")):
            with self.assertRaises(RuntimeError):
                sup._materialize_capabilities([{"id": "local_llm", "drivable": True}])
        finish = [e for e in sup._progress_ring if e["stage"] == "snapshot" and e["state"] == "finish"]
        self.assertEqual([e["code"] for e in finish], ["ERROR_SNAPSHOT_PERSIST"])

    def test_invalid_turn_envelope_records_a_turn_scope_bracket(self) -> None:
        sup = self.supervisor
        # An invalid envelope is denied before any session lookup, but its deterministic envelope step is
        # still recorded under turn:<agent_run_id> so the composer strip sees the rejected turn.
        denial = sup._handle_session_turn({"agent_run_id": "", "prompt": "hi"})
        self.assertEqual(denial["status"], "DENIED")
        entries = [(e["scope"], e["stage"], e["state"], e["code"]) for e in sup._progress_ring]
        self.assertEqual(
            entries,
            [
                ("turn:", "envelope", "start", "IN_PROGRESS"),
                ("turn:", "envelope", "finish", denial["code"]),
            ],
        )
