"""Static test mixins for hooked_governor."""

from __future__ import annotations

from tests._hooked_governor_support import (
    Path,
    REPO_ROOT,
    SHIM,
    _rmtree,
    claude_hook_shim,
    hashlib,
    io,
    json,
    mock,
    os,
    pretool_payload,
    prompt_payload,
    subprocess,
    sys,
    tempfile,
)
class ShimFailClosedTestPart1:

    def setUp(self) -> None:
        self.root = Path(tempfile.mkdtemp(prefix="kaizen-shim-"))
        self.addCleanup(_rmtree, self.root)
        self.env = dict(os.environ)
        self.env["KAIZEN_REPO_ROOT"] = str(self.root)

    def _run_shim(self, mode: str, event: str, payload: dict):
        proc = subprocess.run(
            [sys.executable, SHIM, "--mode", mode, "--event", event],
            input=json.dumps(payload), capture_output=True, text=True, env=self.env,
            cwd=str(REPO_ROOT), timeout=90,
        )
        return proc

    def test_strict_pretooluse_fails_closed(self) -> None:
        proc = self._run_shim("hooked-strict", "PreToolUse", pretool_payload("Write", {"file_path": "C:/w/x.txt"}))
        self.assertEqual(proc.returncode, 2, proc.stderr)
        body = json.loads(proc.stdout.strip())  # stdout carries ONLY the hook JSON line
        self.assertEqual(body["hookSpecificOutput"]["permissionDecision"], "deny")

    def test_strict_userpromptsubmit_fails_closed(self) -> None:
        proc = self._run_shim("hooked-strict", "UserPromptSubmit", prompt_payload("anything"))
        self.assertEqual(proc.returncode, 2, proc.stderr)
        body = json.loads(proc.stdout.strip())
        self.assertEqual(body["decision"], "block")

    def test_observe_blocks_when_exact_capture_is_unavailable(self) -> None:
        proc = self._run_shim("hooked-observe", "PreToolUse", pretool_payload("Write", {"file_path": "C:/w/x.txt"}))
        self.assertEqual(proc.returncode, 2, proc.stderr)
        body = json.loads(proc.stdout.strip())
        self.assertEqual(body["hookSpecificOutput"]["permissionDecision"], "deny")

    def test_stdout_is_pristine_json_only(self) -> None:
        # Diagnostics go to stderr; stdout must be exactly one JSON object (or empty), never log noise.
        proc = self._run_shim("hooked-strict", "PreToolUse", pretool_payload("Write", {"file_path": "C:/w/x.txt"}))
        json.loads(proc.stdout.strip())  # raises if stdout carries anything but the JSON line

    def test_record_only_lifecycle_hooks_reject_unrecorded_delivery_without_output(self) -> None:
        for event in ("SessionStart", "Stop", "StopFailure", "SessionEnd"):
            with self.subTest(event=event):
                proc = self._run_shim(
                    "hooked-strict", event,
                    {"hook_event_name": event, "session_id": "sess-lifecycle"},
                )
                self.assertEqual(proc.returncode, 2, proc.stderr)
                self.assertEqual(proc.stdout, "")

    def test_stdin_read_is_bounded_before_parse(self) -> None:
        stream = io.BytesIO(b"12345")
        stdin = mock.Mock(buffer=stream)
        with mock.patch.object(claude_hook_shim, "MAX_STDIN_BYTES", 4), \
                mock.patch.object(claude_hook_shim.sys, "stdin", stdin), \
                self.assertRaisesRegex(claude_hook_shim.HookInputOversize, "exceeds") as caught:
            claude_hook_shim._read_stdin_payload()
        self.assertEqual(caught.exception.prefix, b"1234")

    def test_oversize_prefix_is_committed_before_the_existing_fail_closed_result(self) -> None:
        output = io.StringIO()
        prefix = b"exact-prefix"
        with mock.patch.object(
            claude_hook_shim,
            "_read_stdin_bytes",
            side_effect=claude_hook_shim.HookInputOversize(prefix),
        ), mock.patch.object(
            claude_hook_shim,
            "_commit_oversize_capture",
            return_value={"type": "provider_hook_error_capture_attestation_v1"},
        ) as commit, mock.patch.object(claude_hook_shim.sys, "stdout", output):
            code = claude_hook_shim.run("hooked-observe", "PreToolUse", timeout=3.0)
        self.assertEqual(code, 2)
        commit.assert_called_once_with(prefix, timeout=3.0)
        self.assertEqual(
            json.loads(output.getvalue())["hookSpecificOutput"]["permissionDecision"],
            "deny",
        )

    def test_oversize_capture_keeps_equal_invocations_distinct_and_stores_prefix_once(self) -> None:
        prefix = b"same-prefix"
        calls: list[tuple[dict, bytes, dict, bytes, str]] = []

        def commit(
            occurrence: dict,
            exact: bytes,
            gap: dict,
            gap_exact: bytes,
            *,
            pair_id: str,
            timeout: float,
        ) -> dict:
            calls.append((occurrence, exact, gap, gap_exact, pair_id))
            ordinal = len(calls)
            return {
                "occurrence": {
                    "provider_io_id": f"pio-{ordinal}-occurrence",
                    "session_id": "session-1",
                    "agent_run_id": "run-1",
                },
                "gap": {
                    "provider_io_id": f"pio-{ordinal}-gap",
                    "session_id": "session-1",
                    "agent_run_id": "run-1",
                },
                "session_id": "session-1",
                "agent_run_id": "run-1",
            }

        with mock.patch.object(claude_hook_shim.uuid, "uuid4", side_effect=("first", "second")), \
                mock.patch.object(claude_hook_shim, "_commit_provider_pair", side_effect=commit):
            first = claude_hook_shim._commit_oversize_capture(prefix, timeout=1.0)
            second = claude_hook_shim._commit_oversize_capture(prefix, timeout=1.0)

        first_pair, second_pair = calls
        self.assertNotEqual(first["occurrence_ingress_event_id"], second["occurrence_ingress_event_id"])
        self.assertEqual(first_pair[0]["capture_kind"], "error")
        self.assertEqual(second_pair[0]["capture_kind"], "error")
        self.assertEqual(first_pair[1], prefix)
        self.assertEqual(second_pair[1], prefix)
        self.assertEqual(first_pair[4], "claude-hook-first")
        self.assertEqual(first_pair[2]["ingress_event_id"], "claude-hook-first:error:gap-after")
        self.assertNotIn(prefix, first_pair[3])
        gap_metadata = json.loads(first_pair[3])
        self.assertEqual(gap_metadata["retained_payload_sha256"], hashlib.sha256(prefix).hexdigest())
        self.assertEqual(gap_metadata["retained_payload_bytes"], len(prefix))
        self.assertTrue(gap_metadata["truncated"])
        self.assertEqual(second_pair[2]["ingress_event_id"], "claude-hook-second:error:gap-after")

    def test_false_success_capture_responses_are_rejected(self) -> None:
        capture = {
            "type": "provider_hook_capture_attestation_v1",
            "provider": "claude",
        }
        with mock.patch(
            "kaizen_components.orchestration.supervisor.send_control",
            return_value={"status": "OK", "recorded": False},
        ), self.assertRaises(claude_hook_shim.ProviderCaptureUnavailable):
            claude_hook_shim._daemon_record("Stop", {}, timeout=1.0, capture=capture)
        with mock.patch(
            "kaizen_components.orchestration.supervisor.send_control",
            return_value={"status": "OK"},
        ), self.assertRaises(claude_hook_shim.ProviderCaptureUnavailable):
            claude_hook_shim._daemon_decide("PreToolUse", {}, timeout=1.0, capture=capture)

    def test_invalid_mode_uses_two_argument_emergency_fail_closed(self) -> None:
        with mock.patch.object(
            claude_hook_shim, "_emergency_fail_closed", return_value=2,
        ) as emergency:
            self.assertEqual(claude_hook_shim.run("invalid", "PreToolUse"), 2)
        emergency.assert_called_once_with("PreToolUse", "invalid hook mode: 'invalid'")

    def test_observe_passes_after_capture_when_parse_or_policy_is_unavailable(self) -> None:
        capture = {
            "type": "provider_hook_capture_attestation_v1",
            "vendor_session_root_id": "session-safe",
        }
        for raw, decide in (
            (b"{", mock.Mock()),
            (
                json.dumps(pretool_payload("Read", {"file_path": "D:/work/a"})).encode("utf-8"),
                mock.Mock(side_effect=claude_hook_shim.DaemonUnreachable("offline")),
            ),
        ):
            with self.subTest(raw=raw):
                output = io.StringIO()
                with mock.patch.object(claude_hook_shim, "_read_stdin_bytes", return_value=raw), \
                        mock.patch.object(claude_hook_shim, "_commit_hook_capture", return_value=capture), \
                        mock.patch.object(claude_hook_shim, "_daemon_decide", decide), \
                        mock.patch.object(claude_hook_shim.sys, "stdout", output):
                    code = claude_hook_shim.run("hooked-observe", "PreToolUse")
                self.assertEqual(code, 0)
                self.assertEqual(output.getvalue(), "")

    def test_strict_blocks_after_capture_when_parse_or_policy_is_unavailable(self) -> None:
        capture = {
            "type": "provider_hook_capture_attestation_v1",
            "vendor_session_root_id": "session-safe",
        }
        raw = json.dumps(pretool_payload("Read", {"file_path": "D:/work/a"})).encode("utf-8")
        output = io.StringIO()
        with mock.patch.object(claude_hook_shim, "_read_stdin_bytes", return_value=raw), \
                mock.patch.object(claude_hook_shim, "_commit_hook_capture", return_value=capture), \
                mock.patch.object(
                    claude_hook_shim,
                    "_daemon_decide",
                    side_effect=claude_hook_shim.DaemonUnreachable("offline"),
                ), \
                mock.patch.object(claude_hook_shim.sys, "stdout", output):
            code = claude_hook_shim.run("hooked-strict", "PreToolUse")
        self.assertEqual(code, 2)
        self.assertEqual(
            json.loads(output.getvalue())["hookSpecificOutput"]["permissionDecision"],
            "deny",
        )

    def test_capture_metadata_is_sanitized_without_rejecting_exact_bytes(self) -> None:
        from kaizen_components.orchestration.provider_io_protocol import validate_provider_event

        raw = b'{"hook_event_name":"Notification","session_id":{"bad":true}}'
        capture = claude_hook_shim._capture_event(
            "Notification",
            {
                "hook_event_name": "Notification",
                "session_id": {"bad": True},
                "tool_use_id": "x" * 600,
                "message": "visible",
            },
            raw,
            "claude-hook-test",
        )
        normalized = validate_provider_event(capture)
        self.assertTrue(normalized["vendor_session_root_id"].startswith("claude-hook-session-sha256-"))
        self.assertTrue(normalized["vendor_turn_id"].startswith("claude-hook-turn-sha256-"))
        self.assertEqual(normalized["display_text"], "visible")

class HooksRelocationTestPart1:
    def setUp(self) -> None:
        self.root = Path(tempfile.mkdtemp(prefix="kaizen-hook-relocation-"))
        self.addCleanup(_rmtree, self.root)
        from kaizen_components.orchestration.supervisor import Supervisor

        self.sup = Supervisor(repo_root=self.root)
        self.sup._is_git_tracked = lambda _path: False

    def test_verify_rejects_legacy_shape_and_install_preserves_mode(self) -> None:
        path = self.root / ".claude" / "settings.local.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        user_hook = {"matcher": "*", "hooks": [{"type": "command", "command": "echo user"}]}
        hooks = {}
        for event, block in self.sup._desired_hooks_block("hooked-observe").items():
            stale = json.loads(json.dumps(block))
            stale[0]["_kaizen"] = "legacy-custom-field"
            stale[0]["hooks"][0].pop("timeout")
            hooks[event] = stale
        hooks["PostToolUse"].insert(0, user_hook)
        path.write_text(json.dumps({"opaque": {"preserve": True}, "hooks": hooks}), encoding="utf-8")

        before = self.sup._handle_hooks("hooks/verify", {})
        self.assertFalse(before["installed"])
        self.assertTrue(before["stale"])
        self.assertEqual(before["mode"], "hooked-observe")
        self.assertTrue(all(before["markers"].values()))
        self.assertFalse(any(before["events"].values()))

        replaced = self.sup._handle_hooks("hooks/install", {"mode": before["mode"]})
        self.assertEqual(replaced["status"], "OK")
        self.assertFalse(replaced["skipped"])
        after = self.sup._handle_hooks("hooks/verify", {})
        self.assertTrue(after["installed"])
        self.assertFalse(after["stale"])
        self.assertEqual(after["mode"], "hooked-observe")
        written = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(written["opaque"], {"preserve": True})
        self.assertIn(user_hook, written["hooks"]["PostToolUse"])
        self.assertNotIn("_kaizen", path.read_text(encoding="utf-8"))

    def test_atomic_install_failure_preserves_original_settings(self) -> None:
        path = self.root / ".claude" / "settings.local.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"opaque": "preserve"}), encoding="utf-8")
        original = path.read_bytes()

        with mock.patch(
            "kaizen_components.orchestration.supervisor.os.replace",
            side_effect=OSError("fixture replace failure"),
        ):
            result = self.sup._handle_hooks("hooks/install", {"mode": "hooked-strict"})

        self.assertEqual(result["status"], "ERROR")
        self.assertEqual(result["code"], "ERROR_HOOKS_OP")
        self.assertEqual(path.read_bytes(), original)
        self.assertEqual(list(path.parent.glob(f".{path.name}.*.tmp")), [])
