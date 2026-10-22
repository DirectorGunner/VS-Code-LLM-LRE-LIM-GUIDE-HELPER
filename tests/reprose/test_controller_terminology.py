"""Controller vocabulary, controller records from event rows, and immutable launch-evidence decoding regressions."""

from __future__ import annotations

from contextlib import contextmanager
import importlib
import importlib.util
import io
import json
import os
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tests.reprose import campaign_fixture
from tests.reprose.test_monitor_settings import ENGINE
from kaizen_components.reprose_engine import settings
from kaizen_components.reprose_engine.analysis import controller_report
from kaizen_components.reprose_engine.controllers import harness_identity, launcher
from kaizen_components.reprose_engine.controllers import launcher_reconciliation as reconciliation
from kaizen_components.reprose_engine.controllers import launcher_recovery as recovery
from kaizen_components.reprose_engine.database import campaigns as campaign_rows, controllers, records
from kaizen_components.reprose_engine.monitor.progress_reader import ProgressReader


ENGINE_ROOT = ROOT / "kaizen_components" / "reprose_engine"
WORK_ROOT = Path(os.environ["KAIZEN_TEST_FIXTURE_ROOT"]) / "reprose_terminology_fixtures"
STAMP = "2020-01-01T00:00:00+00:00"
JOINED_AT = 1577836800.0


def identity(pid: int) -> dict:
    return {"state": "ok", "pid": pid, "creation_time_100ns": 100 + pid,
            "image_path": str(ROOT / "fixture-python.exe")}


class TerminologyTests(unittest.TestCase):
    def test_runtime_packages_and_report_have_only_controller_names(self) -> None:
        for name in (
            "cooperative_loop", "harness_identity", "launcher",
            "launcher_process", "launcher_reconciliation", "launcher_recovery", "stop_control", "stop_now",
            "stop_quiescence",
            "succession", "succession_command",
        ):
            module = importlib.import_module("kaizen_components.reprose_engine.controllers." + name)
            assert module.__file__ is not None
            self.assertEqual(Path(module.__file__).parent, ENGINE_ROOT / "controllers")
        self.assertFalse((ENGINE_ROOT / "session").exists())
        self.assertFalse((ENGINE_ROOT / "analysis" / "session_report.py").exists())
        self.assertIsNone(importlib.util.find_spec("kaizen_components.reprose_engine.session"))
        self.assertIsNone(importlib.util.find_spec("kaizen_components.reprose_engine.analysis.session_report"))
        self.assertFalse(hasattr(launcher, "session_command"))
        self.assertTrue(callable(launcher.controller_command))

    def test_operation_logs_have_no_reader_left(self) -> None:
        for name in ("operations_reader", "operation_record_window", "operations_fingerprint"):
            with self.subTest(module=name):
                self.assertIsNone(importlib.util.find_spec("kaizen_components.reprose_engine.monitor." + name))
        self.assertFalse(hasattr(controller_report, "read_ops"))
        self.assertTrue(callable(controller_report.read_rows))

    def test_launcher_parser_requires_the_controller_option_name(self) -> None:
        args = launcher._parser().parse_args(["--campaign", "fixture.json", "--controllers", "2"])
        self.assertEqual(args.controllers, 2)
        with patch.object(sys, "stderr", new_callable=io.StringIO), self.assertRaises(SystemExit) as raised:
            launcher._parser().parse_args(["--campaign", "fixture.json", "--sessions", "2"])
        self.assertEqual(raised.exception.code, 2)

    def test_provider_conversation_markers_and_process_keyword_are_preserved(self) -> None:
        self.assertIn("CLAUDE_CODE_SESSION_ID", harness_identity.HARNESS_MARKERS["claude"])
        self.assertIn("CODEX_SESSION_ID", harness_identity.HARNESS_MARKERS["codex"])
        source = (ENGINE_ROOT / "controllers" / "launcher.py").read_text(encoding="utf-8")
        self.assertIn('kwargs["start_new_session"] = True', source)
        self.assertNotIn("start_new_controller", source)


class EvidenceFixture(unittest.TestCase):
    def setUp(self) -> None:
        work_root = WORK_ROOT.resolve()
        work_root.relative_to((ROOT / "work").resolve())
        existed = work_root.exists()
        work_root.mkdir(parents=True, exist_ok=True)
        if not existed:
            self.addCleanup(work_root.rmdir)
        temporary = tempfile.TemporaryDirectory(prefix="controller-", dir=work_root)
        self.addCleanup(temporary.cleanup)
        self.pair = campaign_fixture.allocate(self, temporary.name)
        self.root = self.pair.work_folder
        self.campaign_file = self.pair.campaign_folder / "campaign.json"
        self.current = self.root / "process" / "controllers"
        self.historical = self.root / "process" / "sessions"

    def retained(self, *, status: str = "absence-proven") -> tuple[Path, dict]:
        self.historical.mkdir(parents=True, exist_ok=True)
        path = self.historical / "launcher-recovery-retained.json"
        payload = {
            "schema": "reprose-launcher-recovery/v3", "kind": recovery.RECOVERY_KIND,
            "launch_id": "retained", "platform": "windows", "creator": identity(101),
            "created_at": STAMP, "status": status, "sessions": [],
            "proof": {"kind": "rollback", "at": STAMP, "pids": [], "process_groups": []},
        }
        return path, payload

    def save(self, path: Path, payload: dict) -> bytes:
        raw = (json.dumps(payload, indent=2) + "\n").encode("utf-8")
        path.write_bytes(raw)
        return raw

    def reconcile(self, directory: Path) -> None:
        reconciliation.reconcile_admission(
            directory, windows=True,
            read_table=lambda: self.fail("retained evidence must not probe processes"),
            capture_identity=lambda pid: self.fail("retained evidence must not capture identities"),
        )

    def test_valid_terminal_v3_evidence_is_retained_byte_for_byte(self) -> None:
        path, payload = self.retained()
        raw = self.save(path, payload)
        for _ in range(2):
            self.reconcile(self.historical)
            self.assertEqual(path.read_bytes(), raw)
        self.assertEqual(payload["schema"], "reprose-launcher-recovery/v3")
        self.assertNotIn("controllers", payload)

    def test_unresolved_v3_evidence_refuses_without_recovery_mutation(self) -> None:
        path, payload = self.retained(status="unresolved")
        raw = self.save(path, payload)
        with self.assertRaisesRegex(recovery.RecoveryAdmissionError, "unresolved controller ownership"):
            self.reconcile(self.historical)
        self.assertEqual(path.read_bytes(), raw)

    def test_malformed_or_unknown_retained_schemas_refuse_without_mutation(self) -> None:
        for changes in (
            {"schema": "reprose-launcher-recovery/v2"},
            {"schema": "reprose-launcher-recovery/v5"},
            {"sessions": None}, {"controllers": []},
            {"sessions": [None]}, {"proof": {"kind": "rollback"}},
            {"status": "unrecognized"},
        ):
            with self.subTest(changes=changes):
                path, payload = self.retained()
                payload.update(changes)
                raw = self.save(path, payload)
                with self.assertRaises(recovery.RecoveryAdmissionError):
                    self.reconcile(self.historical)
                self.assertEqual(path.read_bytes(), raw)

    def test_retained_adoption_proof_names_controller_rows(self) -> None:
        path, payload = self.retained(status="adoption-proven")
        payload["launch_complete_at"] = STAMP
        payload["sessions"] = [{
            "index": 1, "pid": 202, "birth_identity": identity(202),
            "process_group": None, "activated": True, "log_path": str(self.historical / "console.log"),
        }]
        payload["proof"] = {
            "kind": "controller-adoption", "at": STAMP, "pids": [202], "process_groups": [],
            "controllers": [{
                "index": 1, "pid": 202, "controller_id": "codex-202", "started_at": JOINED_AT,
                "birth_identity": identity(202),
            }],
        }
        raw = self.save(path, payload)
        self.reconcile(self.historical)
        self.assertEqual(path.read_bytes(), raw)
        for changes in ({"birth_identity": identity(203)}, {"controller_id": "codex-203"}, {"started_at": None},
                        {"controller_id": None, "owner": "codex-202"}):
            with self.subTest(changes=changes):
                adopted = {**payload["proof"]["controllers"][0], **changes}
                tampered = {**payload, "proof": {**payload["proof"], "controllers": [adopted]}}
                raw = self.save(path, tampered)
                with self.assertRaisesRegex(recovery.RecoveryAdmissionError, "adoption proof is malformed"):
                    self.reconcile(self.historical)
                self.assertEqual(path.read_bytes(), raw)

    def test_new_journal_uses_v4_and_controller_rows(self) -> None:
        journal = recovery.LaunchJournal.create(
            self.current, "new", windows=True, creator_identity=identity(101),
        )
        journal.prepare_controller(1, self.current / "controller.log", activated=False)
        payload = json.loads(journal.path.read_text(encoding="utf-8"))
        self.assertEqual(payload["schema"], "reprose-launcher-recovery/v4")
        self.assertNotIn("sessions", payload)
        self.assertEqual(payload["controllers"][0]["index"], 1)
        self.assertFalse(hasattr(journal, "prepare_session"))

    def test_current_terminal_journal_still_cleans_up_with_valid_proof(self) -> None:
        journal = recovery.LaunchJournal.create(
            self.current, "current", windows=True, creator_identity=identity(101),
        )
        journal.payload.update(status="absence-proven", proof={
            "kind": "rollback", "at": STAMP, "pids": [], "process_groups": [],
        })
        self.save(journal.path, journal.payload)
        self.reconcile(self.current)
        self.assertFalse(journal.path.exists())

    def test_admission_locks_historical_then_current_and_releases_both(self) -> None:
        self.historical.mkdir(parents=True)
        calls = []

        @contextmanager
        def lock(directory):
            calls.append(("enter", directory))
            try:
                yield
            finally:
                calls.append(("exit", directory))

        with patch.object(recovery, "admission_lock", side_effect=lock):
            with recovery.admission_directories(self.current) as directories:
                self.assertEqual(directories, (self.historical, self.current))
        self.assertEqual(calls, [("enter", self.historical), ("enter", self.current),
                                 ("exit", self.current), ("exit", self.historical)])

    def test_admission_does_not_create_historical_storage(self) -> None:
        with recovery.admission_directories(self.current) as directories:
            self.assertEqual(directories, (self.current,))
        self.assertFalse(self.historical.exists())

    def test_invalid_historical_storage_refuses(self) -> None:
        self.historical.parent.mkdir(parents=True)
        self.historical.write_bytes(b"not a directory")
        with self.assertRaisesRegex(recovery.RecoveryAdmissionError, "regular directory"):
            with recovery.admission_directories(self.current):
                self.fail("invalid storage must not be admitted")

    def test_historical_unresolved_journal_blocks_launch_before_new_journal_or_child(self) -> None:
        campaign = self.campaign_file
        campaign.write_bytes(b"{}")
        path, payload = self.retained(status="unresolved")
        raw = self.save(path, payload)
        with patch.object(launcher.harness_identity, "detect", return_value=SimpleNamespace(harness="codex")):
            with patch.object(launcher, "resolve_workers", return_value=1):
                with patch.object(launcher, "_spawn") as spawn, \
                        patch.object(recovery.LaunchJournal, "create") as create:
                    with self.assertRaises(recovery.RecoveryAdmissionError):
                        launcher.launch(campaign, controllers=1)
                    spawn.assert_not_called()
                    create.assert_not_called()
        self.assertEqual(path.read_bytes(), raw)

    def test_controller_records_come_from_event_rows_read_by_monitor_and_report_without_writing(self) -> None:
        active = patch.object(settings, "load_settings", return_value=ENGINE)
        active.start()
        self.addCleanup(active.stop)
        campaign_id = self.pair.campaign_id
        campaign_rows.register(campaign_id, campaign_fixture.NAME, "fixture", None, [(0, "core/page.md", None)])
        controllers.join("fixture", campaign_id, harness="codex", pid=os.getpid(), workers=2)
        controllers.end("fixture", "complete")
        events = records.recent_events(campaign_id, limit=50)
        shown = ProgressReader(self.root, recent_limit=10).read()
        self.assertEqual([line["type"] for line in shown.recent_events],
                         ["campaign-registered", "controller-joined", "controller-ended"])
        self.assertEqual(shown.recent_events[-1]["message"], "fixture: stop_reason=complete")
        report = controller_report.report(self.root)
        self.assertEqual([(entry["controller_id"], entry["workers"], entry["stop_reason"])
                          for entry in report["controllers"]], [("fixture", 2, "complete")])
        self.assertEqual(report["ends"], {"count": 1, "by_stop_reason": {"complete": 1}})
        self.assertEqual(report["usage"]["calls"], 0)
        self.assertEqual(records.recent_events(campaign_id, limit=50), events)
        self.assertFalse((self.root / "process" / "ops").exists())


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "filesystem",
    "subjects": [
        "kaizen_components.reprose_engine.analysis.controller_report",
        "kaizen_components.reprose_engine.controllers.harness_identity",
        "kaizen_components.reprose_engine.controllers.launcher",
        "kaizen_components.reprose_engine.controllers.launcher_recovery",
        "kaizen_components.reprose_engine.controllers.launcher_reconciliation",
        "kaizen_components.reprose_engine.monitor.progress_reader",
        "kaizen_components.reprose_engine.monitor.progress_summaries",
    ],
}


if __name__ == "__main__":
    unittest.main()
