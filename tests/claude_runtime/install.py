"""Static test mixins for claude_runtime."""

from __future__ import annotations

from tests._claude_runtime_support import (
    AUDITED_PACKAGE_LOCK_SHA256,
    AUDITED_SDK_TARBALL_INTEGRITY,
    AUDITED_SDK_VERSION,
    AUDITED_WINDOWS_NATIVE_PACKAGE,
    AUDITED_WINDOWS_NATIVE_RUNTIME_VERSION,
    AUDITED_WINDOWS_NATIVE_SHA256,
    AUDITED_WINDOWS_NATIVE_TARBALL_INTEGRITY,
    COMPILED_MODULE_HASHES,
    ClaudeRuntimeError,
    FakeNpmRunner,
    Path,
    REPO_ROOT,
    SDK_PACKAGE,
    SDK_VERSION,
    SOURCE_MODULES,
    SOURCE_ROOT,
    WORK_ROOT,
    ZOD_VERSION,
    cleanup_abandoned_partials,
    contextmanager,
    expected_source_identity,
    hash_and_find,
    hashlib,
    install_runtime,
    json,
    mock,
    os,
    package_lock,
    queue,
    re,
    runtime_capability,
    runtime_module,
    source_text,
    subprocess,
    sys,
    tempfile,
    threading,
    time,
    tool_gateway,
    unittest,
    validate_runtime,
    write_json,
)
class ClaudeRuntimeInstallTestPart2:

    def test_corrupt_active_recovers_previous_across_failed_then_successful_repair(self) -> None:
        first, _ = self.install()
        first_name = str(first["runtime"])
        write_json(self.source / "package-lock.json", package_lock(marker="second"))
        second, _ = self.install(FakeNpmRunner())
        second_name = str(second["runtime"])
        second_target = validate_runtime(self.runtime)["target"]
        (second_target / "dist/worker.js").write_text("tampered", encoding="utf-8")

        with self.assertRaises(ClaudeRuntimeError) as failed_repair:
            self.install(FakeNpmRunner(native=False))
        self.assertEqual(failed_repair.exception.field, "native_binary")
        recovered = validate_runtime(self.runtime)
        self.assertEqual(recovered["pointer"], {"schema": 1, "active": first_name, "previous": None})
        self.assertEqual(recovered["target"].name, first_name)
        self.assertFalse((self.runtime / second_name).exists())
        self.assertEqual(len(list(self.runtime.glob(".partial-corrupt-*"))), 1)

        repaired, _ = self.install(FakeNpmRunner())
        self.assertFalse(repaired["warm"])
        pointer = validate_runtime(self.runtime)["pointer"]
        self.assertEqual(pointer["active"], second_name)
        self.assertEqual(pointer["previous"], first_name)

    def test_malformed_pointer_cannot_quarantine_unrelated_runtime_child(self) -> None:
        installed, _ = self.install()
        unrelated = self.runtime / "unrelated-owned-by-user"
        unrelated.mkdir()
        sentinel = unrelated / "sentinel.txt"
        sentinel.write_text("preserve", encoding="utf-8")
        write_json(self.runtime / "current.json", {
            "schema": 1,
            "active": unrelated.name,
            "previous": installed["runtime"],
        })

        repaired, runner = self.install(FakeNpmRunner())
        self.assertTrue(repaired["warm"])
        self.assertEqual(runner.calls, [])
        self.assertEqual(sentinel.read_text(encoding="utf-8"), "preserve")
        self.assertEqual(list(self.runtime.glob(".partial-corrupt-*")), [])

    @unittest.skipIf(os.name == "nt", "creating a Windows reparse point requires host privilege")
    def test_installer_lock_rejects_symlink_without_touching_target(self) -> None:
        self.runtime.mkdir()
        external = self.root / "external-lock-target"
        external.write_bytes(b"external")
        (self.runtime / ".install.lock").symlink_to(external)
        with self.assertRaises(ClaudeRuntimeError) as raised:
            with runtime_module._installer_lock(self.runtime, timeout=0.1):
                self.fail("reparse lock unexpectedly accepted")
        self.assertEqual(raised.exception.field, "runtime_lock")
        self.assertEqual(external.read_bytes(), b"external")

    def test_concurrent_installs_serialize_and_second_reuses_warm_runtime(self) -> None:
        entered = threading.Event()
        release = threading.Event()
        second_attempted_lock = threading.Event()

        class BlockingRunner(FakeNpmRunner):
            def __call__(self, argv, *, cwd, env, **kwargs):
                if len(argv) > 1 and argv[1] == "ci":
                    entered.set()
                    if not release.wait(timeout=5):
                        return subprocess.CompletedProcess(list(argv), 1, "", "")
                return super().__call__(argv, cwd=cwd, env=env, **kwargs)

        first_runner = BlockingRunner()
        second_runner = FakeNpmRunner()
        results: queue.Queue[object] = queue.Queue()
        original_installer_lock = runtime_module._installer_lock

        @contextmanager
        def observed_installer_lock(*args, **kwargs):
            if threading.current_thread().name == "second-install":
                second_attempted_lock.set()
            with original_installer_lock(*args, **kwargs):
                yield

        def install(runner: FakeNpmRunner) -> None:
            try:
                results.put(self.install(runner)[0])
            except BaseException as error:  # pragma: no cover - assertion reports the captured error
                results.put(error)

        first_thread = threading.Thread(target=install, args=(first_runner,))
        second_thread = threading.Thread(target=install, args=(second_runner,), name="second-install")
        with mock.patch.object(runtime_module, "_installer_lock", observed_installer_lock):
            first_thread.start()
            self.assertTrue(entered.wait(timeout=5))
            second_thread.start()
            self.assertTrue(second_attempted_lock.wait(timeout=5), "second installer never attempted the runtime lock")
            self.assertTrue(second_thread.is_alive(), "second installer did not wait for the held runtime lock")
            release.set()
            first_thread.join(timeout=5)
            second_thread.join(timeout=5)
        self.assertFalse(first_thread.is_alive())
        self.assertFalse(second_thread.is_alive())
        outcomes = [results.get_nowait(), results.get_nowait()]
        errors = [outcome for outcome in outcomes if isinstance(outcome, BaseException)]
        self.assertEqual(errors, [])
        self.assertEqual(sorted(bool(outcome["warm"]) for outcome in outcomes), [False, True])
        self.assertEqual(second_runner.calls, [])

    def test_runtime_lock_contends_across_processes(self) -> None:
        self.runtime.mkdir()
        ready = self.root / "child-lock-ready"
        script = (
            "import sys,time\n"
            "from pathlib import Path\n"
            "from kaizen_components.orchestration.claude_runtime import _installer_lock\n"
            "root,ready=Path(sys.argv[1]),Path(sys.argv[2])\n"
            "with _installer_lock(root, timeout=5):\n"
            " ready.write_text('ready',encoding='utf-8')\n"
            " time.sleep(1)\n"
        )
        child = subprocess.Popen(
            [sys.executable, "-c", script, str(self.runtime), str(ready)],
            cwd=REPO_ROOT,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        try:
            deadline = time.monotonic() + 5
            while not ready.is_file() and child.poll() is None and time.monotonic() < deadline:
                time.sleep(0.02)
            if not ready.is_file():
                stdout, stderr = child.communicate(timeout=1)
                self.fail(f"child lock was not acquired: {(stdout, stderr)}")
            with self.assertRaises(ClaudeRuntimeError) as raised:
                with runtime_module._installer_lock(self.runtime, timeout=0.1):
                    self.fail("cross-process lock unexpectedly acquired")
            self.assertEqual(raised.exception.field, "runtime_lock")
            stdout, stderr = child.communicate(timeout=5)
            self.assertEqual(child.returncode, 0, (stdout, stderr))
        finally:
            if child.poll() is None:
                child.kill()
                child.wait(timeout=5)

    def test_only_old_direct_partial_stages_are_cleaned(self) -> None:
        self.runtime.mkdir()
        old = self.runtime / ".partial-1"
        fresh = self.runtime / ".partial-2"
        unrelated = self.runtime / "keep"
        for path in (old, fresh, unrelated):
            path.mkdir()
        now = time.time()
        os.utime(old, (now - 90_000, now - 90_000))
        removed = cleanup_abandoned_partials(self.runtime, now=now)
        self.assertEqual(removed, [".partial-1"])
        self.assertFalse(old.exists())
        self.assertTrue(fresh.exists())
        self.assertTrue(unrelated.exists())

    def test_repo_root_resolves_default_runtime_location(self) -> None:
        fake_repo = self.root / "repo"
        (fake_repo / "AI").mkdir(parents=True)
        (fake_repo / "kaizen.py").write_text("", encoding="utf-8")
        runtime = fake_repo / "AI/runtime/orchestration/provider-runtime/claude-agent"
        install_runtime(fake_repo, node_executable=self.node, npm_executable=self.npm,
                        source_root=self.source, runner=FakeNpmRunner(), system="win32", machine="AMD64")
        self.assertEqual(runtime_capability(fake_repo)["runtime_status"], "ready")
        self.assertTrue((runtime / "current.json").is_file())

class ClaudeWorkerSourceContractTestPart1:
    @staticmethod
    def _worker_constant(worker: str, name: str) -> int:
        match = re.search(rf"^const {re.escape(name)} = ([0-9_]+);$", worker, re.MULTILINE)
        if match is None:
            raise AssertionError(f"missing numeric worker constant: {name}")
        return int(match.group(1).replace("_", ""))

    def test_split_manifest_covers_exact_compiled_import_surface(self) -> None:
        """Lock the explicit bounded source set to the exact flat hashed dist set, including every local import."""
        manifest = json.loads((SOURCE_ROOT / "runtime-manifest.json").read_text(encoding="utf-8"))
        tsconfig = json.loads((SOURCE_ROOT / "tsconfig.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["runtime_modules"], list(COMPILED_MODULE_HASHES))
        self.assertEqual(tsconfig["include"], list(SOURCE_MODULES))
        imported = {
            f"dist/{match}.js"
            for module in SOURCE_MODULES
            for match in re.findall(r'from "\./([a-z0-9_-]+)\.js"', (SOURCE_ROOT / module).read_text(encoding="utf-8"))
        }
        self.assertEqual(imported | {"dist/worker.js"}, set(COMPILED_MODULE_HASHES))
        for module in ("protocol.ts", "sdk_session.ts", "tool_bridge.ts", "workflow_probe.ts"):
            with self.subTest(module=module):
                self.assertLessEqual(len((SOURCE_ROOT / module).read_text(encoding="utf-8").splitlines()), 512)

    def test_exact_packages_and_fail_closed_worker_configuration_are_source_locked(self) -> None:
        package = json.loads((SOURCE_ROOT / "package.json").read_text(encoding="utf-8"))
        self.assertEqual(package["dependencies"], {SDK_PACKAGE: SDK_VERSION, "zod": ZOD_VERSION})
        worker = source_text("worker.ts", "protocol.ts", "sdk_session.ts", "tool_bridge.ts")
        for fragment in (
            "prompt: input",
            "persistSession: false",
            "settingSources: []",
            "tools: [WORKFLOW_TOOL_NAME]",
            "skills: []",
            "plugins: []",
            "strictMcpConfig: true",
            'permissionMode: "dontAsk"',
            "includePartialMessages: true",
            "initializationResult()",
            "supportedModels()",
            'auth_source: "oauth"',
            'runtime_version: SDK_VERSION',
            'tools: [...TOOL_NAMES]',
            "const hasModel = configuration.model !== undefined",
            'if (hasEffort && !hasModel)',
            "if (this.selectedEffort && !selected.reasoning_efforts.includes(this.selectedEffort))",
            'this.event("tool.open", callbackBody, turnId)',
            'kind: z.enum(["create", "modify", "delete", "rename"])',
            'old_path: toolPathString().optional()',
            "DENIED_TOOL_UNSUPPORTED",
            'PreCompact: [{',
            '"compaction.event"',
            'compact_boundary: true',
            '"callback_input"',
            '"compaction.result"',
            "MAX_DELTA_BYTES = 32_768",
            "MAX_FRAME_BYTES = 1_048_576",
            '"num_turns",\n      0,\n      this.maxTurns!,\n      "MODEL_CALL_BUDGET_EXHAUSTED",',
            '...(terminalCode ? { code: terminalCode, fatal: budgetExhausted } : {})',
        ):
            self.assertIn(fragment, worker)
        for name in (
            "kaizen_read_file", "kaizen_list_files", "kaizen_search_text",
            "kaizen_run_process", "kaizen_propose_changes",
        ):
            self.assertIn(f'tool("{name}"', worker)
        self.assertNotIn("maxBudgetUsd", worker)
        self.assertNotIn("pathToClaudeCodeExecutable", worker)
        self.assertNotIn("to_path:", worker)

    def test_workflow_projection_is_metadata_only_source_linked_and_live_probe_gated(self) -> None:
        worker = source_text("worker.ts", "tool_bridge.ts", "workflow_probe.ts")
        workflow = source_text("workflow.ts")
        for fragment in (
            "input_sha256", "textDigest(\"summary\"", "usage_sha256", "source_journal_id",
            "WorkflowProbeTracker", "workflowProbe.bind", "workflowProbe.stop", "workflowProbe.terminal",
            "callbackOptions?.agentID", "callback?.agent_id", "active.size !== 1",
            'request.op === "workflow.capabilities"', 'control.op !== "workflow.probe"',
            'control.op === "workflow.probe_stop"', "bounded_read_only", "no_unauthorized_effects",
            "DENIED_WORKFLOW_LIVE_PROBE_REQUIRED", "DENIED_WORKFLOW_RECURSIVE", "requestToolResolution",
        ):
            self.assertIn(fragment, worker + workflow)
        for forbidden in (
            "input: workflowInput(input)", "summary: output.summary", "usage: root.usage",
            'patch: objectValue(root.patch, "task_updated.patch")',
        ):
            self.assertNotIn(forbidden, workflow)
        self.assertNotIn("toolName === WORKFLOW_TOOL_NAME) this.workflowNested", worker)
        self.assertNotIn("commitLocalToolDenial", worker)
        self.assertNotIn('export const EFFORTS', source_text("sdk_session.ts"))

    def test_per_turn_semantic_audit_pins_exact_sdk_and_windows_native_packages(self) -> None:
        lock_path = SOURCE_ROOT / "package-lock.json"
        lock_bytes = lock_path.read_bytes()
        lock = json.loads(lock_bytes)
        manifest = json.loads((SOURCE_ROOT / "runtime-manifest.json").read_text(encoding="utf-8"))
        sdk = lock["packages"]["node_modules/@anthropic-ai/claude-agent-sdk"]
        native = lock["packages"][f"node_modules/{AUDITED_WINDOWS_NATIVE_PACKAGE}"]

        self.assertEqual(SDK_VERSION, AUDITED_SDK_VERSION)
        self.assertEqual(manifest["sdk_version"], AUDITED_SDK_VERSION)
        self.assertEqual(hashlib.sha256(lock_bytes).hexdigest(), AUDITED_PACKAGE_LOCK_SHA256)
        self.assertEqual(sdk["version"], AUDITED_SDK_VERSION)
        self.assertEqual(sdk["integrity"], AUDITED_SDK_TARBALL_INTEGRITY)
        self.assertEqual(native["version"], AUDITED_SDK_VERSION)
        self.assertEqual(native["integrity"], AUDITED_WINDOWS_NATIVE_TARBALL_INTEGRITY)
        self.assertEqual(native["cpu"], ["x64"])
        self.assertEqual(native["os"], ["win32"])
        self.assertIs(native["optional"], True)

    def test_installed_windows_native_matches_semantically_audited_artifact(self) -> None:
        runtime_root = REPO_ROOT / "AI" / "runtime" / "orchestration" / "provider-runtime" / "claude-agent"
        pointer_path = runtime_root / "current.json"
        if os.name != "nt" or not pointer_path.is_file():
            self.skipTest("installed win32-x64 Claude runtime is unavailable")
        pointer = json.loads(pointer_path.read_text(encoding="utf-8"))
        active = pointer.get("active")
        if not isinstance(active, str) or not active.endswith("-win32-x64"):
            self.skipTest("active Claude runtime is not the audited win32-x64 target")
        if active != f"{expected_source_identity(SOURCE_ROOT)}-win32-x64":
            self.skipTest("installed win32-x64 runtime predates the authoritative worker source")

        target = (runtime_root / active).resolve()
        self.assertEqual(target.parent, runtime_root.resolve())
        integrity = json.loads((target / runtime_module.INTEGRITY_FILE).read_text(encoding="utf-8"))
        native_relative = f"node_modules/{AUDITED_WINDOWS_NATIVE_PACKAGE}/claude.exe"
        self.assertEqual(integrity["schema"], 3)
        self.assertEqual(integrity["sdk_version"], AUDITED_SDK_VERSION)
        self.assertEqual(integrity["lock_sha256"], AUDITED_PACKAGE_LOCK_SHA256)
        self.assertEqual(integrity["native_relative"], native_relative)
        self.assertEqual(integrity["native_sha256"], AUDITED_WINDOWS_NATIVE_SHA256)
        for relative, field in COMPILED_MODULE_HASHES.items():
            self.assertEqual(integrity[field], hashlib.sha256((target / relative).read_bytes()).hexdigest())
        native_package = json.loads(
            (target / f"node_modules/{AUDITED_WINDOWS_NATIVE_PACKAGE}/package.json").read_text(encoding="utf-8")
        )
        self.assertEqual(native_package["version"], AUDITED_SDK_VERSION)

        native_sha256, contains_version = hash_and_find(target / native_relative,
                                                        AUDITED_WINDOWS_NATIVE_RUNTIME_VERSION)
        self.assertEqual(native_sha256, AUDITED_WINDOWS_NATIVE_SHA256)
        self.assertTrue(contains_version, "audited native runtime version marker changed")

    def test_worker_tool_limits_match_the_authoritative_gateway(self) -> None:
        worker = source_text("tool_bridge.ts")
        expected = {
            "MAX_TOOL_PATH_CHARS": 1_024,
            "MAX_GLOB_CHARS": 1_024,
            "MAX_SEARCH_QUERY_BYTES": tool_gateway.SEARCH_MAX_QUERY_BYTES,
            "MAX_PROCESS_ARGS": tool_gateway.PROCESS_MAX_ARGS,
            "MAX_PROCESS_ARG_BYTES": tool_gateway.PROCESS_MAX_ARG_BYTES,
            "MAX_PROPOSAL_SUMMARY_CHARS": 256,
        }
        for name, value in expected.items():
            with self.subTest(name=name):
                self.assertEqual(self._worker_constant(worker, name), value)
        for fragment in (
            "path: toolPathString()",
            "old_path: toolPathString().optional()",
            "query: utf8BoundedString(MAX_SEARCH_QUERY_BYTES, true)",
            "executable: utf8BoundedString(MAX_PROCESS_ARG_BYTES, true)",
            "argv: z.array(utf8BoundedString(MAX_PROCESS_ARG_BYTES)).max(MAX_PROCESS_ARGS)",
            "content: utf8BoundedString(MAX_PROPOSAL_FILE_BYTES).optional()",
            "summary: z.string().min(1).max(MAX_PROPOSAL_SUMMARY_CHARS)",
        ):
            self.assertIn(fragment, worker)

    def test_declared_utf8_and_disabled_sdk_surfaces_are_fail_closed(self) -> None:
        worker = source_text("worker.ts", "protocol.ts")
        for fragment in (
            'new TextDecoder("utf-8", { fatal: true })',
            'if (requireEncoding === "utf-8") decodeDeclaredUtf8(content);',
            'for (const field of ["agents", "skills", "plugins"] as const)',
            'assertDisabledSurface(init[field], `reported_${field}`)',
            'assertDisabledSurface(controlSurface[field], `reported_${field}`)',
        ):
            self.assertIn(fragment, worker)

    def test_worker_derives_non_exported_sdk_boundary_types(self) -> None:
        worker = source_text("worker.ts", "tool_bridge.ts")
        self.assertNotIn("type CallToolResult,", worker)
        self.assertIn("type ToolCallResult = Awaited<ReturnType<Parameters<typeof tool>[3]>>;", worker)
        self.assertIn('type UserMessageContent = Exclude<SDKUserMessage["message"]["content"], string>;', worker)
        self.assertIn("const content: UserMessageContent", worker)
        self.assertNotIn("const content: Array<JsonObject>", worker)
        self.assertNotIn("as SDKUserMessage", worker)

    def test_tracked_source_has_no_credential_file_access_or_stdout_logging(self) -> None:
        worker = source_text("worker.ts", "protocol.ts", "sdk_session.ts", "tool_bridge.ts")
        for forbidden in (".credentials.json", "credentials.json", "CLAUDE_CONFIG_DIR]", "console.log(",
                          "console.info(", "console.warn(", "console.error("):
            self.assertNotIn(forbidden, worker)
        self.assertEqual(worker.count("process.stdout.write"), 1)
        self.assertIn("_SESSION_TOKEN$", worker)
        self.assertIn("_API_KEY$", worker)
        self.assertIn('upper !== "NODE_OPTIONS"', worker)
        self.assertIn('upper !== "NODE_PATH"', worker)

    def test_source_install_refuses_to_invent_a_missing_lock(self) -> None:
        if (SOURCE_ROOT / "package-lock.json").exists():
            self.skipTest("an audited lock has since been added")
        with tempfile.TemporaryDirectory(prefix="claude-runtime-lock-test-", dir=WORK_ROOT) as temporary:
            root = Path(temporary)
            node, npm = root / "node.exe", root / "npm.cmd"
            node.write_bytes(b"node")
            npm.write_bytes(b"npm")
            with self.assertRaises(ClaudeRuntimeError) as raised:
                install_runtime(root / "runtime", node_executable=node, npm_executable=npm,
                                source_root=SOURCE_ROOT, runner=FakeNpmRunner(),
                                system="win32", machine="AMD64")
            self.assertEqual(raised.exception.field, "package_lock")
