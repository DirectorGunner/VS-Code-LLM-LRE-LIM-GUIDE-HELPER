"""Static test mixins for codex_adapter."""

from __future__ import annotations

from tests._codex_adapter_support import (
    C,
    COMPATIBLE_SCHEMA,
    FAKE,
    Path,
    REPO_ROOT,
    engine,
    fake_cmd,
    json,
    make_h2_adapter,
    mock,
    os,
    snapshot,
    subprocess,
    sys,
    tempfile,
    wait_for,
)
class H23CredentialTestPart1:
    def test_subscription_scrubs_both_vendor_keys_and_credential_paths(self):
        # Subscription: keys/credential paths scrubbed; scratch dirs stay private; CODEX_HOME is NOT
        # forced to the private empty home (installed login must stay reachable -- pinned 2026-07-10).
        ambient_home = os.environ.get("CODEX_HOME")
        adapter = make_h2_adapter(env={
            "OPENAI_API_KEY": "not-forwarded",
            "ANTHROPIC_API_KEY": "not-forwarded",
            "KAIZEN_CODEX_API_KEY_FILE": "D:\\not-forwarded",
        })
        try:
            observed = adapter._runtime_config["_test_env"]
            self.assertFalse(observed["openai_key_present"])
            self.assertFalse(observed["anthropic_key_present"])
            self.assertFalse(observed["credential_path_present"])
            runtime = adapter._runtime_dir.resolve()
            for name in ("temp", "tmp", "tmpdir"):
                root = Path(observed[name]).resolve()
                root.relative_to(runtime)
                if os.name == "nt":
                    self.assertEqual(root.drive.casefold(), "d:")
            self.assertEqual(observed["codex_home"], ambient_home)  # ambient (None when unset), never the seal
        finally:
            adapter.kill()

    def test_subscription_drops_vendor_runtime_identity_masks(self):
        # Supervisor vendor-runtime isolation injects HOME/USERPROFILE/CODEX_HOME masks via env_extra;
        # subscription children restore ambient identity so auth.json stays reachable. api-key children
        # keep the seal (covered by test_api_key_file_injected_only_into_selected_child_without_echo).
        ambient_profile = os.environ.get("USERPROFILE") or os.environ.get("HOME")
        adapter = make_h2_adapter(env={
            "USERPROFILE": "D:\\mask-home", "HOME": "D:\\mask-home", "CODEX_HOME": "D:\\mask-codex",
        })
        try:
            env = adapter._compose_child_env({"auth_mode": "subscription"})
            self.assertNotEqual(env.get("USERPROFILE"), "D:\\mask-home")
            self.assertNotEqual(env.get("CODEX_HOME"), "D:\\mask-codex")
            if ambient_profile:
                self.assertEqual(env.get("USERPROFILE") or env.get("HOME"), ambient_profile)
        finally:
            adapter.kill()

    def test_api_key_file_injected_only_into_selected_child_without_echo(self):
        work = Path(REPO_ROOT) / "AI" / "work"
        with tempfile.TemporaryDirectory(prefix="codex-key-test-", dir=work) as temp:
            token = "sk-test-codex-private-value"
            key_file = Path(temp) / "key.txt"
            key_file.write_text(token + "\n", encoding="utf-8")
            adapter = make_h2_adapter(auth_mode="api-key", env={
                C.API_KEY_FILE_ENV: str(key_file),
                "ANTHROPIC_API_KEY": "not-forwarded",
            })
            try:
                observed = adapter._runtime_config["_test_env"]
                self.assertTrue(observed["openai_key_present"])
                self.assertFalse(observed["anthropic_key_present"])
                self.assertFalse(observed["credential_path_present"])
                normalized_events = []
                captured_payloads = []
                for event in adapter.test_events:
                    normalized = dict(event)
                    capture = normalized.pop("provider_capture", None)
                    if isinstance(capture, dict) and isinstance(capture.get("payload"), bytes):
                        captured_payloads.append(capture["payload"])
                    normalized_events.append(normalized)
                rendered = json.dumps({"config": adapter._runtime_config, "events": normalized_events})
                self.assertNotIn(token, rendered)
                self.assertTrue(all(token.encode("utf-8") not in payload for payload in captured_payloads))
            finally:
                adapter.kill()

    def test_malformed_key_files_fail_safely(self):
        work = Path(REPO_ROOT) / "AI" / "work"
        cases = {"empty": b"", "multiline": b"one\ntwo\n", "spaces": b"one two\n",
                 "invalid_utf8": b"\xff", "oversize": b"x" * (C.MAX_API_KEY_FILE_BYTES + 1)}
        with tempfile.TemporaryDirectory(prefix="codex-key-invalid-", dir=work) as temp:
            for name, data in cases.items():
                with self.subTest(name=name):
                    path = Path(temp) / name
                    path.write_bytes(data)
                    with self.assertRaises(C.CodexAdapterError) as ctx:
                        C.load_api_key_file(path)
                    self.assertEqual(ctx.exception.code, C.DENIED_CREDENTIAL_FILE)
                    self.assertNotIn(repr(data[:20]), str(ctx.exception))

    def test_vendor_stderr_is_suppressed_without_secret_echo(self):
        sentinel = "codex-stderr-private-sentinel"
        logs: list[str] = []
        adapter = make_h2_adapter(
            scenario="stderr-secret", env={"KAIZEN_TEST_STDERR_SENTINEL": sentinel}, logger=logs.append,
        )
        adapter.kill()
        self.assertTrue(wait_for(lambda: any("stderr suppressed" in line for line in logs)))
        self.assertNotIn(sentinel, "\n".join(logs))

    def test_scrubbed_hook_runner_removes_vendor_key_sentinels(self):
        work = Path(REPO_ROOT) / "AI" / "work"
        with tempfile.TemporaryDirectory(prefix="codex-scrub-test-", dir=work) as temp:
            probe = Path(temp) / "probe.py"
            probe.write_text(
                "import json, os\n"
                "print(json.dumps({k: (k in os.environ) for k in "
                "['OPENAI_API_KEY','ANTHROPIC_API_KEY','KAIZEN_CODEX_API_KEY_FILE']}))\n",
                encoding="utf-8",
            )
            runner = Path(REPO_ROOT) / "kaizen_components" / "orchestration" / "vendor_env_scrub.py"
            env = dict(os.environ)
            env.update({
                "OPENAI_API_KEY": "openai-private-sentinel",
                "ANTHROPIC_API_KEY": "anthropic-private-sentinel",
                "KAIZEN_CODEX_API_KEY_FILE": str(Path(temp) / "private.key"),
            })
            completed = subprocess.run(
                [sys.executable, str(runner), "--", sys.executable, str(probe)],
                capture_output=True, text=True, encoding="utf-8", env=env, check=False,
            )
            self.assertEqual(completed.returncode, 0, completed.stderr)
            self.assertEqual(json.loads(completed.stdout), {
                "OPENAI_API_KEY": False,
                "ANTHROPIC_API_KEY": False,
                "KAIZEN_CODEX_API_KEY_FILE": False,
            })

    def test_runtime_cleanup_failure_is_surfaced_and_retryable(self):
        adapter = make_h2_adapter()
        runtime = adapter._runtime_dir
        with mock.patch.object(C.shutil, "rmtree", side_effect=OSError("fixture locked")):
            result = adapter.close()
        self.assertEqual(result["status"], "ERROR")
        self.assertEqual(result["code"], C.RUNTIME_CLEANUP_FAILED)
        self.assertTrue(runtime.exists())
        retry = adapter.kill()
        self.assertEqual(retry["status"], "OK")
        self.assertFalse(runtime.exists())

class H23CapabilityProbeTestPart1:
    def test_generated_compatible_fake_schema_passes_complete_surface(self):
        work = Path(REPO_ROOT) / "AI" / "work"
        caps = C.schema_capabilities_from_installed([sys.executable, FAKE], runtime_dir=work)
        self.assertFalse(caps["missing_methods"])
        self.assertTrue(caps["bounded_read_access"])
        self.assertTrue(caps["pre_tool_command_hook"])
        # ARC-065 (8.2): post-hook support is MEASURED off the same enum, and it is what keeps the
        # mutation-capable mode in the installed descriptor -- on a platform whose sandbox readiness is
        # measurable at all, which is the other gate ``open`` applies to that same mode.
        self.assertTrue(caps["post_tool_command_hook"])
        self.assertEqual(
            "agent" in C.permission_modes_for_capabilities(caps),
            C.sandbox_readiness_probe_exists(),
        )

    def test_missing_bounded_reads_marks_engine_not_drivable(self):
        work = Path(REPO_ROOT) / "AI" / "work"
        command = [sys.executable, FAKE, "--incompatible-schema"]
        caps = C.schema_capabilities_from_installed(command, runtime_dir=work)
        self.assertFalse(caps["bounded_read_access"])
        descriptor = C.installed_capability(command, runtime_dir=work)
        self.assertFalse(descriptor["drivable"])
        self.assertEqual(descriptor["availability"]["code"], C.DENIED_POLICY_GATE_UNAVAILABLE)
        self.assertEqual(descriptor["permission_modes"], [])

    def test_schema_subprocess_env_is_scrubbed_and_d_scoped(self):
        work = Path(REPO_ROOT) / "AI" / "work"
        original_run = C.subprocess.run
        captured: dict[str, str] = {}

        def spy(*args, **kwargs):
            captured.update(kwargs.get("env") or {})
            return original_run(*args, **kwargs)

        with mock.patch.dict(os.environ, {
            "OPENAI_API_KEY": "schema-private-sentinel",
            "ANTHROPIC_API_KEY": "schema-private-sentinel",
            C.API_KEY_FILE_ENV: "D:\\private.key",
        }, clear=False), mock.patch.object(C.subprocess, "run", side_effect=spy):
            caps = C.schema_capabilities_from_installed([sys.executable, FAKE], runtime_dir=work)
        self.assertTrue(caps["bounded_read_access"])
        for key in C._SENSITIVE_ENV:
            self.assertNotIn(key, captured)
        for key in ("CODEX_HOME", "TEMP", "TMP", "TMPDIR"):
            root = Path(captured[key]).resolve()
            if os.name == "nt":
                self.assertEqual(root.drive.casefold(), "d:")
            else:
                root.relative_to(work.resolve())

class H23PerModeBoundaryTestPart1:

    def _bounded_adapter(self, mode: str) -> tuple[C.CodexAdapter, policy.PolicySnapshot]:
        # A boundary-only adapter: no open()/spawn; _policy_snapshot is set so the roots resolve.
        snap = snapshot(mode)
        adapter = C.CodexAdapter(
            snap.build_engine(), cmd=fake_cmd(), logger=lambda _message: None,
            request_timeout=2.0, schema_capabilities=COMPATIBLE_SCHEMA,
        )
        adapter._policy_snapshot = snap
        return adapter, snap

    def test_supported_modes_are_exactly_plan_ask_agent(self):
        self.assertEqual(C.SUPPORTED_PERMISSION_MODES, ("plan", "ask", "agent"))

    def test_plan_and_ask_map_to_read_only_boundary(self):
        for mode in ("plan", "ask"):
            with self.subTest(mode=mode):
                adapter, snap = self._bounded_adapter(mode)
                boundary = adapter._boundary_for_mode(mode)
                self.assertEqual(boundary["thread_sandbox"], "read-only")
                self.assertEqual(boundary["turn_sandbox"], {
                    "type": "readOnly",
                    "access": {
                        "type": "restricted",
                        "includePlatformDefaults": True,
                        "readableRoots": [snap.workspace_root],
                    },
                    "networkAccess": False,
                })
                # Granular per-item approval policy (deep-equal to the pinned constant, not aliased).
                self.assertEqual(boundary["approval_policy"], C._GRANULAR_APPROVAL_POLICY)
                self.assertIsNot(boundary["approval_policy"], C._GRANULAR_APPROVAL_POLICY)

    def test_agent_maps_to_workspace_write_boundary(self):
        adapter, snap = self._bounded_adapter("agent")
        boundary = adapter._boundary_for_mode("agent")
        self.assertEqual(boundary["thread_sandbox"], "workspace-write")
        writable = [snap.workspace_root, *snap.designated_write_roots]
        self.assertEqual(boundary["turn_sandbox"], {
            "type": "workspaceWrite",
            "writableRoots": writable,
            "readOnlyAccess": {
                "type": "restricted",
                "includePlatformDefaults": True,
                "readableRoots": [snap.workspace_root],
            },
            "networkAccess": False,
            "excludeSlashTmp": True,
            "excludeTmpdirEnvVar": True,
        })
        # workspace is first, the designated (AI/work) root follows it, and there is no duplicate entry.
        self.assertEqual(writable[0], snap.workspace_root)
        self.assertEqual(len(snap.designated_write_roots), 1)
        self.assertNotEqual(snap.designated_write_roots[0], snap.workspace_root)
        self.assertEqual(len(writable), len(set(writable)))
        self.assertEqual(boundary["approval_policy"], C._GRANULAR_APPROVAL_POLICY)

    def test_full_refused_by_boundary_before_spawn(self):
        # _boundary_for_mode itself refuses full with DENIED_PROFILE_UNSUPPORTED -- the boundary is where
        # the mode is rejected, before any child spawns (test_full_denied_before_spawn covers open()).
        adapter, _snap = self._bounded_adapter("ask")
        self.assertIsNone(adapter._child)
        with self.assertRaises(C.CodexAdapterError) as ctx:
            adapter._boundary_for_mode("full")
        self.assertEqual(ctx.exception.code, C.DENIED_PROFILE_UNSUPPORTED)
        self.assertEqual(ctx.exception.fields.get("supported"), list(C.SUPPORTED_PERMISSION_MODES))
        self.assertIsNone(adapter._child)

    def test_driven_turn_carries_mode_mapped_boundary_per_mode(self):
        # Integration seam: a full fake turn per mode. open() drives thread/start through the fake (which
        # stores thread_params + echoes sandbox/approvalPolicy) and one turn/start; the turn only reaches
        # OK if the fake accepted the mode-mapped payload. _boundary is the exact sent thread/turn config.
        expected_thread = {"plan": "read-only", "ask": "read-only", "agent": "workspace-write"}
        expected_turn_type = {"plan": "readOnly", "ask": "readOnly", "agent": "workspaceWrite"}
        for mode in ("plan", "ask", "agent"):
            with self.subTest(mode=mode):
                if mode == "agent" and os.name != "nt":
                    # ARC-065: this platform exposes no sandbox readiness probe, so the mutation-capable
                    # boundary is REFUSED at open rather than silently downgraded to read-only. open()
                    # kills the owned child on the denial path, so nothing is left to reap here.
                    with self.assertRaises(C.CodexAdapterError) as ctx:
                        make_h2_adapter(mode=mode)
                    self.assertEqual(ctx.exception.code, C.DENIED_POLICY_GATE_UNAVAILABLE)
                    self.assertEqual(ctx.exception.fields.get("sandbox_readiness"), "unmeasured")
                    continue
                adapter = make_h2_adapter(mode=mode)
                try:
                    result = adapter.run_turn("map the boundary")
                    self.assertEqual(result.status, "OK", adapter.test_events)
                    self.assertEqual(adapter._boundary["thread_sandbox"], expected_thread[mode])
                    self.assertEqual(adapter._boundary["turn_sandbox"]["type"], expected_turn_type[mode])
                    self.assertEqual(adapter._boundary["turn_sandbox"]["networkAccess"], False)
                    self.assertEqual(adapter._boundary["approval_policy"], C._GRANULAR_APPROVAL_POLICY)
                finally:
                    adapter.kill()

    def test_fake_echoes_mode_mapped_thread_config(self):
        # Prove the FAKE captured the mode-mapped thread params: drive thread/start directly with each
        # mode's boundary and assert the fake echoed the sandbox type + the granular approvalPolicy back
        # (fake_codex_app_server stores params in thread_params and returns them on the thread/start reply).
        expected_sandbox_type = {"read-only": "readOnly", "workspace-write": "workspaceWrite"}
        for mode in ("plan", "ask", "agent"):
            with self.subTest(mode=mode):
                adapter, _snap = self._bounded_adapter(mode)
                boundary = adapter._boundary_for_mode(mode)
                adapter.start_session(cwd=str(REPO_ROOT))
                try:
                    out = adapter.start_thread(
                        cwd=str(REPO_ROOT),
                        approval_policy=boundary["approval_policy"],
                        sandbox=boundary["thread_sandbox"],
                    )
                    self.assertEqual(out["status"], "OK")
                    self.assertEqual(out["sandbox"]["type"], expected_sandbox_type[boundary["thread_sandbox"]])
                    self.assertEqual(out["approval_policy"], C._GRANULAR_APPROVAL_POLICY)
                finally:
                    adapter.kill()

class H23HookShimTestPart1:
    def test_default_helpers_are_orchestration_owned(self) -> None:
        adapter = C.CodexAdapter(engine(), logger=lambda _message: None)
        helper_root = Path(REPO_ROOT) / "kaizen_components" / "orchestration"
        self.assertEqual(adapter._hook_script, helper_root / "codex_hook_shim.py")
        self.assertEqual(adapter._scrubber_script, helper_root / "vendor_env_scrub.py")

    def test_allow_ask_deny_and_helper_failure_render_synchronously(self):
        from kaizen_components.orchestration import codex_hook_shim as shim

        for decision, expected_exit in (("allow", 0), ("ask", 2), ("deny", 2)):
            with self.subTest(decision=decision):
                output: list[str] = []
                exit_code = shim.run(
                    "gate", "hash",
                    read_payload=lambda: {"hook_event_name": "PreToolUse", "tool_name": "Bash"},
                    send=lambda _gate, _hash, _payload, _timeout: {
                        "status": "OK", "result": decision, "reason": "fixture",
                    },
                    write=output.append,
                )
                body = json.loads("".join(output))
                self.assertEqual(exit_code, expected_exit)
                expected_decision = "allow" if decision == "allow" else "deny"
                self.assertEqual(body["hookSpecificOutput"]["permissionDecision"], expected_decision)

        output = []
        exit_code = shim.run(
            "gate", "hash", read_payload=lambda: {},
            send=lambda *_args: (_ for _ in ()).throw(RuntimeError("dead helper")),
            write=output.append,
        )
        body = json.loads("".join(output))
        self.assertEqual(exit_code, 2)
        self.assertEqual(body["hookSpecificOutput"]["permissionDecision"], "deny")
