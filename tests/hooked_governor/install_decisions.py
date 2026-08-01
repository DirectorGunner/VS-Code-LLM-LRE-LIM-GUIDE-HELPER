"""Static test mixins for hooked_governor."""

from __future__ import annotations

from tests._hooked_governor_support import (
    KaizenDenied,
    Path,
    _rmtree,
    _run_recorder,
    engine,
    hooked,
    json,
    mock,
    os,
    pretool_payload,
    prompt_payload,
    subprocess,
    tempfile,
)
class HooksInstallerTestPart1:

    def setUp(self) -> None:
        self.root = Path(tempfile.mkdtemp(prefix="kaizen-hooks-"))
        self.addCleanup(_rmtree, self.root)
        # A real git repo so the ls-files tracking check has something to answer.
        self._git("init", "-q")
        self._git("config", "user.email", "t@example.com")
        self._git("config", "user.name", "t")
        env = dict(os.environ)
        env["KAIZEN_REPO_ROOT"] = str(self.root)
        # Import inside the test env so paths resolve; construct the Supervisor bound to this root.
        from kaizen_components.orchestration.supervisor import Supervisor  # noqa: E402

        self.sup = Supervisor(repo_root=self.root)
        # Installer/decision unit tests run in-process after db.py is already imported for the real repo.
        # Suppress enrichment here so these unit checks cannot create project C1/T5 rows; the isolated
        # subprocess recording suites below own all real-ledger assertions.
        self.sup._record_hook_decision = lambda _payload, _response: None

    def _git(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run(["git", *args], cwd=str(self.root), capture_output=True, text=True, timeout=30)

    def test_install_verify_remove_verify_cycle(self) -> None:
        r1 = self.sup._handle_hooks("hooks/install", {"mode": "hooked-strict"})
        self.assertEqual(r1["status"], "OK")
        self.assertTrue(r1["installed"])
        self.assertFalse(r1["skipped"])  # cold install does work
        self.assertTrue(Path(r1["path"]).is_file())

        v1 = self.sup._handle_hooks("hooks/verify", {})
        self.assertTrue(v1["installed"])
        self.assertEqual(
            set(v1["events"]),
            set(hooked.HOOK_EVENTS),
        )
        self.assertTrue(all(v1["events"].values()))
        self.assertTrue(set(hooked.EXCLUDED_OBSERVE_EVENTS).isdisjoint(v1["events"]))

        rm = self.sup._handle_hooks("hooks/remove", {})
        self.assertTrue(rm["removed"])

        v2 = self.sup._handle_hooks("hooks/verify", {})
        self.assertFalse(v2["installed"])

    def test_install_twice_is_skip_warm(self) -> None:
        first = self.sup._handle_hooks("hooks/install", {"mode": "hooked-strict"})
        self.assertFalse(first["skipped"])
        second = self.sup._handle_hooks("hooks/install", {"mode": "hooked-strict"})
        self.assertTrue(second["installed"])
        self.assertTrue(second["skipped"])  # warm re-run does NO write (validate-and-skip-warm)

    def test_installed_shape_uses_only_documented_hook_fields(self) -> None:
        result = self.sup._handle_hooks("hooks/install", {"mode": "hooked-observe"})
        self.assertEqual(result["status"], "OK")
        settings = json.loads(
            (self.root / ".claude" / "settings.local.json").read_text(encoding="utf-8")
        )
        for event, entries in settings["hooks"].items():
            with self.subTest(event=event):
                self.assertIn(event, hooked.HOOK_EVENTS)
                self.assertEqual(len(entries), 1)
                self.assertLessEqual(set(entries[0]), {"matcher", "hooks"})
                self.assertEqual(len(entries[0]["hooks"]), 1)
                self.assertEqual(
                    set(entries[0]["hooks"][0]),
                    {"type", "command", "timeout"},
                )
        self.assertEqual(
            result["excluded_events"],
            {
                "Setup": "bootstrap can run before the capture plane exists",
                "FileChanged": "a matcher defines a literal watch list and cannot safely mean every file",
                "WorktreeCreate": "registration replaces Claude's default worktree creation",
            },
        )
        self.assertIn("WorktreeRemove", settings["hooks"])
        self.assertTrue(set(hooked.EXCLUDED_OBSERVE_EVENTS).isdisjoint(settings["hooks"]))

    def test_malformed_settings_are_denied_without_rewrite(self) -> None:
        path = self.root / ".claude" / "settings.local.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        cases = {
            "invalid-json": b"{",
            "non-object": b"[]",
            "hooks-non-object": b'{"hooks":[]}',
            "event-non-list": b'{"hooks":{"PreToolUse":{}}}',
        }
        for label, original in cases.items():
            with self.subTest(case=label):
                path.write_bytes(original)
                for op, args in (
                    ("hooks/install", {"mode": "hooked-observe"}),
                    ("hooks/verify", {}),
                    ("hooks/remove", {}),
                ):
                    result = self.sup._handle_hooks(op, args)
                    self.assertEqual(result["status"], "DENIED")
                    self.assertEqual(result["code"], "DENIED_HOOKS_SETTINGS_MALFORMED")
                    self.assertEqual(path.read_bytes(), original)

    def test_unknown_git_tracking_is_reported_read_only_and_denies_mutation(self) -> None:
        path = self.root / ".claude" / "settings.local.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("{}", encoding="utf-8")
        denial = KaizenDenied(
            "DENIED_HOOKS_TRACKING_UNPROVEN",
            {"required_action": "restore bounded git status checks"},
            exit_code=2,
        )
        with mock.patch.object(self.sup, "_is_git_tracked", side_effect=denial):
            verified = self.sup._handle_hooks("hooks/verify", {})
            installed = self.sup._handle_hooks("hooks/install", {"mode": "hooked-observe"})
            removed = self.sup._handle_hooks("hooks/remove", {})
        self.assertEqual(verified["status"], "OK")
        self.assertIsNone(verified["tracked"])
        self.assertEqual(verified["tracking_state"], "unknown")
        self.assertEqual(verified["tracking_code"], "DENIED_HOOKS_TRACKING_UNPROVEN")
        self.assertEqual(installed["code"], "DENIED_HOOKS_TRACKING_UNPROVEN")
        self.assertEqual(removed["code"], "DENIED_HOOKS_TRACKING_UNPROVEN")

    def test_codex_unknown_git_tracking_is_reported_read_only_and_denies_mutation(self) -> None:
        path = self.root / ".codex" / "hooks.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("{}", encoding="utf-8")
        denial = KaizenDenied(
            "DENIED_HOOKS_TRACKING_UNPROVEN",
            {"required_action": "restore bounded git status checks"},
            exit_code=2,
        )
        with mock.patch.object(self.sup, "_is_git_tracked", side_effect=denial):
            verified = self.sup._handle_hooks("hooks/verify", {"provider": "codex"})
            installed = self.sup._handle_hooks("hooks/install", {"provider": "codex"})
            removed = self.sup._handle_hooks("hooks/remove", {"provider": "codex"})
        self.assertEqual(verified["status"], "OK")
        self.assertIsNone(verified["tracked"])
        self.assertEqual(verified["tracking_state"], "unknown")
        self.assertEqual(verified["tracking_code"], "DENIED_HOOKS_TRACKING_UNPROVEN")
        self.assertEqual(installed["code"], "DENIED_HOOKS_TRACKING_UNPROVEN")
        self.assertEqual(removed["code"], "DENIED_HOOKS_TRACKING_UNPROVEN")

    def test_codex_install_rechecks_path_before_write(self) -> None:
        path = self.root / ".codex" / "hooks.json"
        calls = 0

        def shifting_path() -> Path:
            nonlocal calls
            calls += 1
            if calls == 1:
                return path
            raise KaizenDenied(
                "DENIED_CODEX_HOOKS_PATH",
                {"required_action": "Codex hooks path changed before write"},
                exit_code=2,
            )

        with mock.patch.object(self.sup, "_codex_hooks_path", side_effect=shifting_path):
            result = self.sup._handle_hooks("hooks/install", {"provider": "codex"})
        self.assertEqual(result["status"], "DENIED")
        self.assertEqual(result["code"], "DENIED_CODEX_HOOKS_PATH")
        self.assertFalse(path.exists())

    def test_claude_and_codex_hook_paths_refuse_symlinked_parents(self) -> None:
        from kaizen_components.orchestration.supervisor import Supervisor

        for provider, directory, filename, expected_code in (
            ("claude", ".claude", "settings.local.json", "DENIED_HOOKS_SETTINGS_PATH"),
            ("codex", ".codex", "hooks.json", "DENIED_CODEX_HOOKS_PATH"),
        ):
            with self.subTest(provider=provider):
                workspace = self.root / f"symlink-{provider}"
                workspace.mkdir()
                parent = workspace / directory
                parent.mkdir()
                sup = Supervisor(repo_root=workspace)
                sup._is_git_tracked = lambda _path: False
                args = {"provider": provider}
                if provider == "claude":
                    args["mode"] = "hooked-observe"
                original = Path.is_symlink

                def is_symlink(candidate: Path) -> bool:
                    return candidate == parent or original(candidate)

                with mock.patch.object(Path, "is_symlink", autospec=True, side_effect=is_symlink):
                    result = sup._handle_hooks("hooks/install", args)
                self.assertEqual(result["status"], "DENIED")
                self.assertEqual(result["code"], expected_code)
                self.assertFalse((parent / filename).exists())

    def test_install_preserves_user_hooks(self) -> None:
        # A pre-existing user hook for a DIFFERENT event must survive the install/remove cycle.
        path = self.root / ".claude" / "settings.local.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"hooks": {"PostToolUse": [{"matcher": "*", "hooks": [
            {"type": "command", "command": "echo user"}]}]}}), encoding="utf-8")
        self.sup._handle_hooks("hooks/install", {"mode": "hooked-strict"})
        after = json.loads(path.read_text(encoding="utf-8"))
        self.assertIn("PostToolUse", after["hooks"])  # user's event preserved
        self.assertIn("PreToolUse", after["hooks"])    # ours added
        self.sup._handle_hooks("hooks/remove", {})
        after_rm = json.loads(path.read_text(encoding="utf-8"))
        self.assertIn("PostToolUse", after_rm["hooks"])  # user's event still there after remove
        self.assertNotIn("PreToolUse", after_rm.get("hooks", {}))  # ours gone

    def test_install_preserves_user_hook_on_same_event(self) -> None:
        path = self.root / ".claude" / "settings.local.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        user_entry = {"matcher": "Bash", "hooks": [{"type": "command", "command": "echo user"}]}
        path.write_text(json.dumps({"hooks": {"PreToolUse": [user_entry]}}), encoding="utf-8")

        self.sup._handle_hooks("hooks/install", {"mode": "hooked-strict"})
        installed = json.loads(path.read_text(encoding="utf-8"))["hooks"]["PreToolUse"]
        self.assertIn(user_entry, installed)
        self.assertEqual(
            sum(self.sup._owned_hook_mode("PreToolUse", entry) is not None for entry in installed),
            1,
        )
        self.assertNotIn("_kaizen", path.read_text(encoding="utf-8"))

        self.sup._handle_hooks("hooks/remove", {})
        removed = json.loads(path.read_text(encoding="utf-8"))["hooks"]["PreToolUse"]
        self.assertEqual(removed, [user_entry])

    def test_install_refuses_git_tracked_settings(self) -> None:
        # Write then FORCE-track the settings file (bypass any inherited gitignore) to simulate a
        # committed settings.local.json; the installer must REFUSE rather than write a tracked file.
        self.sup._handle_hooks("hooks/install", {"mode": "hooked-strict"})
        self._git("add", "-f", ".claude/settings.local.json")
        self._git("commit", "-q", "-m", "commit settings")
        refused = self.sup._handle_hooks("hooks/install", {"mode": "hooked-strict"})
        self.assertEqual(refused["status"], "DENIED")
        self.assertEqual(refused["code"], "DENIED_HOOKS_SETTINGS_TRACKED")
        # remove also refuses to edit a tracked file.
        rm_refused = self.sup._handle_hooks("hooks/remove", {})
        self.assertEqual(rm_refused["code"], "DENIED_HOOKS_SETTINGS_TRACKED")

    def test_decide_op_denies_git_push_via_policy(self) -> None:
        # The hooks/decide loopback op routes a PreToolUse payload through the loaded policy engine.
        self.sup.policy = engine()
        resp = self.sup._handle_hooks("hooks/decide", {
            "hook_event_name": "PreToolUse",
            "payload": pretool_payload("Bash", {"command": "git push origin main"}),
        })
        self.assertEqual(resp["result"], "deny")
        self.assertEqual(resp["invariant_id"], "INV_GIT_PUSH")

    def test_decide_op_no_policy_denies(self) -> None:
        self.sup.policy = None
        resp = self.sup._handle_hooks("hooks/decide", {
            "hook_event_name": "PreToolUse",
            "payload": pretool_payload("Write", {"file_path": "C:/w/x.txt"}),
        })
        self.assertEqual(resp["status"], "DENIED")
        self.assertEqual(resp["code"], "DENIED_POLICY_NOT_LOADED")

    def test_decide_userpromptsubmit_block(self) -> None:
        self.sup.policy = engine(protected=["C:/secret"])
        resp = self.sup._handle_hooks("hooks/decide", {
            "hook_event_name": "UserPromptSubmit",
            "payload": prompt_payload("read @C:/secret/x.txt"),
        })
        self.assertTrue(resp["block"])

class RegistryDisjointnessTestPart1:

    def test_new_live_kinds_registered(self) -> None:
        from kaizen_components.schemas.registry import AGENT_EVENT_KIND_MARKERS, KAIZEN_ENUMS

        for kind in ("hook_event", "permission_mode_changed", "compaction"):
            self.assertIn(kind, KAIZEN_ENUMS["agent_event_kind"])
            self.assertEqual(AGENT_EVENT_KIND_MARKERS[kind], ["point"])

    def test_new_live_kinds_disjoint_from_coord_markers(self) -> None:
        from kaizen_components.schemas.registry import AGENT_EVENT_KIND_MARKERS, COORD_EVENT_KIND_MARKERS

        new_live = {"hook_event", "permission_mode_changed", "compaction"}
        self.assertEqual(new_live & set(COORD_EVENT_KIND_MARKERS), set())
        # And the WHOLE agent-event kind space stays disjoint from the coord kind space (no name fights
        # between the T6 agent-run ledger and the M9 fleet coord ledger).
        self.assertEqual(set(AGENT_EVENT_KIND_MARKERS) & set(COORD_EVENT_KIND_MARKERS), set())

    def test_reserved_still_disjoint_from_coord(self) -> None:
        from kaizen_components.schemas.registry import COORD_EVENT_KIND_MARKERS, RESERVED_CLAUDE_EVENT_KINDS

        # The fleet_core:379 invariant restated here so this suite guards it independently.
        self.assertEqual(set(RESERVED_CLAUDE_EVENT_KINDS) & set(COORD_EVENT_KIND_MARKERS), set())

    def test_subagent_names_left_reserved(self) -> None:
        # The declaration's cleaner option: map onto the EXISTING 'subagent' kind, register nothing new.
        from kaizen_components.schemas.registry import KAIZEN_ENUMS, RESERVED_CLAUDE_EVENT_KINDS

        self.assertIn("subagent_start", RESERVED_CLAUDE_EVENT_KINDS)
        self.assertIn("subagent_stop", RESERVED_CLAUDE_EVENT_KINDS)
        self.assertNotIn("subagent_start", KAIZEN_ENUMS["agent_event_kind"])
        self.assertIn("subagent", KAIZEN_ENUMS["agent_event_kind"])  # the existing span they ride

class HookDecisionRecordingTestPart1:

    def setUp(self) -> None:
        self.root = Path(tempfile.mkdtemp(prefix="kaizen-hookrec-"))
        self.addCleanup(_rmtree, self.root)
        from tests._harness import kaizen as _kaizen

        rc, payload = _kaizen(self.root, "K1")
        self.assertEqual(rc, 0, payload)

    def test_decide_lands_one_hook_point_on_unclassified_claude_hook_run(self) -> None:
        body = (
            "sup.policy = make_engine()\n"
            "resp = sup._hooks_decide({'hook_event_name': 'PreToolUse', 'payload': "
            "{'hook_event_name': 'PreToolUse', 'tool_name': 'Bash', "
            "'tool_input': {'command': 'git push origin main'}, 'session_id': 'sess-A'}})\n"
            "out['resp'] = resp\n"
        )
        res = _run_recorder(self.root, body)
        self.assertEqual(res["resp"]["result"], "deny")  # decision itself unaffected by recording
        self.assertEqual(len(res["runs"]), 1)  # exactly one synthetic run opened
        self.assertEqual(res["runs"][0]["agent_type"], "claude")
        self.assertEqual(res["runs"][0]["surface"], "hook-observed")
        self.assertEqual(len(res["hook_points"]), 1)  # exactly one hook_event point
        self.assertEqual(res["hook_points"][0]["code"], "deny")
        self.assertEqual(res["hook_points"][0]["corr"], "sess-A")
        self.assertEqual(res["hook_points"][0]["run"], res["runs"][0]["id"])

    def test_duplicate_delivery_reuses_run_and_deduplicates_hook_point(self) -> None:
        # Same delivery twice => one observed T5 and one source-id-deduplicated hook point.
        body = (
            "sup.policy = make_engine()\n"
            "p = {'hook_event_name': 'PreToolUse', 'tool_name': 'Read', "
            "'tool_input': {'file_path': 'C:/w/a.txt'}, 'session_id': 'sess-B'}\n"
            "sup._hooks_decide({'hook_event_name': 'PreToolUse', 'payload': dict(p)})\n"
            "sup._hooks_decide({'hook_event_name': 'PreToolUse', 'payload': dict(p)})\n"
        )
        res = _run_recorder(self.root, body)
        self.assertEqual(len(res["runs"]), 1)  # reused, not a second run
        self.assertEqual(len(res["hook_points"]), 1)
        self.assertEqual({pt["run"] for pt in res["hook_points"]}, {res["runs"][0]["id"]})

    def test_userpromptsubmit_block_records_point(self) -> None:
        body = (
            "sup.policy = make_engine(protected=['C:/secret'])\n"
            "resp = sup._hooks_decide({'hook_event_name': 'UserPromptSubmit', 'payload': "
            "{'hook_event_name': 'UserPromptSubmit', 'prompt': 'read @C:/secret/x.txt', "
            "'session_id': 'sess-C'}})\n"
            "out['resp'] = resp\n"
        )
        res = _run_recorder(self.root, body)
        self.assertTrue(res["resp"]["block"])
        self.assertEqual(len(res["runs"]), 1)
        self.assertEqual(len(res["hook_points"]), 1)
        self.assertEqual(res["hook_points"][0]["code"], "block")

    def test_ledger_failure_leaves_decision_unchanged(self) -> None:
        # Monkeypatch funnel_event to RAISE: the recording block must swallow it and return the SAME
        # decision (byte-identical), writing zero hook points.
        body = (
            "sup.policy = make_engine()\n"
            "def boom(*a, **k):\n"
            "    raise RuntimeError('ledger down')\n"
            "sup.funnel_event = boom\n"
            "resp = sup._hooks_decide({'hook_event_name': 'PreToolUse', 'payload': "
            "{'hook_event_name': 'PreToolUse', 'tool_name': 'Bash', "
            "'tool_input': {'command': 'git push origin main'}, 'session_id': 'sess-D'}})\n"
            "out['resp'] = resp\n"
        )
        res = _run_recorder(self.root, body)
        # Decision fully intact despite the ledger raise.
        self.assertEqual(res["resp"]["status"], "OK")
        self.assertEqual(res["resp"]["result"], "deny")
        self.assertEqual(res["resp"]["invariant_id"], "INV_GIT_PUSH")
        self.assertEqual(len(res["hook_points"]), 0)  # funnel raised => no point landed

    def test_no_session_id_records_nothing(self) -> None:
        body = (
            "sup.policy = make_engine()\n"
            "resp = sup._hooks_decide({'hook_event_name': 'PreToolUse', 'payload': "
            "{'hook_event_name': 'PreToolUse', 'tool_name': 'Bash', "
            "'tool_input': {'command': 'git push origin main'}}})\n"  # no session_id
            "out['resp'] = resp\n"
        )
        res = _run_recorder(self.root, body)
        self.assertEqual(res["resp"]["result"], "deny")  # decision still returned
        self.assertEqual(len(res["runs"]), 0)  # nothing to attribute => no run
        self.assertEqual(len(res["hook_points"]), 0)
