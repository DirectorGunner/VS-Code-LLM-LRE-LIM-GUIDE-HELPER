"""Static test mixins for tool_gateway."""

from __future__ import annotations

from tests._tool_gateway_support import (
    LIST_FILES,
    PROPOSE_CHANGES,
    Path,
    READ_FILE,
    RUN_PROCESS,
    SEARCH_TEXT,
    ToolContext,
    ToolGateway,
    WORK_ROOT,
    WorkspaceProposalExecutor,
    _decision,
    hashlib,
    json,
    mock,
    os,
    policy,
    sys,
    tempfile,
    threading,
    time,
)
class ToolGatewayTestPart1:
    def setUp(self) -> None:
        WORK_ROOT.mkdir(parents=True, exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(prefix="plane-", dir=WORK_ROOT)
        self.root = Path(self.temp.name)
        self.actions: list[policy.RequestedAction] = []
        self.gateways: list[ToolGateway] = []
        self.context = ToolContext(
            actor=policy.Actor("claude", "session-test", 7, thread_id="turn-test"),
            current_epoch=7,
            tool_call_id="tool-test",
        )

    def tearDown(self) -> None:
        for gateway in reversed(self.gateways):
            gateway.close()
        self.temp.cleanup()

    def gateway(self, result: str = policy.ALLOW, **kwargs):
        def decide(action: policy.RequestedAction, _epoch: int) -> policy.Decision:
            self.actions.append(action)
            return _decision(result)

        gateway = ToolGateway(self.root, decide=decide, **kwargs)
        self.gateways.append(gateway)
        return gateway

    def policy_gateway(self, mode: str, **kwargs) -> ToolGateway:
        snapshot = policy.build_policy_snapshot(
            "claude", mode, str(self.root), [], [], protected_paths=[], vendor_config_paths=[],
        )
        gateway = ToolGateway(self.root, decide=snapshot.decide, **kwargs)
        self.gateways.append(gateway)
        return gateway

    def proposal_baselines(self, proposal):
        executor = WorkspaceProposalExecutor(self.root)
        try:
            return executor.prepare(proposal).baselines
        finally:
            executor.close()

    def test_governed_utf8_read_is_ranged_hashed_and_policy_gated(self) -> None:
        (self.root / "note.txt").write_bytes(b"one\ntwo\nthree\n")
        result = self.gateway().execute(
            READ_FILE,
            {"path": "note.txt", "start_line": 2, "end_line": 2},
            self.context,
        )
        self.assertEqual(result["status"], "OK")
        self.assertEqual(result["result"]["text"], "two\n")
        self.assertTrue(result["result"]["truncated"])
        self.assertEqual(self.actions[0].verb, "file_read")
        self.assertEqual(self.actions[0].targets, ("note.txt",))

    def test_large_source_allows_bounded_range_with_full_hash_and_no_source_size_rejection(self) -> None:
        content = "".join(f"line-{index:04} " + "x" * 180 + "\n" for index in range(3_000))
        encoded = content.encode("utf-8")
        self.assertGreater(len(encoded), 256 * 1024)
        (self.root / "large.txt").write_bytes(encoded)

        result = self.gateway().execute(
            READ_FILE,
            {"path": "large.txt", "start_line": 2_500, "end_line": 2_501, "max_bytes": 1_024},
            self.context,
        )

        self.assertEqual(result["status"], "OK")
        self.assertEqual(result["result"]["text"], "".join(content.splitlines(keepends=True)[2_499:2_501]))
        self.assertEqual(result["result"]["total_lines"], 3_000)
        self.assertEqual(result["result"]["sha256"], hashlib.sha256(encoded).hexdigest())
        self.assertTrue(result["result"]["truncated"])

    def test_large_unselected_line_stays_bounded_but_late_binary_still_denies(self) -> None:
        (self.root / "wide.txt").write_bytes(b"z" * (300 * 1024) + b"\nselected\n")
        ranged = self.gateway().execute(
            READ_FILE,
            {"path": "wide.txt", "start_line": 2, "end_line": 2, "max_bytes": 32},
            self.context,
        )
        self.assertEqual(ranged["status"], "OK")
        self.assertEqual(ranged["result"]["text"], "selected\n")

        (self.root / "late-binary.txt").write_bytes(b"selected\n" + b"x" * (300 * 1024) + b"\x00")
        denied = self.gateway().execute(
            READ_FILE,
            {"path": "late-binary.txt", "start_line": 1, "end_line": 1, "max_bytes": 32},
            self.context,
        )
        self.assertEqual(denied["code"], "DENIED_TOOL_BINARY")

    def test_read_rejects_binary_oversize_unknown_fields_and_escape(self) -> None:
        (self.root / "binary.bin").write_bytes(b"abc\x00def")
        gateway = self.gateway()
        self.assertEqual(
            gateway.execute(READ_FILE, {"path": "binary.bin"}, self.context)["code"],
            "DENIED_TOOL_BINARY",
        )
        (self.root / "text.txt").write_text("abcdef", encoding="utf-8")
        with mock.patch(
            "kaizen_components.orchestration.tool_gateway_operations.core_files.READ_MAX_BYTES",
            3,
        ):
            self.assertEqual(
                gateway.execute(READ_FILE, {"path": "text.txt"}, self.context)["code"],
                "DENIED_TOOL_TOO_LARGE",
            )
        self.assertEqual(
            gateway.execute(READ_FILE, {"path": "binary.bin", "raw": True}, self.context)["code"],
            "DENIED_TOOL_INPUT_INVALID",
        )
        self.assertEqual(
            gateway.execute(READ_FILE, {"path": "../outside.txt"}, self.context)["code"],
            "DENIED_TOOL_PATH_INVALID",
        )

    def test_every_existing_reparse_component_is_rejected(self) -> None:
        target = self.root / "real"
        target.mkdir()
        (target / "value.txt").write_text("x", encoding="utf-8")
        link = self.root / "link"
        try:
            link.symlink_to(target, target_is_directory=True)
            gateway = self.gateway()
            result = gateway.execute(READ_FILE, {"path": "link/value.txt"}, self.context)
        except OSError:
            link.mkdir()
            (link / "value.txt").write_text("x", encoding="utf-8")
            gateway = self.gateway()
            original = gateway._is_reparse
            self.assertFalse(original(link), "fallback emulates reparse detection on a real directory")
            with mock.patch.object(
                gateway,
                "_is_reparse",
                side_effect=lambda path: path == link or original(path),
            ):
                result = gateway.execute(READ_FILE, {"path": "link/value.txt"}, self.context)
        self.assertEqual(result["code"], "DENIED_TOOL_PATH_REPARSE")

    def test_list_is_sorted_bounded_and_never_descends_past_depth(self) -> None:
        (self.root / "b.txt").write_text("b", encoding="utf-8")
        (self.root / "A.txt").write_text("a", encoding="utf-8")
        (self.root / "dir").mkdir()
        (self.root / "dir" / "deep.txt").write_text("deep", encoding="utf-8")
        result = self.gateway().execute(
            LIST_FILES,
            {"path": ".", "max_depth": 0, "max_entries": 2},
            self.context,
        )
        self.assertEqual(result["status"], "OK")
        self.assertEqual([item["path"] for item in result["result"]["entries"]], ["A.txt", "b.txt"])
        self.assertTrue(result["result"]["truncated"])
        self.assertNotIn("dir/deep.txt", [item["path"] for item in result["result"]["entries"]])
        with mock.patch(
            "kaizen_components.orchestration.tool_gateway_operations.core_files.STRUCTURED_OUTPUT_MAX_BYTES",
            4,
        ):
            byte_bounded = self.gateway().execute(LIST_FILES, {"path": "."}, self.context)
        self.assertEqual(byte_bounded["result"]["entries"], [])
        self.assertTrue(byte_bounded["result"]["truncated"])

    def test_search_supports_literal_regex_bounds_and_binary_skip(self) -> None:
        (self.root / "a.txt").write_text("Alpha one\nbeta 22\n", encoding="utf-8")
        (self.root / "b.txt").write_text("alpha two\n", encoding="utf-8")
        (self.root / "raw.bin").write_bytes(b"alpha\x00hidden")
        gateway = self.gateway()
        literal = gateway.execute(
            SEARCH_TEXT,
            {"query": "ALPHA", "mode": "literal", "glob": "*.txt"},
            self.context,
        )
        self.assertEqual([item["path"] for item in literal["result"]["matches"]], ["a.txt", "b.txt"])
        regex = gateway.execute(
            SEARCH_TEXT,
            {"query": r"\d{2}$", "mode": "regex", "case_sensitive": True},
            self.context,
        )
        self.assertEqual(regex["result"]["matches"][0]["line"], 2)
        self.assertEqual(regex["result"]["skipped_binary"], 1)
        invalid = gateway.execute(SEARCH_TEXT, {"query": "(", "mode": "regex"}, self.context)
        self.assertEqual(invalid["code"], "DENIED_TOOL_REGEX_INVALID")

    def test_list_and_search_defaults_match_the_model_schema_without_search_depth(self) -> None:
        for index in range(210):
            (self.root / f"entry-{index:03}.txt").write_text("needle", encoding="utf-8")
        default_list = self.gateway().execute(LIST_FILES, {"path": "."}, self.context)
        self.assertEqual(default_list["status"], "OK")
        self.assertEqual(len(default_list["result"]["entries"]), 210)
        self.assertFalse(default_list["result"]["truncated"])

        lines = "".join(f"needle {index}\n" for index in range(110))
        (self.root / "matches.txt").write_text(lines, encoding="utf-8")
        default_search = self.gateway().execute(
            SEARCH_TEXT, {"query": "needle", "path": "matches.txt"}, self.context,
        )
        self.assertEqual(default_search["status"], "OK")
        self.assertEqual(len(default_search["result"]["matches"]), 110)
        self.assertFalse(default_search["result"]["truncated"])

        unadvertised = self.gateway().execute(
            SEARCH_TEXT, {"query": "needle", "max_depth": 1}, self.context,
        )
        self.assertEqual(unadvertised["code"], "DENIED_TOOL_INPUT_INVALID")

    def test_list_and_search_glob_bound_matches_worker_schema(self) -> None:
        accepted = self.gateway().execute(
            LIST_FILES, {"glob": "x" * 1_024}, self.context,
        )
        self.assertEqual(accepted["status"], "OK")
        denied = self.gateway().execute(
            SEARCH_TEXT, {"query": "x", "glob": "x" * 1_025}, self.context,
        )
        self.assertEqual(denied["code"], "DENIED_TOOL_INPUT_INVALID")

    def test_process_is_direct_argv_owned_bounded_and_reports_unknown_effects(self) -> None:
        result = self.gateway().execute(
            RUN_PROCESS,
            {"executable": sys.executable, "argv": ["-c", "print('direct-ok')"], "timeout_ms": 10_000},
            self.context,
        )
        self.assertEqual(result["status"], "OK")
        self.assertEqual(result["result"]["exit_code"], 0)
        self.assertEqual(result["result"]["stdout"].strip(), "direct-ok")
        self.assertTrue(result["result"]["effects_unknown"])
        self.assertEqual(self.actions[0].verb, "exec")

    def test_process_environment_is_allowlisted_scrubbed_and_workspace_scoped(self) -> None:
        secrets = {
            "OPENAI_API_KEY": "openai-tool-gateway-secret",
            "ANTHROPIC_API_KEY": "anthropic-tool-gateway-secret",
            "KAIZEN_TEST_SECRET": "ambient-tool-gateway-secret",
            "LC_CTYPE": "ambient-tool-gateway-locale",
        }
        probe = "import json,os; print(json.dumps(dict(os.environ), sort_keys=True))"
        with mock.patch.dict(os.environ, secrets, clear=False):
            result = self.gateway().execute(
                RUN_PROCESS,
                {"executable": sys.executable, "argv": ["-c", probe], "timeout_ms": 10_000},
                self.context,
            )
        self.assertEqual(result["status"], "OK", result)
        observed = json.loads(result["result"]["stdout"])
        allowed = {
            "PATH", "PATHEXT", "SYSTEMROOT", "WINDIR", "SystemDrive",
            "HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA", "TEMP", "TMP", "TMPDIR",
            "PYTHONUTF8", "PYTHONIOENCODING", "SQLITE_TMPDIR", "XDG_CACHE_HOME",
            "PYTHONPYCACHEPREFIX", "NPM_CONFIG_CACHE", "NODE_REPL_HISTORY",
        }
        interpreter_added = {"LC_CTYPE"} if os.name == "posix" else set()
        self.assertLessEqual(
            {key.casefold() for key in observed},
            {key.casefold() for key in allowed | interpreter_added},
        )
        for key in secrets.keys() - {"LC_CTYPE"}:
            self.assertNotIn(key, observed)
        if os.name == "posix":
            self.assertIn("LC_CTYPE", observed)
            self.assertNotEqual(observed["LC_CTYPE"], secrets["LC_CTYPE"])
        else:
            self.assertNotIn("LC_CTYPE", observed)
        runtime = (self.root / "AI" / "runtime" / "orchestration" / "tool-runtime").resolve()
        for key in (
            "HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA", "TEMP", "TMP", "TMPDIR",
            "SQLITE_TMPDIR", "XDG_CACHE_HOME",
        ):
            self.assertEqual(Path(observed[key]).resolve(), runtime)
        self.assertEqual(Path(observed["PYTHONPYCACHEPREFIX"]).resolve(), runtime / "pycache")
        self.assertEqual(Path(observed["NPM_CONFIG_CACHE"]).resolve(), runtime / "npm-cache")
        self.assertEqual(Path(observed["NODE_REPL_HISTORY"]).resolve(), runtime / "node_repl_history")
        self.assertEqual(observed["PYTHONUTF8"], "1")
        self.assertEqual(observed["PYTHONIOENCODING"], "utf-8")

    def test_process_rejects_every_unadvertised_side_channel(self) -> None:
        gateway = self.gateway()
        for field, value in (("env", {}), ("stdin", "x"), ("detach", True)):
            result = gateway.execute(
                RUN_PROCESS,
                {"executable": sys.executable, "argv": ["-V"], field: value},
                self.context,
            )
            self.assertEqual(result["code"], "DENIED_TOOL_INPUT_INVALID")

    def test_worker_facing_process_and_proposal_boundaries_match_gateway(self) -> None:
        spawner = mock.Mock(side_effect=RuntimeError("bounded input reached owned spawn seam"))
        gateway = self.gateway(spawner=spawner)

        accepted_count = gateway.execute(
            RUN_PROCESS,
            {"executable": sys.executable, "argv": [""] * 64},
            self.context,
        )
        self.assertEqual(accepted_count["code"], "ERROR_TOOL_PROCESS_SPAWN")
        self.assertEqual(spawner.call_count, 1)
        denied_count = gateway.execute(
            RUN_PROCESS,
            {"executable": sys.executable, "argv": [""] * 65},
            self.context,
        )
        self.assertEqual(denied_count["code"], "DENIED_TOOL_INPUT_INVALID")
        self.assertEqual(spawner.call_count, 1)

        accepted_utf8 = gateway.execute(
            RUN_PROCESS,
            {"executable": sys.executable, "argv": ["é" * 2_048]},
            self.context,
        )
        self.assertEqual(accepted_utf8["code"], "ERROR_TOOL_PROCESS_SPAWN")
        self.assertEqual(spawner.call_count, 2)
        denied_utf8 = gateway.execute(
            RUN_PROCESS,
            {"executable": sys.executable, "argv": ["é" * 2_049]},
            self.context,
        )
        self.assertEqual(denied_utf8["code"], "DENIED_TOOL_INPUT_INVALID")
        self.assertEqual(spawner.call_count, 2)

        accepted_query = gateway.execute(
            SEARCH_TEXT, {"query": "é" * 2_048}, self.context,
        )
        self.assertEqual(accepted_query["status"], "OK")
        denied_query = gateway.execute(
            SEARCH_TEXT, {"query": "é" * 2_049}, self.context,
        )
        self.assertEqual(denied_query["code"], "DENIED_TOOL_INPUT_INVALID")

        accepted_summary = gateway.execute(
            PROPOSE_CHANGES,
            {"summary": "s" * 256, "changes": [{"kind": "create", "path": "x.txt", "content": "x"}]},
            self.context,
        )
        self.assertEqual(accepted_summary["code"], "DENIED_TOOL_UNSUPPORTED")
        denied_summary = gateway.execute(
            PROPOSE_CHANGES,
            {"summary": "s" * 257, "changes": [{"kind": "create", "path": "x.txt", "content": "x"}]},
            self.context,
        )
        self.assertEqual(denied_summary["code"], "DENIED_TOOL_INPUT_INVALID")
        blank_summary = gateway.execute(
            PROPOSE_CHANGES,
            {"summary": "   ", "changes": [{"kind": "create", "path": "x.txt", "content": "x"}]},
            self.context,
        )
        self.assertEqual(blank_summary["code"], "DENIED_TOOL_INPUT_INVALID")

    def test_process_timeout_is_a_fatal_signal(self) -> None:
        result = self.gateway().execute(
            RUN_PROCESS,
            {"executable": sys.executable, "argv": ["-c", "import time;time.sleep(2)"], "timeout_ms": 1_000},
            self.context,
        )
        self.assertEqual(result["code"], "DENIED_TOOL_PROCESS_TIMEOUT")
        self.assertTrue(result["fatal"])
        self.assertTrue(result["effects_unknown"])
        self.assertTrue(result["timed_out"])

    def test_cancel_joins_a_long_running_owned_process(self) -> None:
        gateway = self.gateway()
        result: dict[str, object] = {}

        def run() -> None:
            result.update(gateway.execute(
                RUN_PROCESS,
                {"executable": sys.executable, "argv": ["-c", "import time;time.sleep(30)"],
                 "timeout_ms": 60_000},
                self.context,
            ))

        thread = threading.Thread(target=run)
        thread.start()
        for _attempt in range(100):
            with gateway._active_lock:
                if gateway._active_processes:
                    break
            time.sleep(0.01)
        canceled = gateway.cancel_active_processes(5.0)
        thread.join(timeout=5.0)
        self.assertFalse(thread.is_alive())
        self.assertTrue(canceled["termination_proven"])
        self.assertEqual(result["code"], "DENIED_TOOL_PROCESS_CANCELED")
        self.assertTrue(result["fatal"])
