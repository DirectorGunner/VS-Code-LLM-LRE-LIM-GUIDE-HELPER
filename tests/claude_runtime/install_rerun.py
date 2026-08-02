"""Static test mixins for claude_runtime."""

from __future__ import annotations

from tests._claude_runtime_support import (
    COMPILED_MODULE_HASHES,
    ClaudeRuntimeError,
    FakeNpmRunner,
    Path,
    SDK_VERSION,
    _npm_environment,
    expected_source_identity,
    hashlib,
    install_runtime,
    json,
    mock,
    os,
    package_lock,
    resolve_worker_command,
    runtime_capability,
    runtime_module,
    shutil,
    validate_runtime,
    write_json,
)
class ClaudeRuntimeInstallTestPart1:
    def test_fresh_install_validates_and_warm_rerun_executes_no_commands(self) -> None:
        result, runner = self.install()
        self.assertEqual(result["status"], "ready")
        self.assertFalse(result["warm"])
        self.assertEqual([call[0][1] for call in runner.calls if len(call[0]) > 1 and call[0][0] == str(self.npm)],
                         ["ci", "prune"])
        first_call_count = len(runner.calls)
        warm = install_runtime(
            self.runtime,
            node_executable=self.node,
            npm_executable=self.npm,
            source_root=self.source,
            runner=runner,
            system="win32",
            machine="AMD64",
        )
        self.assertTrue(warm["warm"])
        self.assertEqual(len(runner.calls), first_call_count)
        validated = validate_runtime(self.runtime)
        integrity = validated["integrity"]
        self.assertEqual(integrity["schema"], 3)
        self.assertEqual(set(integrity), {
            "schema", "runtime_kind", "sdk_version", "zod_version", "worker_protocol",
            "lock_sha256", "manifest_sha256", "package_json_sha256", "worker_sha256",
            "worker_base_sha256", "worker_initialization_sha256", "worker_results_sha256",
            "worker_support_sha256", "worker_turn_sha256",
            "protocol_sha256", "sdk_session_sha256", "tool_bridge_sha256", "workflow_probe_sha256", "journal_sha256",
            "workflow_sha256", "native_relative", "native_sha256",
            "node_modules_sha256", "node_executable", "node_sha256",
        })
        for relative, field in COMPILED_MODULE_HASHES.items():
            self.assertEqual(integrity[field], hashlib.sha256(
                (validated["target"] / relative).read_bytes(),
            ).hexdigest())
        self.assertEqual(
            {path.relative_to(validated["target"]).as_posix() for path in (validated["target"] / "dist").iterdir()},
            set(COMPILED_MODULE_HASHES),
        )
        self.assertFalse((validated["target"] / "node_modules/typescript").exists())
        self.assertFalse((validated["target"] / "node_modules/@types/node").exists())
        self.assertEqual(resolve_worker_command(self.runtime), [str(self.node.resolve()),
                                                               str(validated["target"] / "dist/worker.js")])

    def test_worker_source_change_creates_new_cold_target_then_reuses_it_warm(self) -> None:
        first, _ = self.install()
        first_name = str(first["runtime"])
        with (self.source / "worker.ts").open("a", encoding="utf-8", newline="\n") as stream:
            stream.write("\n// source identity regression\n")

        second, second_runner = self.install(FakeNpmRunner())

        self.assertFalse(second["warm"])
        self.assertNotEqual(second["runtime"], first_name)
        self.assertEqual(second["runtime"], f"{expected_source_identity(self.source)}-win32-x64")
        self.assertGreater(len(second_runner.calls), 0)
        pointer = json.loads((self.runtime / "current.json").read_text(encoding="utf-8"))
        self.assertEqual(pointer, {
            "schema": 1, "active": second["runtime"], "previous": first_name,
        })

        call_count = len(second_runner.calls)
        third = install_runtime(
            self.runtime,
            node_executable=self.node,
            npm_executable=self.npm,
            source_root=self.source,
            runner=second_runner,
            system="win32",
            machine="AMD64",
        )
        self.assertTrue(third["warm"])
        self.assertEqual(len(second_runner.calls), call_count)

    def test_installed_worker_source_tamper_is_refused(self) -> None:
        self.install()
        target = validate_runtime(self.runtime)["target"]
        with (target / "worker.ts").open("a", encoding="utf-8", newline="\n") as stream:
            stream.write("\n// tamper\n")
        with self.assertRaises(ClaudeRuntimeError) as raised:
            validate_runtime(self.runtime)
        self.assertEqual(raised.exception.field, "runtime_integrity")

    def test_imported_compiled_module_tamper_is_refused(self) -> None:
        self.install()
        target = validate_runtime(self.runtime)["target"]
        for relative in COMPILED_MODULE_HASHES:
            with self.subTest(relative=relative):
                path = target / relative
                original = path.read_bytes()
                path.write_bytes(original + b"// tamper\n")
                with self.assertRaises(ClaudeRuntimeError) as raised:
                    validate_runtime(self.runtime)
                self.assertEqual(raised.exception.field, "runtime_integrity")
                path.write_bytes(original)
                validate_runtime(self.runtime)

    def test_integrity_manifest_requires_exact_v2_shape(self) -> None:
        self.install()
        target = validate_runtime(self.runtime)["target"]
        path = target / runtime_module.INTEGRITY_FILE
        original = json.loads(path.read_text(encoding="utf-8"))
        variants = {
            "old-schema": {**original, "schema": 2},
            "missing-module": {key: value for key, value in original.items() if key != "protocol_sha256"},
            "extra-field": {**original, "unexpected_sha256": "0" * 64},
        }
        for label, value in variants.items():
            with self.subTest(label=label):
                write_json(path, value)
                with self.assertRaises(ClaudeRuntimeError) as raised:
                    validate_runtime(self.runtime)
                self.assertEqual(raised.exception.field, "runtime_integrity")
        write_json(path, original)
        validate_runtime(self.runtime)

    def test_imported_compiled_modules_must_survive_compile_and_prune(self) -> None:
        class DroppingRunner(FakeNpmRunner):
            def __init__(self, phase: str, relative: str) -> None:
                super().__init__()
                self.phase = phase
                self.relative = relative

            def __call__(self, argv, *, cwd, env, **kwargs):
                result = super().__call__(argv, cwd=cwd, env=env, **kwargs)
                args = list(argv)
                is_compile = len(args) > 1 and Path(args[1]).name == "tsc"
                is_prune = len(args) > 1 and args[1] == "prune"
                if (self.phase == "compile" and is_compile) or (self.phase == "prune" and is_prune):
                    (Path(cwd) / self.relative).unlink()
                return result

        for phase, relative in (
            ("compile", "dist/protocol.js"),
            ("prune", "dist/tool_bridge.js"),
        ):
            with self.subTest(phase=phase, relative=relative):
                with self.assertRaises(ClaudeRuntimeError) as raised:
                    self.install(DroppingRunner(phase, relative))
                self.assertEqual(raised.exception.field, "worker_build")
                self.assertFalse((self.runtime / "current.json").exists())

    def test_unhashed_compiled_module_is_rejected(self) -> None:
        """Reject any compiler output not named and hashed by the runtime manifest contract."""
        class ExtraOutputRunner(FakeNpmRunner):
            def __call__(self, argv, *, cwd, env, **kwargs):
                """Materialize the normal fake build plus one deliberately unhashed JavaScript artifact."""
                result = super().__call__(argv, cwd=cwd, env=env, **kwargs)
                args = list(argv)
                if len(args) > 1 and Path(args[1]).name == "tsc":
                    (Path(cwd) / "dist/unhashed.js").write_text("export {};\n", encoding="utf-8")
                return result

        with self.assertRaises(ClaudeRuntimeError) as raised:
            self.install(ExtraOutputRunner())
        self.assertEqual(raised.exception.field, "worker_build")
        self.assertFalse((self.runtime / "current.json").exists())

    def test_authoritative_source_drift_is_refused_until_reinstalled(self) -> None:
        self.install()
        with (self.source / "worker.ts").open("a", encoding="utf-8", newline="\n") as stream:
            stream.write("\n// not deployed yet\n")
        with self.assertRaises(ClaudeRuntimeError) as raised:
            validate_runtime(self.runtime, source_root=self.source)
        self.assertEqual(raised.exception.field, "runtime_integrity")

    def test_install_routes_npm_cache_config_temp_and_never_runs_lifecycle_scripts(self) -> None:
        _, runner = self.install()
        ci, _, env = runner.calls[0]
        self.assertIn("--ignore-scripts", ci)
        self.assertIn("--registry=https://registry.npmjs.org/", ci)
        self.assertIn("--replace-registry-host=never", ci)
        self.assertEqual(Path(env["PATH"].split(os.pathsep)[0]).resolve(), self.node.parent.resolve())
        self.assertEqual(env["NPM_CONFIG_REGISTRY"], "https://registry.npmjs.org/")
        self.assertEqual(env["NPM_CONFIG_REPLACE_REGISTRY_HOST"], "never")
        self.assertEqual(env["NPM_CONFIG_STRICT_SSL"], "true")
        self.assertEqual(env["NPM_CONFIG_IGNORE_SCRIPTS"], "true")
        for key in ("TEMP", "TMP", "TMPDIR", "SQLITE_TMPDIR", "NPM_CONFIG_CACHE", "NPM_CONFIG_USERCONFIG",
                    "NPM_CONFIG_GLOBALCONFIG", "NPM_CONFIG_PREFIX", "NODE_REPL_HISTORY"):
            self.assertTrue(Path(env[key]).resolve().is_relative_to(self.runtime.resolve()), (key, env[key]))
        prune = next(args for args, _, _ in runner.calls if len(args) > 1 and args[1] == "prune")
        self.assertIn("--ignore-scripts", prune)

    def test_install_path_has_one_canonical_key_and_never_adds_current_directory(self) -> None:
        with mock.patch.dict(os.environ, {"Path": ""}, clear=True):
            _, runner = self.install()
        child_env = runner.calls[0][2]
        self.assertEqual([key for key in child_env if key.casefold() == "path"], ["PATH"])
        self.assertEqual(child_env["PATH"], str(self.node.parent))

    def test_runtime_child_environment_strips_credentials_tokens_and_node_injection(self) -> None:
        inherited = {
            "Path": "D:\\tools",
            "MiXeD_Session_Token": "secret",
            "provider_CREDENTIALS_file": "secret-file",
            "NODE_OPTIONS": "--require=attacker.js",
            "node_path": "D:\\attacker",
            "OTEL_EXPORTER_OTLP_HEADERS": "authorization=secret",
            "NPM_CONFIG_REGISTRY": "https://attacker.invalid/",
            "npm_config_proxy": "https://attacker.invalid/",
            "HTTPS_PROXY": "https://attacker.invalid/",
            "NODE_EXTRA_CA_CERTS": "D:\\attacker-ca.pem",
        }
        with mock.patch.dict(os.environ, inherited, clear=True):
            env = _npm_environment(self.runtime)
        normalized = {key.casefold(): value for key, value in env.items()}
        self.assertEqual(normalized["path"], "D:\\tools")
        self.assertEqual([key for key in env if key.casefold() == "path"], ["PATH"])
        self.assertEqual(normalized["npm_config_registry"], "https://registry.npmjs.org/")
        self.assertNotEqual(normalized["npm_config_registry"], inherited["NPM_CONFIG_REGISTRY"])
        for key in inherited:
            if key not in {"Path", "NPM_CONFIG_REGISTRY"}:
                self.assertNotIn(key.casefold(), normalized)

    def test_invalid_staged_integrity_is_not_published(self) -> None:
        real_write = runtime_module._write_json_atomic

        def write_then_tamper(path: Path, value: dict[str, object]) -> None:
            real_write(path, value)
            if path.name == runtime_module.INTEGRITY_FILE:
                (path.parent / "dist/worker.js").write_text("tampered", encoding="utf-8")

        with mock.patch.object(runtime_module, "_write_json_atomic", side_effect=write_then_tamper):
            with self.assertRaises(ClaudeRuntimeError) as raised:
                self.install()
        self.assertEqual(raised.exception.field, "runtime_integrity")
        self.assertFalse((self.runtime / "current.json").exists())
        published = [
            entry for entry in self.runtime.iterdir()
            if entry.is_dir() and not entry.name.startswith(".") and entry.name != "_npm"
        ]
        self.assertEqual(published, [])

    def test_missing_native_and_wrong_lock_fail_closed_without_pointer(self) -> None:
        with self.assertRaises(ClaudeRuntimeError) as missing_native:
            self.install(FakeNpmRunner(native=False))
        self.assertEqual(missing_native.exception.field, "native_binary")
        self.assertFalse((self.runtime / "current.json").exists())

        other = self.root / "bad-source"
        shutil.copytree(self.source, other)
        write_json(other / "package-lock.json", package_lock(sdk_version="0.3.206"))
        calls = FakeNpmRunner()
        with self.assertRaises(ClaudeRuntimeError) as wrong_lock:
            self.install(calls, source=other)
        self.assertEqual(wrong_lock.exception.field, "package_lock.dependencies")
        self.assertEqual(calls.calls, [])

    def test_lock_sources_integrity_root_and_all_native_packages_fail_closed_before_npm(self) -> None:
        cases: list[tuple[str, str, object]] = []

        def mutate_entry(field: str, value: object) -> object:
            def mutate(lock: dict[str, object]) -> None:
                packages = lock["packages"]
                assert isinstance(packages, dict)
                zod = packages["node_modules/zod"]
                assert isinstance(zod, dict)
                if value is None:
                    zod.pop(field, None)
                else:
                    zod[field] = value
            return mutate

        cases.extend((
            ("foreign-host", "package_lock.source", mutate_entry(
                "resolved", "https://attacker.invalid/zod.tgz",
            )),
            ("local-file", "package_lock.source", mutate_entry("resolved", "file:../zod")),
            ("query-bearing-url", "package_lock.source", mutate_entry(
                "resolved", "https://registry.npmjs.org/zod/-/zod-4.4.3.tgz?token=secret",
            )),
            ("link", "package_lock.source", mutate_entry("link", True)),
            ("missing-integrity", "package_lock.integrity", mutate_entry("integrity", None)),
            ("weak-integrity", "package_lock.integrity", mutate_entry("integrity", "sha1-Zm9v")),
            ("short-sha512", "package_lock.integrity", mutate_entry("integrity", "sha512-Zm9v")),
            ("invalid-sha512", "package_lock.integrity", mutate_entry("integrity", "sha512-***")),
        ))

        def drift_root(lock: dict[str, object]) -> None:
            packages = lock["packages"]
            assert isinstance(packages, dict)
            root = packages[""]
            assert isinstance(root, dict)
            root["version"] = "9.9.9"

        def drift_top_level_root(lock: dict[str, object]) -> None:
            lock["name"] = "attacker-worker"

        def downgrade_lock(lock: dict[str, object]) -> None:
            lock["lockfileVersion"] = 2

        def remove_native(lock: dict[str, object]) -> None:
            packages = lock["packages"]
            assert isinstance(packages, dict)
            packages.pop(f"node_modules/{runtime_module._NATIVE_PACKAGES[0]}")

        def make_native_required(lock: dict[str, object]) -> None:
            packages = lock["packages"]
            assert isinstance(packages, dict)
            native = packages[f"node_modules/{runtime_module._NATIVE_PACKAGES[0]}"]
            assert isinstance(native, dict)
            native.pop("optional")

        cases.extend((
            ("root-drift", "package_lock.root", drift_root),
            ("top-level-root-drift", "package_lock.root", drift_top_level_root),
            ("lockfile-v2", "package_lock.version", downgrade_lock),
            ("missing-native", "package_lock.native_packages", remove_native),
            ("nonoptional-native", "package_lock.native_packages", make_native_required),
        ))

        for name, expected_field, mutate in cases:
            with self.subTest(name=name):
                source = self.root / f"bad-lock-{name}"
                shutil.copytree(self.source, source)
                lock = package_lock()
                assert callable(mutate)
                mutate(lock)
                write_json(source / "package-lock.json", lock)
                runner = FakeNpmRunner()
                with self.assertRaises(ClaudeRuntimeError) as raised:
                    self.install(runner, source=source)
                self.assertEqual(raised.exception.field, expected_field)
                self.assertEqual(runner.calls, [])

    def test_tamper_is_refused_and_capability_never_exposes_paths(self) -> None:
        self.install()
        ready = runtime_capability(self.runtime)
        self.assertEqual(ready, {
            "runtime_kind": "claude-agent-sdk",
            "runtime_version": SDK_VERSION,
            "runtime_status": "ready",
            "worker_protocol": 1,
        })
        worker = Path(resolve_worker_command(self.runtime)[1])
        worker.write_text("tampered", encoding="utf-8")
        with self.assertRaises(ClaudeRuntimeError):
            validate_runtime(self.runtime)
        unavailable = runtime_capability(self.runtime)
        self.assertEqual(unavailable["runtime_status"], "unavailable")
        self.assertNotIn(str(self.runtime), json.dumps(unavailable))

    def test_installed_dependency_tree_tamper_is_refused(self) -> None:
        self.install()
        target = validate_runtime(self.runtime)["target"]
        (target / "node_modules/@anthropic-ai/claude-agent-sdk/index.js").write_text(
            "export const query = false;\n", encoding="utf-8")
        with self.assertRaises(ClaudeRuntimeError) as raised:
            validate_runtime(self.runtime)
        self.assertEqual(raised.exception.field, "installed_packages")

    def test_stale_pointer_is_repaired_and_previous_runtime_is_retained(self) -> None:
        first, _ = self.install()
        first_name = str(first["runtime"])
        write_json(self.source / "package-lock.json", package_lock(marker="second"))
        second, _ = self.install(FakeNpmRunner())
        pointer = json.loads((self.runtime / "current.json").read_text(encoding="utf-8"))
        self.assertEqual(pointer["active"], second["runtime"])
        self.assertEqual(pointer["previous"], first_name)
        self.assertTrue((self.runtime / first_name).is_dir())
        pointer["active"] = f"{'0' * 64}-win32-x64"
        write_json(self.runtime / "current.json", pointer)
        repaired, runner = self.install(FakeNpmRunner())
        self.assertTrue(repaired["warm"])
        self.assertEqual(runner.calls, [])

        warm_again, runner = self.install(FakeNpmRunner())
        self.assertTrue(warm_again["warm"])
        self.assertEqual(runner.calls, [])
        preserved = json.loads((self.runtime / "current.json").read_text(encoding="utf-8"))
        self.assertEqual(preserved["previous"], first_name)

    def test_failed_stage_does_not_block_same_process_retry(self) -> None:
        with self.assertRaises(ClaudeRuntimeError) as raised:
            self.install(FakeNpmRunner(native=False))
        self.assertEqual(raised.exception.field, "native_binary")
        self.assertEqual(sorted(self.runtime.glob(f".partial-{os.getpid()}-*")), [])

        repaired, runner = self.install(FakeNpmRunner())
        self.assertFalse(repaired["warm"])
        self.assertGreater(len(runner.calls), 0)
        self.assertEqual(validate_runtime(self.runtime)["pointer"]["active"], repaired["runtime"])
