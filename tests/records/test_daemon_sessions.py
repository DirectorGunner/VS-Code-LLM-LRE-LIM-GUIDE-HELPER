"""Daemon lifecycle wording changes preserve admission, receipts and cleanup boundaries."""
from __future__ import annotations

from copy import deepcopy
from pathlib import Path
import sqlite3
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from kaizen_components.orchestration.supervision import (continuation_resume, fleet_control, session_commands,
                                                          session_preparation, session_start)
from kaizen_components.savmi import catalogue
from kaizen_components.language_pack_data import read_topic
ENGLISH = read_topic('kaizen_components.orchestration', 'english', 'english_supervision_help')
SPANISH = read_topic('kaizen_components.orchestration', 'spanish', 'spanish_supervision_help')


OPAQUE = "owner/provider --ayuda ñ"


class Harness(session_start.SupervisorSessionStartPart,
              session_preparation.SupervisorSessionPreparationPart,
              session_commands.SupervisorSessionCommandsPart,
              continuation_resume.SupervisorContinuationResumePart,
              fleet_control.SupervisorFleetControlPart):
    pass


class DaemonSessionMessagesTest(unittest.TestCase):
    def setUp(self):
        catalogue.forget()
        self.addCleanup(catalogue.forget)
        self.enterContext(patch.object(catalogue, "pack_name", return_value="english"))
        self.subject = Harness()
        for name in ("_validate_client_request_id", "_validate_session_workspace_root", "_gate_driven_engine",
                     "_validate_driven_args", "_validate_artifact_refs", "validate_turn_request", "validate_close_request"):
            setattr(self.subject, name, Mock(return_value=None))
        self.subject._resolve_provider_target = Mock(return_value=(None, None))
        self.subject._safe_session_title = Mock(return_value=(None, None))
        self.subject._engine_feature = Mock(return_value=False)
        self.subject._stage_start = Mock(return_value=0)
        self.subject._stage_finish = Mock()
        self.subject.log = Mock()
        self.subject._writer_lease = SimpleNamespace(recovery_required=False,
                                                     recovery_denial=Mock(return_value={"status": "DENIED", "code": "RECOVERY", "message": OPAQUE}))

    def check(self, call, key, code, **captures):
        key = key if key.startswith("daemon.") else "daemon.session_remedy." + key
        envelopes = []
        for language in ("english", "spanish", "english"):
            pack = ENGLISH if language == "english" else SPANISH
            values = dict(captures)
            if key.endswith(".close_busy"):
                values.update(interrupt="interrupt" if language == "english" else "interrumpir",
                              kill="kill" if language == "english" else "detener")
            expected = pack[key].format(**values) if values else pack[key]
            with self.subTest(key=key, language=language), catalogue.using_language(language):
                result = call()
                self.assertEqual(result["status"], "ERROR" if code.startswith("ERROR_") else "DENIED")
                self.assertEqual(result["code"], code)
                self.assertEqual(result["required_action"], expected)
                envelopes.append({field: value for field, value in result.items() if field not in {"message", "required_action"}})
        self.assertEqual(envelopes[0], envelopes[1])
        self.assertEqual(envelopes[0], envelopes[2])

    def test_start_guards_translate_before_any_record_or_adapter_effect(self):
        start = self.subject._handle_session_start_admitted
        with patch.object(session_start.session_receipts, "claim", side_effect=AssertionError("unexpected claim")) as claim:
            self.check(lambda: start({}, None), "engine_required", "DENIED_ENGINE_REQUIRED")
            self.check(lambda: start({"engine": "codex"}, None), "prompt_required", "DENIED_PROMPT_REQUIRED")
            self.check(lambda: start({"engine": "codex", "prompt": OPAQUE, "profile": {"platform": "ollama"}}, None),
                       "daemon.profile.platform_unsupported", "DENIED_PROFILE_UNSUPPORTED")
            self.check(lambda: start({"engine": "codex", "prompt": OPAQUE, "max_turns": 1}, None),
                       "codex_turn_limit", "DENIED_PROFILE_UNSUPPORTED")
            limit = session_start._CLAUDE_MAX_TURNS_CEILING
            self.check(lambda: start({"engine": "claude", "prompt": OPAQUE, "max_turns": limit + 1}, None),
                       "claude_turn_limit", "MODEL_CALL_BUDGET_EXHAUSTED", limit=limit)
            upstream = {"status": "DENIED", "code": "UPSTREAM", "required_action": OPAQUE}
            self.subject._gate_driven_engine.return_value = upstream
            with catalogue.using_language("spanish"):
                self.assertIs(start({"engine": "codex", "prompt": OPAQUE}, None), upstream)
            claim.assert_not_called()

    def test_start_record_failure_preserves_canonical_claim_arguments(self):
        self.subject._prepare_session_start_profile = Mock(return_value=({
            "profile": {}, "effective_model": OPAQUE, "reasoning_effort": None, "permission_mode": "plan",
            "auth_mode": "none", "local_backend_flags": {}, "local_provider": None, "image_attachments_enabled": False,
        }, None))
        self.subject._prepare_session_start_workspace = Mock(return_value=({
            "snapshot": object(), "profile_hash": "HASH", "writer_claim": None, "deferred_lineage_claim": False,
            "writer_claim_binding": object(), "materialized": object(),
        }, None))
        self.subject._session_start_profile_views = Mock(return_value=(OPAQUE, None, {}, {}))
        self.subject._prepare_session_start_continuation = Mock(return_value=({"adapter_prompt": None, "resume_metadata": None}, None))
        args = {"engine": "local_llm", "prompt": OPAQUE}
        before = deepcopy(args)
        with patch.object(session_start.session_receipts, "canonical_request_sha256", return_value="DIGEST") as digest, \
                patch.object(session_start.session_receipts, "claim", side_effect=RuntimeError(OPAQUE)) as claim:
            self.check(lambda: self.subject._handle_session_start_admitted(args, None), "record_repair", "ERROR_SESSION_RECORD")
        self.assertEqual(args, before)
        self.assertEqual(claim.call_args.kwargs["operation"], "session/start")
        self.assertEqual(claim.call_args.kwargs["request_sha256"], "DIGEST")
        self.assertEqual(digest.call_args.args[1]["prompt"], OPAQUE)
        self.assertEqual(digest.call_args.args[1]["permission_mode"], "plan")

    def test_preparation_target_and_resume_profile_remedies_preserve_identity(self):
        target = {"id": "ollama", "transport_id": "ollama-native"}
        normalize = self.subject._normalize_session_start_target_args
        self.check(lambda: normalize({"profile": []}, "local_llm", target)[1], "profile_object", "DENIED_PROFILE_INVALID")
        self.check(lambda: normalize({"profile": {"platform": "wrong"}}, "local_llm", target)[1],
                   "target_platform", "DENIED_PROVIDER_TARGET_MISMATCH")
        args = {"profile": {"model": OPAQUE}, "prompt": OPAQUE}
        before = deepcopy(args)
        normalized, denial = normalize(args, "local_llm", target)
        self.assertIsNone(denial)
        self.assertEqual(normalized["profile"], {"model": OPAQUE, "platform": "ollama"})
        self.assertEqual(args, before)
        durable = {"provider_target_id": "TARGET", "transport_id": "TRANSPORT"}
        resolve = lambda: self.subject._resolve_resume_provider_target(
            durable_profile=durable, engine="codex", run_model=OPAQUE, auth_mode="subscription", permission_mode="plan")[1]
        self.subject._resolve_provider_target.return_value = ({"id": "TARGET", "transport_id": "OTHER"}, None)
        self.check(resolve, "transport_changed", "DENIED_PROVIDER_TARGET_MISMATCH")
        self.subject._resolve_provider_target.return_value = ({"id": "TARGET", "transport_id": "TRANSPORT", "models": [{"id": "OTHER"}]}, None)
        self.check(resolve, "target_model", "DENIED_MODEL_UNAVAILABLE")
        self.subject._resolve_provider_target.return_value = ({"id": "TARGET", "transport_id": "TRANSPORT", "models": []}, None)
        self.check(resolve, "target_profile", "DENIED_PROFILE_UNSUPPORTED")
        prepare = lambda profile: self.subject._prepare_resume_local_profile(
            engine="local_llm", durable_profile=profile, run_model=OPAQUE, provider_target=None, image_attachments_enabled=False)[1]
        self.check(lambda: prepare(None), "daemon.profile.local_model_restart", "DENIED_MODEL_UNAVAILABLE")
        self.check(lambda: prepare({"model": OPAQUE, "backend_flags": {}}), "model_capabilities", "DENIED_MODEL_CAPABILITY_UNAVAILABLE")

    def test_preparation_context_remedies_keep_recovery_priority(self):
        self.subject._build_session_snapshot = Mock(return_value=SimpleNamespace(profile_hash="HASH"))
        self.subject._materialize_request_artifacts = Mock(side_effect=ValueError(OPAQUE))
        arguments = dict(engine="local_llm", permission_mode="plan", continuation_session_id=None,
                         continuation_run_id=None, args={"prompt": OPAQUE}, image_attachments_enabled=False,
                         governed_context_enabled=False)
        call = lambda: self.subject._prepare_session_start_workspace(**arguments)[1]
        self.check(call, "context_retry", "DENIED_CONTEXT_INVALID")
        self.subject._materialize_request_artifacts.side_effect = None
        self.subject._materialize_request_artifacts.return_value = (None, None)
        self.check(call, "context_retry", "DENIED_CONTEXT_INVALID")
        self.subject._driven_continuation_history = Mock(return_value=SimpleNamespace(messages=[], invalid_message_count=0))
        with patch.object(session_preparation, "build_continuation_prompt", side_effect=session_preparation.ContinuationTooLarge):
            self.check(lambda: self.subject._prepare_session_start_continuation(
                continuation_session_id="S", engine="codex", prompt=OPAQUE,
                materialized=SimpleNamespace(runtime_context=OPAQUE), writer_claim=None)[1],
                "context_reduce", "DENIED_CONTEXT_TOO_LARGE")
        self.subject._acquire_writer_claim = Mock(return_value=(SimpleNamespace(claim_id="CLAIM"), None))
        self.subject._release_claim = Mock(return_value=False)
        arguments["permission_mode"] = "agent"
        with catalogue.using_language("spanish"):
            self.assertEqual(call(), {"status": "DENIED", "code": "RECOVERY", "message": OPAQUE})
        self.subject._release_claim.assert_called_once_with("CLAIM")

    def test_turn_missing_session_and_frozen_snapshot_denials(self):
        args = {"agent_run_id": "RUN", "prompt": OPAQUE}
        self.subject._get_driven = Mock(return_value=None)
        self.subject._resume_lock_for_run = Mock(return_value=None)
        self.check(lambda: self.subject._handle_session_turn(args), "not_live", "DENIED_AGENT_RUN_NOT_DRIVEN")
        self.subject._get_driven.return_value = SimpleNamespace(policy_snapshot=None)
        self.check(lambda: self.subject._handle_session_turn({**args, "attachments": [OPAQUE]}),
                   "snapshot_required", "DENIED_CONTEXT_POLICY")

    def test_turn_launch_failure_keeps_receipt_and_finalization_canonical(self):
        session = SimpleNamespace(session_id="SESSION", policy_snapshot=object(), engine="codex", image_attachments=False,
                                  governed_context=False, adapter=object(), thread=None, mark_terminal=Mock())
        self.subject._get_driven = Mock(return_value=session)
        self.subject._reserve_driven_turn = Mock(return_value=(object(), None, None))
        self.subject._materialize_request_artifacts = Mock(return_value=(object(), None))
        self.subject._launch_driven_turn = Mock(side_effect=RuntimeError(OPAQUE))
        self.subject._clear_adapter_attachments = Mock()
        self.subject._kill_adapter_proven = Mock(return_value=True)
        self.subject._finalize_driven = Mock()
        with patch.object(session_commands.session_receipts, "settle") as settle:
            self.check(lambda: self.subject._handle_session_turn({"agent_run_id": "RUN", "prompt": OPAQUE}),
                       "turn_failed", "ERROR_SESSION_TURN")
        self.assertEqual(settle.call_args.kwargs, {"state": "terminal", "session_id": "SESSION", "response_code": "ERROR_SESSION_TURN"})
        self.subject._finalize_driven.assert_called_with(
            "RUN", "failed", {"status": "FAILED", "error_code": "ERROR_SESSION_TURN", "fatal": True}, termination_proven=True)
        self.assertEqual(self.subject._launch_driven_turn.call_args.args[1], OPAQUE)

    def test_close_busy_uses_active_verbs_and_failed_close_keeps_cleanup(self):
        session = SimpleNamespace(begin_close=Mock(return_value="DENIED_TURN_ACTIVE"), turn_state="running",
                                  adapter=SimpleNamespace(close=Mock(side_effect=ValueError(OPAQUE))), thread=None)
        self.subject._get_driven = Mock(return_value=session)
        self.subject._close_adapter_proven = Mock(return_value=True)
        self.subject._kill_adapter_proven = Mock()
        self.subject._finalize_driven = Mock()
        call = lambda: self.subject._handle_session_close({"agent_run_id": "RUN"})
        self.check(call, "close_busy", "DENIED_TURN_ACTIVE")
        session.adapter.close.assert_not_called()
        session.begin_close.return_value = None
        self.check(call, "close_failed", "ERROR_SESSION_CLOSE")
        self.subject._kill_adapter_proven.assert_not_called()
        self.subject._finalize_driven.assert_called_with(
            "RUN", "failed", {"status": "FAILED", "error_code": "ERROR_SESSION_CLOSE", "fatal": True}, termination_proven=True)

    def test_resume_workspace_and_snapshot_denials_precede_provider_work(self):
        self.subject._driven_lock = threading.RLock()
        self.subject._driven = {}
        self.subject.workspace_root = "WORKSPACE"
        self.subject.repo_root = "REPOSITORY"
        row = ("kaizen_controlled", "ended", None, None, "none", "plan", "HASH", OPAQUE, None, "codex")
        self.subject._build_driven_adapter = Mock(side_effect=AssertionError("unexpected provider"))
        with patch("kaizen_components.db.fetch_one", return_value=row) as fetch, \
                patch.object(continuation_resume, "shown_path", return_value="$WORKSPACE"), \
                patch.object(continuation_resume, "validate_policy_snapshot", side_effect=ValueError(OPAQUE)):
            call = lambda: self.subject._resume_driven_conversation("SESSION", OPAQUE)
            self.check(call, "workspace_unattested", "DENIED_WORKSPACE_ROOT_UNATTESTED")
            fetch.return_value = row[:3] + ("invalid snapshot",) + row[4:]
            self.check(call, "snapshot_repair", "DENIED_POLICY_SNAPSHOT_INVALID")
        self.subject._build_driven_adapter.assert_not_called()

    def test_prune_removes_a_session_that_exists(self):
        self.subject._driven_lock = threading.RLock()
        self.subject._driven = {}
        conn = sqlite3.connect(":memory:")
        self.addCleanup(conn.close)
        conn.executescript(
            "CREATE TABLE kaizen_agent_sessions (id TEXT); CREATE TABLE user_instructions (session_id TEXT);"
            "CREATE TABLE approval_requests (session_id TEXT);"
            "CREATE TABLE operation_receipt (session_id TEXT, operation TEXT);"
            "INSERT INTO kaizen_agent_sessions VALUES ('SESSION'); INSERT INTO user_instructions VALUES ('SESSION');"
            "INSERT INTO operation_receipt VALUES ('SESSION', 'session/start');"
            "INSERT INTO operation_receipt VALUES ('SESSION', 'other');")
        with patch("kaizen_components.db.write_tx", side_effect=lambda mutate: mutate(conn, 0)), \
                patch("kaizen_components.session_attachment_operations.prune_session_attachments_conn",
                      return_value={"session_attachments": 0}) as attachments:
            result = self.subject._handle_session_prune_admitted("SESSION")
        self.assertEqual(result["status"], "OK")
        self.assertEqual(result["deleted"], {"session_attachments": 0, "user_instructions": 1, "approval_requests": 0,
                                             "operation_receipt": 1, "kaizen_agent_sessions": 1})
        attachments.assert_called_once_with(conn, "SESSION")
        self.assertEqual(conn.execute("SELECT operation FROM operation_receipt").fetchall(), [("other",)])

    def test_lease_handoff_writes_into_the_handoff_artifact_folder(self):
        self.subject.runtime_dir = Path("RUNTIME")
        self.subject.workspace_root = "WORKSPACE"
        self.subject._fleet = object()
        with patch("kaizen_components.fleet.coordination.HandoffEngine") as engine:
            engine.return_value.shadow_handoff.return_value = {"status": "OK"}
            result = self.subject._handle_fleet_lease({"action": "handoff", "scope_key": "SCOPE"})
        self.assertEqual(result, {"status": "OK"})
        self.assertEqual(engine.call_args.kwargs["artifact_dir"], str(Path("RUNTIME") / "handoff-artifacts"))
        engine.return_value.shadow_handoff.assert_called_once_with("SCOPE")

    def test_a_fleet_operation_without_its_text_field_names_the_field(self):
        self.subject._fleet = object()
        cases = [("fleet/lease", {"action": "request"}, "scope_key"),
                 ("fleet/lease", {"action": "grant", "scope_key": "SCOPE"}, "holder"),
                 ("fleet/dispatch", {"action": "accept"}, "dispatch_id"),
                 ("fleet/dispatch", {"action": "apply", "dispatch_id": "DISPATCH", "artifact_path": ""}, "artifact_path"),
                 ("fleet/hub", {"action": "push"}, "hub_url")]
        for op, args, field in cases:
            with self.subTest(op=op, field=field):
                result = self.subject._handle_fleet(op, args)
                self.assertEqual((result["code"], result["field"]), ("DENIED_FLEET_FIELD_REQUIRED", field))
                self.assertIn(field, result["required_action"])

    def test_a_continued_start_closes_only_its_own_live_run(self):
        start = SimpleNamespace(continuation_run_id="RUN", continuation_session_id="SESSION",
                                deferred_lineage_claim=False)
        self.subject._abandon_session_start = Mock(side_effect=lambda _start, denial: denial)
        self.subject._validate_continuation_predecessor = Mock(return_value=None)
        self.subject._handle_session_close = Mock(return_value={"status": "OK"})
        self.subject._get_driven = Mock(return_value=None)
        self.assertIsNone(self.subject._close_session_start_predecessor(start))
        self.subject._handle_session_close.assert_not_called()
        self.subject._get_driven.return_value = SimpleNamespace(session_id="SESSION")
        self.assertIsNone(self.subject._close_session_start_predecessor(start))
        self.subject._handle_session_close.assert_called_once_with({"agent_run_id": "RUN"})
        self.subject._get_driven.return_value = SimpleNamespace(session_id="OTHER")
        self.check(lambda: self.subject._close_session_start_predecessor(start),
                   "latest_run", "DENIED_SESSION_IDENTITY_MISMATCH")
        self.subject._handle_session_close.assert_called_once()


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "pure",
    "subjects": ["kaizen_components.orchestration.supervision.session_start",
                 "kaizen_components.orchestration.supervision.session_preparation",
                 "kaizen_components.orchestration.supervision.session_commands",
                 "kaizen_components.orchestration.supervision.continuation_resume",
                 "kaizen_components.orchestration.supervision.session_start_steps",
                 "kaizen_components.orchestration.supervision.fleet_control"],
}


if __name__ == "__main__":
    unittest.main()
