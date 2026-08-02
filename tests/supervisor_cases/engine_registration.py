"""Static test mixins for supervisor."""

from __future__ import annotations

from tests._supervisor_support import (
    Path,
    REPO_ROOT,
    ThreadingHTTPServer,
    _LocalPlatformHandler,
    _allocate_supervisor_fixture,
    json,
    kaizen,
    mock,
    os,
    shutil,
    supervisor_module,
    sys,
    tempfile,
    threading,
)
class LocalPlatformBackendTestPart1:

    def setUp(self) -> None:
        self.root = _allocate_supervisor_fixture(self, "supervisor_local_platform")
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), _LocalPlatformHandler)
        self.server.daemon_threads = True
        self.server.requests = []
        self.server.ollama_payload = {"models": [{"name": "ollama-exact"}]}
        self.server.ollama_capabilities = ["tools", "thinking", "completion", "vision"]
        self.server.generic_payload = {"data": [{"id": "generic-exact"}]}
        self.server.chat_model = "generic-exact"
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self._stop_server)
        self.base_url = f"http://127.0.0.1:{self.server.server_address[1]}/v1"
        self.supervisor = supervisor_module.Supervisor(self.root)
        self.addCleanup(self.supervisor.shutdown)

    def _stop_server(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=5.0)

    def _environment(self) -> dict[str, str]:
        return {
            "KAIZEN_LLM_BASE_URL": self.base_url,
            "KAIZEN_LLM_API_KEY": "",
            "KAIZEN_OPENAI_COMPAT_BASE_URL": self.base_url,
            "KAIZEN_OPENAI_COMPAT_API_KEY": "generic-secret",
            "KAIZEN_HTTP_RETRIES": "0",
            "KAIZEN_LOCAL_RUNTIME_DEVROOT": str(self.root / "isolated-devroot"),
        }

    def test_installed_ollama_tag_reaches_first_capabilities_without_loaded_process_probe(self) -> None:
        model_id = "hf.co/unsloth/Qwen3.5-9B-GGUF:Q4_K_M"
        self.server.ollama_payload = {"models": [{"name": model_id}]}
        environment = self._environment()
        environment["KAIZEN_OPENAI_COMPAT_BASE_URL"] = ""

        with mock.patch.dict(os.environ, environment, clear=False), \
                mock.patch.object(self.supervisor, "_persist_capability_snapshots"):
            self.supervisor._capabilities = self.supervisor._materialize_capabilities([
                self.supervisor._local_llm_startup_capability(),
                self.supervisor._vendor_pending_capability("codex"),
                self.supervisor._vendor_pending_capability("claude"),
            ])
            self.supervisor._capabilities_built_at = supervisor_module.time.monotonic()
            self.supervisor._loopback = mock.sentinel.loopback
            self.addCleanup(setattr, self.supervisor, "_loopback", None)
            response = self.supervisor._handle_session_capabilities({})

            local = response["engines"][0]
            self.assertEqual([entry["id"] for entry in local["platforms"][0]["models"]], [model_id])
            self.assertEqual([entry["id"] for entry in local["models"]], [model_id])
            self.assertIsNone(local["default_model"])
            self.assertEqual(
                [entry["availability"]["state"] for entry in response["engines"][1:]],
                ["discovering", "discovering"],
            )
            accepted = self.supervisor._validate_profile(
                "local_llm",
                None,
                {"platform": "ollama", "model": model_id, "permission_mode": "ask", "auth_mode": "none"},
                False,
            )
            denied = self.supervisor._validate_profile(
                "local_llm",
                None,
                {"platform": "ollama", "model": f"{model_id}-absent", "permission_mode": "ask"},
                False,
            )

        self.assertEqual(accepted["model"], model_id)
        self.assertEqual(accepted["platform"], "ollama")
        self.assertEqual(accepted["backend_flags"], {
            "completion": True, "thinking": True, "tools": True, "vision": True,
        })
        self.assertEqual(denied["code"], "DENIED_MODEL_UNAVAILABLE")
        self.assertEqual([request[1] for request in self.server.requests], ["/api/tags", "/api/show"])
        self.assertEqual(self.server.requests[1][3], {"model": model_id})

    def test_ollama_detail_failure_preserves_model_with_all_backend_flags_dark(self) -> None:
        self.server.ollama_capabilities = "completion"
        environment = self._environment()
        environment["KAIZEN_OPENAI_COMPAT_BASE_URL"] = ""
        with mock.patch.dict(os.environ, environment, clear=False):
            descriptor = self.supervisor._local_platform_descriptor("ollama", discover=True)
        assert descriptor is not None
        self.assertEqual(descriptor["availability"]["state"], "available")
        self.assertEqual(descriptor["models"][0]["capabilities"], [])
        denied = self.supervisor._validate_profile(
            "local_llm", None,
            {"platform": "ollama", "model": "ollama-exact", "permission_mode": "plan"},
            False,
            capability_override={
                "default_platform": "ollama", "permission_modes": ["plan"],
                "platforms": [descriptor],
            },
        )
        self.assertEqual(denied["code"], "DENIED_MODEL_CAPABILITY_UNAVAILABLE")

    def test_exact_catalog_wire_and_first_turn_keep_the_accepted_generic_binding(self) -> None:
        with mock.patch.dict(os.environ, self._environment(), clear=False):
            capability = self.supervisor._local_llm_capability()
            by_platform = {entry["id"]: entry for entry in capability["platforms"]}
            self.assertEqual([entry["id"] for entry in by_platform["ollama"]["models"]], ["ollama-exact"])
            self.assertEqual([entry["id"] for entry in by_platform["openai_compatible"]["models"]], ["generic-exact"])
            self.assertEqual(by_platform["openai_compatible"]["label"], "llama.cpp")
            self.assertEqual(by_platform["openai_compatible"]["protocol"], "openai_compatible")
            self.assertEqual(capability["models"], by_platform["ollama"]["models"])
            self.assertEqual(capability["availability"], by_platform["ollama"]["availability"])

            self.supervisor._capabilities = [capability]
            self.supervisor._capabilities_built_at = supervisor_module.time.monotonic()
            self.supervisor._booted = True
            wire = self.supervisor._handle_session_capabilities({})["engines"][0]
            self.assertEqual(wire["default_platform"], "ollama")
            expected_keys = {"id", "label", "protocol", "availability", "models", "default_model"}
            self.assertEqual(set(wire["platforms"][0]), expected_keys)
            self.assertEqual(set(wire["platforms"][1]), expected_keys)
            encoded = json.dumps(wire, sort_keys=True)
            self.assertNotIn("generic-secret", encoded)
            self.assertNotIn(self.base_url, encoded)
            self.assertNotIn("endpoint_config_hash", encoded)

            selected = by_platform["openai_compatible"]
            prepared = self.supervisor._prepare_local_provider({
                "platform": "openai_compatible",
                "model": "generic-exact",
                "endpoint_config_hash": selected["_endpoint_config_hash"],
            }, refresh_catalog=False)
            self.assertEqual(prepared["status"], "OK")
            os.environ["KAIZEN_OPENAI_COMPAT_BASE_URL"] = "http://127.0.0.1:1/v1"
            os.environ["KAIZEN_OPENAI_COMPAT_API_KEY"] = "changed-secret"
            response = prepared["provider"]([{"role": "user", "content": "hello"}])

        self.assertEqual(response["model"], "generic-exact")
        generic_get = next(request for request in self.server.requests if request[:2] == ("GET", "/v1/models"))
        chat_post = next(request for request in self.server.requests if request[:2] == ("POST", "/v1/chat/completions"))
        self.assertEqual(generic_get[2], "Bearer generic-secret")
        self.assertEqual(chat_post[2], "Bearer generic-secret")
        self.assertEqual(chat_post[3]["model"], "generic-exact")

    def test_generic_is_omitted_when_unconfigured_and_malformed_catalog_fails_closed(self) -> None:
        environment = self._environment()
        environment["KAIZEN_OPENAI_COMPAT_BASE_URL"] = ""
        with mock.patch.dict(os.environ, environment, clear=False):
            capability = self.supervisor._local_llm_capability()
        self.assertEqual([entry["id"] for entry in capability["platforms"]], ["ollama"])

        self.server.generic_payload = {"data": [{"id": "duplicate"}, {"id": "duplicate"}]}
        with mock.patch.dict(os.environ, self._environment(), clear=False):
            capability = self.supervisor._local_llm_capability()
        generic = capability["platforms"][1]
        self.assertEqual(generic["availability"]["code"], "DENIED_PLATFORM_UNAVAILABLE")
        self.assertEqual(generic["models"], [])

    def test_catalog_count_and_model_id_bounds_match_the_extension_contract(self) -> None:
        def discover(payload: dict) -> dict:
            self.server.generic_payload = payload
            with mock.patch.dict(os.environ, self._environment(), clear=False):
                descriptor = self.supervisor._local_platform_descriptor("openai_compatible", discover=True)
            assert descriptor is not None
            return descriptor

        at_count_limit = discover({"data": [{"id": f"m{index}"} for index in range(256)]})
        over_count_limit = discover({"data": [{"id": f"m{index}"} for index in range(257)]})
        at_id_limit = discover({"data": [{"id": "x" * 256}]})
        over_id_limit = discover({"data": [{"id": "x" * 257}]})

        self.assertEqual(at_count_limit["availability"]["state"], "available")
        self.assertEqual(len(at_count_limit["models"]), 256)
        self.assertEqual(over_count_limit["availability"]["code"], "DENIED_PLATFORM_UNAVAILABLE")
        self.assertEqual(at_id_limit["availability"]["state"], "available")
        self.assertEqual(over_id_limit["availability"]["code"], "DENIED_PLATFORM_UNAVAILABLE")

    def test_local_platform_discovery_probes_both_platforms_concurrently(self) -> None:
        # fix F3 #4: discovery probes the two local platforms CONCURRENTLY, so a dead platform's bounded
        # timeout overlaps the live platform's catalog fetch instead of serializing the local stage.
        sup = self.supervisor
        barrier = threading.Barrier(2, timeout=3.0)

        def descriptor(platform_id, *, discover, managed_only=False):
            self.assertTrue(discover)
            barrier.wait()  # only passes when BOTH platform probes are in flight at once
            return {
                "id": platform_id, "label": platform_id, "protocol": platform_id,
                "availability": {"state": "available", "code": None, "message": ""},
                "models": [], "default_model": None,
            }

        with mock.patch.object(sup, "_local_platform_descriptor", side_effect=descriptor):
            capability = sup._compose_local_capability(discover=True)
        # Serial probing would break the barrier; concurrent probing composes both platforms in canonical order.
        self.assertEqual([platform["id"] for platform in capability["platforms"]], ["ollama", "openai_compatible"])

    def _dead_binding(self) -> "supervisor_module._LocalPlatformBinding":
        return supervisor_module._LocalPlatformBinding(
            platform_id="openai_compatible", protocol="openai_compatible",
            base_url="http://127.0.0.1:9/v1", api_key=None,
            endpoint_config_hash="d" * 64, managed=True,
        )

    def test_dead_endpoint_costs_one_bounded_timeout_per_pass_then_probes_fresh(self) -> None:
        # fix F3 #4: within one pass, the engine lane and the provider-target lane hitting the SAME dead
        # endpoint identity pay ONE bounded timeout: the second lane reuses the pass's outcome. Outside the
        # pass (refresh:false self-heal, a later forced pass) the endpoint probes FRESH again.
        sup = self.supervisor
        binding = self._dead_binding()
        probes: list[str] = []

        def dead_probe(candidate):
            probes.append(candidate.endpoint_config_hash)
            raise TimeoutError("local platform catalog exceeded its wall-clock budget")

        with sup._capabilities_lock:
            sup._capability_publish_seq += 1  # the in-flight pass's sequence
        sup._capabilities_refresh_event = threading.Event()  # a pass is in flight
        try:
            with mock.patch.object(sup, "_probe_local_platform_models_bounded", side_effect=dead_probe):
                with self.assertRaises(TimeoutError):
                    sup._probe_local_platform_models(binding)  # engine lane: pays the one bounded timeout
                with self.assertRaises(TimeoutError):
                    sup._probe_local_platform_models(binding)  # target lane, same pass: reuses the outcome
                self.assertEqual(len(probes), 1)
                # The pass released: the memo no longer answers, so a self-heal observes fresh truth.
                sup._capabilities_refresh_event = None
                with self.assertRaises(TimeoutError):
                    sup._probe_local_platform_models(binding)
                self.assertEqual(len(probes), 2)
                # A NEW pass (next sequence) probes fresh -- a forced re-discover is never memo-answered.
                with sup._capabilities_lock:
                    sup._capability_publish_seq += 1
                sup._capabilities_refresh_event = threading.Event()
                with self.assertRaises(TimeoutError):
                    sup._probe_local_platform_models(binding)
                self.assertEqual(len(probes), 3)
        finally:
            sup._capabilities_refresh_event = None

    def test_concurrent_probes_of_one_dead_endpoint_coalesce_on_a_single_bounded_probe(self) -> None:
        # fix F3 #4 overlap ordering: two lanes probing the same endpoint identity AT THE SAME TIME
        # coalesce on one in-flight bounded probe; the follower reuses its outcome.
        sup = self.supervisor
        binding = self._dead_binding()
        entered = threading.Event()
        release = threading.Event()
        probes: list[str] = []
        errors: list[BaseException] = []

        def slow_dead_probe(candidate):
            probes.append(candidate.endpoint_config_hash)
            entered.set()
            self.assertTrue(release.wait(3.0))
            raise TimeoutError("local platform catalog exceeded its wall-clock budget")

        def call() -> None:
            try:
                sup._probe_local_platform_models(binding)
            except BaseException as error:  # noqa: BLE001 -- assertions inspect the raised outcomes
                errors.append(error)

        with sup._capabilities_lock:
            sup._capability_publish_seq += 1
        sup._capabilities_refresh_event = threading.Event()
        try:
            with mock.patch.object(sup, "_probe_local_platform_models_bounded", side_effect=slow_dead_probe):
                first = threading.Thread(target=call, daemon=True)
                second = threading.Thread(target=call, daemon=True)
                first.start()
                self.assertTrue(entered.wait(2.0))
                second.start()
                release.set()
                first.join(5.0)
                second.join(5.0)
                self.assertFalse(first.is_alive())
                self.assertFalse(second.is_alive())
        finally:
            sup._capabilities_refresh_event = None
        self.assertEqual(len(probes), 1, "concurrent lanes must coalesce on one bounded probe")
        self.assertEqual(len(errors), 2)
        self.assertTrue(all(isinstance(error, TimeoutError) for error in errors))

class EngineRegistrationTestPart1:

    def test_registered_engines_discovered_not_hardcoded(self) -> None:
        # F-05/A-01: the list is still DISCOVERED from the adapter registry, but it is published in
        # canonical wire ids, in WIRE_ENGINES order. The internal lane key stays internal.
        from kaizen_components.orchestration.adapters import ADAPTER_CONSTRUCTORS, get_adapter_constructor
        from kaizen_components.orchestration.supervisor import _registered_engines, normalize_engine

        engines = _registered_engines()
        self.assertEqual(engines, ["local_llm", "codex", "claude"])
        self.assertEqual(set(ADAPTER_CONSTRUCTORS), {"local_llm", "codex", "claude_cli"})
        self.assertEqual({normalize_engine(key) for key in ADAPTER_CONSTRUCTORS}, set(engines))
        self.assertIs(get_adapter_constructor("claude"), ADAPTER_CONSTRUCTORS["claude_cli"])
        self.assertNotIn("claude_cli", engines)

    def test_unmapped_adapter_lane_is_refused_not_emitted(self) -> None:
        # A registered lane with no public wire id fails CLOSED at the publishing boundary: emitting it
        # would leak an internal id, and dropping it silently would hide a registered adapter.
        from kaizen_components.orchestration import adapters as adapters_module
        from kaizen_components.orchestration.supervisor_core import UnmappedEngineError, _registered_engines

        extended = dict(adapters_module.ADAPTER_CONSTRUCTORS)
        extended["gpt_9000"] = lambda *_a, **_k: None
        with mock.patch.object(adapters_module, "ADAPTER_CONSTRUCTORS", extended):
            with self.assertRaises(UnmappedEngineError) as caught:
                _registered_engines()
        self.assertIn("gpt_9000", str(caught.exception))
        # The real registry is untouched by the probe and still publishes cleanly.
        self.assertEqual(_registered_engines(), ["local_llm", "codex", "claude"])

    def test_driven_engine_gate_is_canonical_on_both_legs(self) -> None:
        # The gate consumes the SAME canonicalized list, so `claude` still passes (this is the
        # regression the naive one-line fix breaks) and the denial payload carries no internal id.
        from kaizen_components.orchestration.supervision.session_profile import SupervisorSessionProfilePart

        class _GateProbe(SupervisorSessionProfilePart):
            # A lone part, so the readiness accessor has to be a module-level function reading state
            # off whatever object it is handed rather than a method some other part owns.
            _gate_domains = {"model_provider_writes": {"evaluated": True, "ready": True}}

            def _capability_for_engine(self, engine: str) -> dict[str, object]:
                return {"drivable": True}

        probe = _GateProbe()
        self.assertIsNone(probe._gate_driven_engine("claude"))
        self.assertIsNone(probe._gate_driven_engine("local_llm"))
        denial = probe._gate_driven_engine("gpt-9000")
        self.assertEqual(denial["code"], "DENIED_UNKNOWN_ENGINE")
        self.assertEqual(denial["registered"], ["local_llm", "codex", "claude"])
        self.assertNotIn("claude_cli", denial["registered"])

    def test_status_payload_carries_engines_and_node_id(self) -> None:
        # The two M8 status fields ride a REAL booted supervisor's status op (subprocess, scratch plane;
        # dist off => node_id is None, truthfully).
        import shutil
        import subprocess

        root = Path(tempfile.mkdtemp(prefix="kaizen-m8-"))
        self.addCleanup(shutil.rmtree, root)
        self.assertEqual(kaizen(root, "K1")[0], 0)
        body = (
            "sup = Supervisor(); sup.boot()\n"
            "resp = sup._handle_control({'op': 'status'})\n"
            "sup.shutdown()\n"
            "out = {'resp': resp}\n"
        )
        preamble = (
            "import json\n"
            "from kaizen_components.orchestration.supervisor import Supervisor\n"
            "out = None\n"
            "exec(BODY)\n"
            "print('RESULT ' + json.dumps(out))\n"
        )
        script = "BODY = " + repr(body) + "\n" + preamble
        env = dict(os.environ)
        env["KAIZEN_REPO_ROOT"] = str(root)
        proc = subprocess.run(
            [sys.executable, "-c", script], capture_output=True, text=True, env=env,
            cwd=str(REPO_ROOT), timeout=120,
        )
        line = next((ln for ln in (proc.stdout or "").splitlines() if ln.startswith("RESULT ")), None)
        self.assertIsNotNone(line, f"stdout={proc.stdout!r} stderr={proc.stderr[-500:]!r}")
        resp = json.loads(line[len("RESULT "):])["resp"]
        self.assertEqual(resp["status"], "OK")
        self.assertIn("codex", resp["engines"])
        # F-05/A-01: the wire carries the public id, never the internal lane key.
        self.assertIn("claude", resp["engines"])
        self.assertNotIn("claude_cli", resp["engines"])
        self.assertIsNone(resp["node_id"])  # dist off => no fleet identity, truthfully
        self.assertEqual(resp["active_durable_runs"], 0)
