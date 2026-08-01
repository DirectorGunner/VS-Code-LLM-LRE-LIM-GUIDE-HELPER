"""Static test mixins for codex_observed_hooks."""

from __future__ import annotations

from tests.codex_hooks.support import (
    CODEX_OBSERVE_HOOK_EVENTS,
    Path,
    REPO_ROOT,
    Supervisor,
    _run_capture,
    codex_hook_shim,
    json,
    kaizen,
    mock,
    shutil,
    tempfile,
    threading,
)
class CodexHookConfigTestPart1:
    def setUp(self) -> None:
        work = Path(REPO_ROOT) / "AI" / "work"
        work.mkdir(parents=True, exist_ok=True)
        self.root = Path(tempfile.mkdtemp(prefix="codex-hook-config-", dir=str(work))).resolve()
        self.addCleanup(self._cleanup)
        self.sup = Supervisor.__new__(Supervisor)
        self.sup.workspace_root = self.root
        self.sup.repo_root = Path(REPO_ROOT)
        self.sup.log = lambda _message: None
        self.sup._provider_target_capabilities = {}
        self.sup._provider_target_capabilities_lock = threading.RLock()

    def _cleanup(self) -> None:
        if self.root.is_dir() and self.root.parent == (Path(REPO_ROOT) / "AI" / "work").resolve():
            shutil.rmtree(self.root)

    def test_install_verify_remove_preserves_user_hooks_without_extension_keys(self) -> None:
        path = self.root / ".codex" / "hooks.json"
        path.parent.mkdir(parents=True)
        user_group = {
            "matcher": "Bash",
            "hooks": [{"type": "command", "command": "echo user"}],
        }
        path.write_text(json.dumps({
            "description": "keep",
            "hooks": {"PreToolUse": [user_group], "CustomFutureEvent": [user_group]},
        }), encoding="utf-8")

        installed = self.sup._handle_hooks("hooks/install", {"provider": "codex"})
        self.assertEqual(installed["status"], "OK")
        self.assertFalse(installed["skipped"])
        self.assertFalse(installed["trust_attested"])
        self.assertIn("/hooks", installed["required_user_action"])
        written = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(written["description"], "keep")
        self.assertIn(user_group, written["hooks"]["PreToolUse"])
        self.assertEqual(written["hooks"]["CustomFutureEvent"], [user_group])
        self.assertNotIn("_kaizen", path.read_text(encoding="utf-8"))
        for event in CODEX_OBSERVE_HOOK_EVENTS:
            owned = [
                entry for entry in written["hooks"][event]
                if self.sup._codex_owned_hook_group(entry)
            ]
            self.assertEqual(owned, [self.sup._codex_observe_hook_group()])
            self.assertEqual(owned[0]["hooks"][0]["timeout"], 300)

        verified = self.sup._handle_hooks("hooks/verify", {"provider": "codex"})
        self.assertTrue(verified["installed"])
        self.assertEqual(verified["trust_state"], "not_attested")
        self.assertEqual(verified["capture_scope"], "partial_lifecycle_only")
        self.assertEqual(set(verified["events"]), set(CODEX_OBSERVE_HOOK_EVENTS))
        warm = self.sup._handle_hooks("hooks/install", {"provider": "codex"})
        self.assertTrue(warm["skipped"])

        removed = self.sup._handle_hooks("hooks/remove", {"provider": "codex"})
        self.assertTrue(removed["removed"])
        after = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(after["hooks"]["PreToolUse"], [user_group])
        self.assertEqual(after["hooks"]["CustomFutureEvent"], [user_group])

    def test_install_replaces_legacy_owned_shape_without_duplicate_handlers(self) -> None:
        path = self.root / ".codex" / "hooks.json"
        path.parent.mkdir(parents=True)
        legacy = self.sup._codex_observe_hook_group()
        legacy["hooks"][0]["timeout"] = 10
        legacy["hooks"][0]["statusMessage"] = "legacy"
        user_group = {
            "matcher": "Bash",
            "hooks": [{"type": "command", "command": "echo user"}],
        }
        path.write_text(json.dumps({
            "hooks": {
                event: [user_group, legacy]
                for event in CODEX_OBSERVE_HOOK_EVENTS
            },
        }), encoding="utf-8")

        installed = self.sup._handle_hooks("hooks/install", {"provider": "codex"})
        self.assertEqual(installed["status"], "OK")
        self.assertFalse(installed["skipped"])
        written = json.loads(path.read_text(encoding="utf-8"))
        desired = self.sup._codex_observe_hook_group()
        for event in CODEX_OBSERVE_HOOK_EVENTS:
            self.assertEqual(written["hooks"][event], [user_group, desired])

    def test_malformed_file_is_refused_without_rewrite(self) -> None:
        path = self.root / ".codex" / "hooks.json"
        path.parent.mkdir(parents=True)
        original = b'{"hooks":'
        path.write_bytes(original)
        for op in ("hooks/install", "hooks/verify", "hooks/remove"):
            with self.subTest(op=op):
                result = self.sup._handle_hooks(op, {"provider": "codex"})
                self.assertEqual(result["status"], "DENIED")
                self.assertEqual(result["code"], "DENIED_CODEX_HOOKS_MALFORMED")
                self.assertEqual(path.read_bytes(), original)

    def test_tracked_file_install_and_remove_are_refused_without_rewrite(self) -> None:
        path = self.root / ".codex" / "hooks.json"
        path.parent.mkdir(parents=True)
        original = json.dumps({
            "hooks": {"PreToolUse": [{
                "matcher": "Bash",
                "hooks": [{"type": "command", "command": "echo user"}],
            }]},
        }).encode("utf-8")
        path.write_bytes(original)
        self.sup._is_git_tracked = lambda candidate: candidate == path
        for op in ("hooks/install", "hooks/remove"):
            with self.subTest(op=op):
                result = self.sup._handle_hooks(op, {"provider": "codex"})
                self.assertEqual(result["status"], "DENIED")
                self.assertEqual(result["code"], "DENIED_CODEX_HOOKS_TRACKED")
                self.assertEqual(path.read_bytes(), original)

    def test_resolved_hook_path_must_stay_inside_workspace(self) -> None:
        root = self.root.resolve()
        escaped = root.parent / "outside-hooks.json"
        with mock.patch.object(type(self.root), "resolve", side_effect=[root, escaped]):
            result = self.sup._handle_hooks("hooks/install", {"provider": "codex"})
        self.assertEqual(result["status"], "DENIED")
        self.assertEqual(result["code"], "DENIED_CODEX_HOOKS_PATH")
        self.assertFalse((self.root / ".codex" / "hooks.json").exists())

    def test_provider_targets_disclose_partial_unattributed_unattested_capture(self) -> None:
        self.assertEqual(
            self.sup._handle_hooks("hooks/install", {"provider": "codex"})["status"],
            "OK",
        )
        self.sup._claude_hook_capture_available = lambda: False
        self.sup._codex_target_command = lambda transport, *, revalidate_registration=True: ["codex"] if transport.startswith("codex-") else None
        self.sup._claude_target_command = lambda _transport, *, revalidate_registration=True: None
        self.sup._cached_provider_target_capability = lambda _transport, _command: None
        self.sup._local_platform_binding = lambda _platform, managed_only=False: None
        targets = self.sup._provider_targets([{
            "id": "codex",
            "availability": {"state": "unavailable", "code": "DENIED_ENGINE_DEGRADED"},
            "permission_modes": ["plan"],
        }])
        codex = [target for target in targets if target["provider_id"] == "codex"]
        self.assertEqual(len(codex), 2)
        for target in codex:
            self.assertEqual(target["observation"]["state"], "partial")
            self.assertIn("trust and execution are not attested", target["observation"]["message"])
            self.assertIn("cannot identify CLI versus IDE", target["observation"]["message"])

class CodexHookRecordTestPart1:
    def setUp(self) -> None:
        self.sup = Supervisor.__new__(Supervisor)
        self.sup._gate_domains = {"model_provider_writes": {"evaluated": True, "ready": True}}
        self.sup.log = lambda _message: None
        self.sup._settle_provider_capture = mock.Mock()

    def test_only_documented_events_accept_small_attestation_without_duplicate_write(self) -> None:
        self.assertEqual(
            set(codex_hook_shim.OBSERVE_CAPTURE_KINDS),
            set(CODEX_OBSERVE_HOOK_EVENTS),
        )
        ack = {
            "status": "OK",
            "type": "provider_io_ack",
            "provider_io_id": "pio-occurrence",
            "session_id": "session-1",
            "agent_run_id": "run-1",
            "payload_sha256": "a" * 64,
            "payload_bytes": 10,
        }
        for event_name, expected_kind in codex_hook_shim.OBSERVE_CAPTURE_KINDS.items():
            with self.subTest(event_name=event_name):
                capture = {
                    "vendor_session_root_id": "codex-session",
                    "gap_provider_io_id": "pio-gap",
                }
                self.sup._attest_precommitted_hook = mock.Mock(return_value=(capture, ack))
                result = self.sup._handle_hooks("hooks/record", {
                    "provider": "codex",
                    "hook_event_name": event_name,
                    "payload": {
                        "hook_event_name": event_name,
                        "session_id": "codex-session",
                    },
                    "capture_attestation": {"small": "identity-only"},
                })
                self.assertEqual(result["status"], "OK")
                self.assertTrue(result["recorded"])
                self.assertTrue(result["capture_recorded"])
                self.assertTrue(result["partial"])
                self.assertEqual(result["surface_attribution"], "unavailable")
                self.assertFalse(result["trust_attested"])
                self.assertEqual(result["gap_provider_io_id"], "pio-gap")
                settled_event = self.sup._settle_provider_capture.call_args.args[0]
                self.assertEqual(settled_event["capture_kind"], expected_kind)

    def test_unknown_legacy_inline_and_nonattested_deliveries_are_refused(self) -> None:
        self.sup._attest_precommitted_hook = mock.Mock(return_value=None)
        unknown = self.sup._handle_hooks("hooks/record", {
            "provider": "codex",
            "hook_event_name": "UndocumentedFutureEvent",
            "payload": {
                "hook_event_name": "UndocumentedFutureEvent",
                "session_id": "codex-session",
            },
            "capture_attestation": {"small": "identity-only"},
        })
        self.assertEqual(unknown["status"], "DENIED")
        self.assertEqual(unknown["code"], "DENIED_HOOK_EVENT_INVALID")
        missing = self.sup._handle_hooks("hooks/record", {
            "provider": "codex",
            "hook_event_name": "Stop",
            "payload": {"hook_event_name": "Stop", "session_id": "codex-session"},
        })
        self.assertEqual(missing["status"], "DENIED")
        self.assertEqual(missing["code"], "DENIED_PROVIDER_CAPTURE_ATTESTATION")
        legacy = self.sup._handle_hooks("hooks/record", {
            "provider": "codex",
            "hook_event_name": "Stop",
            "payload": {"hook_event_name": "Stop", "session_id": "codex-session"},
            "ingress_event_id": "legacy",
            "provider_payload": {},
        })
        self.assertEqual(legacy["status"], "DENIED")
        self.assertEqual(legacy["code"], "DENIED_PROVIDER_EVENT_INVALID")

class CodexHookChunkIntegrationTestPart1:
    def setUp(self) -> None:
        work = Path(REPO_ROOT) / "AI" / "work"
        work.mkdir(parents=True, exist_ok=True)
        self.root = Path(tempfile.mkdtemp(prefix="codex-hook-capture-", dir=str(work))).resolve()
        self.addCleanup(self._cleanup)
        rc, result = kaizen(self.root, "K1")
        self.assertEqual(rc, 0, result)

    def _cleanup(self) -> None:
        if self.root.is_dir() and self.root.parent == (Path(REPO_ROOT) / "AI" / "work").resolve():
            shutil.rmtree(self.root)

    def test_multichunk_capture_commits_exact_turso_rows_before_small_attestation(self) -> None:
        body = r'''
from kaizen_components.orchestration import codex_hook_shim
from kaizen_components.orchestration.provider_io_protocol import provider_capture_pair_frames

raw = json.dumps({
    "hook_event_name": "Stop",
    "session_id": "codex-session",
    "turn_id": "turn-1",
    "last_assistant_message": "x" * ((1 << 20) + 17),
    "transcript_path": "D:/must-not-be-read.jsonl",
}, separators=(",", ":")).encode("utf-8")
ingress = "codex-hook-multichunk:occurrence"
event = codex_hook_shim._capture_event("Stop", json.loads(raw), raw, ingress)
gap_event, gap_raw = codex_hook_shim._gap_event(event, ingress)

frames = provider_capture_pair_frames(
    event, raw, gap_event, gap_raw, "codex-hook-multichunk",
)
responses = [sup._handle_capture_record_pair(frame) for frame in frames]
pair_ack = responses[-1]
occurrence_ack = pair_ack["occurrence"]
gap_ack = pair_ack["gap"]
capture = {
    "type": "provider_hook_capture_attestation_v1",
    "provider": "codex",
    "transport_id": "codex-hook",
    "hook_event_name": "Stop",
    "vendor_session_root_id": event["vendor_session_root_id"],
    "occurrence_ingress_event_id": event["ingress_event_id"],
    "occurrence_provider_io_id": occurrence_ack["provider_io_id"],
    "gap_ingress_event_id": gap_event["ingress_event_id"],
    "gap_provider_io_id": gap_ack["provider_io_id"],
    "session_id": occurrence_ack["session_id"],
    "agent_run_id": occurrence_ack["agent_run_id"],
}
small = {
    "hook_event_name": "Stop",
    "session_id": event["vendor_session_root_id"],
}
events_before = db.fetch_one("SELECT COUNT(*) FROM agent_events")[0]
attested = sup._codex_hooks_record({
    "provider": "codex",
    "hook_event_name": "Stop",
    "payload": small,
    "capture_attestation": capture,
})
events_after_attestation = db.fetch_one("SELECT COUNT(*) FROM agent_events")[0]
replay = sup._handle_capture_record_pair(frames[0])
events_after_replay = db.fetch_one("SELECT COUNT(*) FROM agent_events")[0]
rows = db.fetch_all(
    "SELECT ingress_event_id,session_id,agent_run_id,capture_kind,visibility,payload,"
    "payload_sha256,payload_bytes FROM provider_io_entries"
)
by_ingress = {row[0]: row for row in rows}
occurrence = by_ingress[event["ingress_event_id"]]
gap = by_ingress[gap_event["ingress_event_id"]]
sessions = db.fetch_all(
    "SELECT id,vendor_session_root_id FROM agent_sessions WHERE controller = 'observed'"
)
out.update({
    "raw_bytes": len(raw),
    "raw_sha256": __import__("hashlib").sha256(raw).hexdigest(),
    "frame_count": len(frames),
    "max_frame_bytes": max(
        len(json.dumps({"op": "capture/record-pair", "args": frame}, separators=(",", ":")).encode("utf-8"))
        for frame in frames
    ),
    "statuses": [item["status"] for item in responses],
    "gap_provider_io_id": gap_ack["provider_io_id"],
    "attested": attested,
    "replay": replay,
    "row_count": len(rows),
    "occurrence_exact": occurrence[5] == raw,
    "occurrence_meta": list(occurrence[:5]),
    "occurrence_sha256": occurrence[6],
    "occurrence_bytes": occurrence[7],
    "gap_exact": gap[5] == gap_raw,
    "gap_meta": list(gap[:5]),
    "events_before": events_before,
    "events_after_attestation": events_after_attestation,
    "events_after_replay": events_after_replay,
    "sessions": sessions,
    "outbox_exists": (
        Path(ROOT) / "AI" / "work" / "orchestration" / "runtime" / "provider-capture-outbox"
    ).exists(),
})
'''
        result = _run_capture(self.root, body)
        self.assertGreater(result["raw_bytes"], 1 << 20)
        self.assertGreater(result["frame_count"], 1)
        self.assertLess(result["max_frame_bytes"], 1 << 20)
        self.assertEqual(result["statuses"][:-1], ["CONTINUE"] * (result["frame_count"] - 1))
        self.assertEqual(result["statuses"][-1], "OK")
        self.assertTrue(result["attested"]["recorded"])
        self.assertTrue(result["attested"]["capture_recorded"])
        self.assertFalse(result["attested"]["trust_attested"])
        self.assertEqual(result["attested"]["gap_provider_io_id"], result["gap_provider_io_id"])
        self.assertEqual(result["replay"]["status"], "OK")
        self.assertTrue(result["replay"]["deduplicated"])
        self.assertEqual(result["row_count"], 2)
        self.assertTrue(result["occurrence_exact"])
        self.assertEqual(result["occurrence_sha256"], result["raw_sha256"])
        self.assertEqual(result["occurrence_bytes"], result["raw_bytes"])
        self.assertEqual(result["occurrence_meta"][3:], ["assistant_final", "displayed_to_user"])
        self.assertTrue(result["gap_exact"])
        self.assertEqual(result["gap_meta"][3:], ["gap", "capture_gap"])
        self.assertEqual(result["occurrence_meta"][1:3], result["gap_meta"][1:3])
        self.assertEqual(result["events_before"], result["events_after_attestation"])
        self.assertEqual(result["events_before"], result["events_after_replay"])
        self.assertEqual(result["sessions"][0][1], "codex-hook:codex-session")
        self.assertFalse(result["outbox_exists"])
