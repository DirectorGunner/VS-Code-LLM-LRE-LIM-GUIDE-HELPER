"""Exercise detached children through the same service boundary as foreground launches."""

from contextlib import redirect_stderr
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from kaizen_components.denials import KaizenDenied
from kaizen_components.reprose_engine.controllers import launcher, launcher_binding as binding, launcher_rollback
from kaizen_components.reprose_engine.controllers import launcher_process, launcher_reconciliation as reconciliation, launcher_recovery as recovery
from kaizen_components.reprose_engine.database import campaigns as campaign_rows, controllers as controller_rows
from kaizen_components.manage import engine_launch_service as service
from kaizen_components.savmi.contract import LEAVES
from tests.reprose import campaign_fixture
from tests.reprose.test_launcher_binding import identity, IDENTIFIER, TOKEN, ROOT


LEAF = LEAVES[("manage", "engines", "reprose")]


@unittest.skipUnless(os.name == "nt", "Windows native controller admission")
class ChildAdmissionTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        pair = campaign_fixture.allocate(self, temporary.name)
        self.root = pair.work_folder
        self.campaign = pair.campaign_folder / "campaign.json"
        self.campaign.write_text("{}", encoding="utf-8")
        self.directory = self.root / "process/controllers"
        self.journal = recovery.LaunchJournal.create(
            self.directory, IDENTIFIER, windows=True, creator_identity=identity(404))
        self.journal.prepare_controller(1, self.directory / "one.log", activated=True)
        self.journal.record_process(1, {"pid": 101, "birth_identity": identity(101), "launch_token": TOKEN})
        self.journal.prepare_controller(2, self.directory / "two.log", activated=False)
        self.journal.record_process(2, {"pid": 303, "birth_identity": identity(303), "launch_token": "c" * 32})
        self.patch(binding, "_CAPTURED", new=None)
        environment = patch.dict(os.environ)
        environment.start()
        self.addCleanup(environment.stop)
        os.environ[binding.ENVIRONMENT_KEY] = f"{IDENTIFIER}:1:{TOKEN}"
        self.patch(binding.os, "getpid", return_value=202)
        self.patch(binding.os, "getppid", return_value=101)
        self.patch(binding.process_identity, "capture_identity", return_value=identity(101))
        self.patch(launcher, "_capture_birth_identity", return_value=identity(202))
        self.patch(service, "_provider", return_value=("codex", {"provider_source": "explicit"}))
        self.preflight = self.patch(service, "_preflight")
        self.loop = self.patch(service.cooperative_loop, "join_campaign", return_value={
            "stop_reason": "complete", "controller_id": "codex-202", "files_claimed": 1, "files_completed": 1,
            "files_failed": 0, "campaign_completed": 1, "campaign_total": 1,
        })

    def patch(self, target, name, **kwargs):
        replacement = patch.object(target, name, **kwargs)
        self.addCleanup(replacement.stop)
        return replacement.start()

    def join(self, **options):
        return service.join(LEAF, {"--campaign": str(self.campaign), "--provider": "codex",
                                   "--workers": "1", "--output_json": True, **options})

    def test_valid_child_enters_cooperative_loop_before_parent_completes_sibling_activation(self):
        before = self.journal.path.read_bytes()
        with patch.object(launcher, "reconcile_launches", side_effect=AssertionError("child must not re-admit parent")):
            result = self.join()
        self.assertEqual(result["stop_reason"], "complete")
        self.assertEqual(result["message"], "controller codex-202 ended: complete after 1 claim(s), 1 completed; "
                                            "campaign at 1/1")
        self.loop.assert_called_once()
        self.assertNotIn(binding.ENVIRONMENT_KEY, os.environ)
        captured = binding.capture(self.root, identity(202))
        assert captured is not None
        self.assertEqual(captured["token"], TOKEN)
        self.assertEqual(self.journal.path.read_bytes(), before)

    def test_binding_is_captured_before_preflight(self):
        def preflight(*_):
            self.assertNotIn(binding.ENVIRONMENT_KEY, os.environ)
            captured = binding.capture(self.root, identity(202))
            assert captured is not None
            self.assertEqual(captured["root_identity"], identity(101))
        self.preflight.side_effect = preflight
        self.join()
        self.loop.assert_called_once()

    def test_missing_token_keeps_foreground_recovery_gate(self):
        os.environ.pop(binding.ENVIRONMENT_KEY)
        problem = recovery.RecoveryAdmissionError("foreign active journal")
        with patch.object(launcher, "reconcile_launches", side_effect=problem) as admission:
            with self.assertRaises(KaizenDenied) as denied:
                self.join()
        self.assertEqual(denied.exception.code, "DENIED_ENGINE_LAUNCH")
        admission.assert_called_once_with(self.campaign)
        self.loop.assert_not_called()

    def test_invalid_token_never_bypasses_admission_or_reaches_controller(self):
        os.environ[binding.ENVIRONMENT_KEY] = f"{IDENTIFIER}:1:" + "d" * 32
        with patch.object(launcher, "reconcile_launches") as admission:
            with self.assertRaises(KaizenDenied) as denied:
                self.join()
        self.assertEqual(denied.exception.code, "DENIED_ENGINE_LAUNCH")
        self.assertIn("token does not match", denied.exception.fields["message"])
        admission.assert_not_called()
        self.loop.assert_not_called()

    def test_refusal_before_controller_loop_has_bound_outcome_once(self):
        self.preflight.side_effect = service.configuration.PipelineError("fixture campaign refused")
        output = io.StringIO()
        with redirect_stderr(output), self.assertRaises(KaizenDenied):
            self.join()
        events = [json.loads(line) for line in output.getvalue().splitlines()]
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["event"], "controller-startup-refused")
        self.assertTrue(events[0]["before_cooperative_join"])
        self.assertEqual(events[0]["launcher_binding"]["token"], TOKEN)
        self.assertEqual(events[0]["error_type"], "KaizenDenied")
        self.loop.assert_not_called()

    def test_settings_refusal_is_also_after_binding_and_before_loop(self):
        self.patch(service.settings, "load_settings", side_effect=ValueError("fixture settings refused"))
        output = io.StringIO()
        with redirect_stderr(output), self.assertRaises(KaizenDenied):
            self.join()
        event = json.loads(output.getvalue())
        self.assertEqual(event["launcher_binding"]["controller_identity"], identity(202))
        self.assertTrue(event["before_cooperative_join"])
        self.preflight.assert_not_called()
        self.loop.assert_not_called()

    def test_failure_after_loop_entry_never_claims_startup_refusal(self):
        self.loop.side_effect = ValueError("fixture loop failed")
        output = io.StringIO()
        with redirect_stderr(output), self.assertRaises(KaizenDenied):
            self.join()
        self.assertEqual(output.getvalue(), "")

    def test_dry_run_does_not_use_child_binding_to_bypass_recovery(self):
        problem = recovery.RecoveryAdmissionError("active parent launch")
        with patch.object(reconciliation, "check_admission", side_effect=problem), self.assertRaises(KaizenDenied):
            self.join(**{"--dry_run": True})
        self.assertIn(binding.ENVIRONMENT_KEY, os.environ)
        self.loop.assert_not_called()


class PosixChildBindingTests(unittest.TestCase):
    def test_unsuspended_child_waits_for_exact_pid_publication(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        directory = root / "process/controllers"
        directory.mkdir(parents=True)
        current = {"state": "ok", "pid": 202, "boot_id": "fixture-boot", "start_time_ticks": 100,
                   "process_group": 202}
        journal = recovery.LaunchJournal.create(directory, IDENTIFIER, windows=False, creator_identity=current)
        journal.prepare_controller(1, directory / "console.log", activated=True)
        environment = {}
        binding.prepare(environment, journal, 1)
        published = []

        def publish(_):
            published.append(True)
            journal.record_process(1, {"pid": 202, "birth_identity": current, "process_group": 202})

        with patch.dict(os.environ, environment), patch.object(binding, "_CAPTURED", None):
            with patch.object(binding.os, "getpid", return_value=202), patch.object(binding.time, "sleep", side_effect=publish):
                evidence = binding.capture(root, current, windows=False)
                self.assertEqual(binding.capture(root, current, windows=False), evidence)
        self.assertEqual(published, [True])
        assert evidence is not None
        self.assertEqual(evidence["relationship"], "self")
        self.assertEqual(evidence["root_identity"], current)


@unittest.skipUnless(os.name == "nt", "Windows native child service integration")
class NativeChildAdmissionTests(unittest.TestCase):
    def test_two_background_children_reach_actual_service_before_any_provider_work(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        pair = campaign_fixture.allocate(self, temporary.name)
        campaign_rows.register(pair.campaign_id, campaign_fixture.NAME, "fixture", None, [(0, "guide.md", None)])
        root = pair.work_folder
        campaign = pair.campaign_folder / "campaign.json"
        campaign.write_text("{}", encoding="utf-8")
        script = root / "child_service.py"
        # The stand-in for the join loop does what the loop does with a launch binding: it joins the campaign
        # database as a controller row carrying the binding, ends the row, and returns its end record.
        script.write_text(
            "import json, os, sys\n"
            "from pathlib import Path\n"
            "from unittest.mock import patch\n"
            f"sys.path.insert(0, {str(ROOT)!r})\n"
            + campaign_fixture.child_anchors(temporary.name) +
            "from kaizen_components import process_identity\n"
            "from kaizen_components.reprose_engine import campaign_layout\n"
            "from kaizen_components.reprose_engine.controllers import launcher_binding as binding\n"
            "from kaizen_components.reprose_engine.database import controllers\n"
            "from kaizen_components.manage import engine_launch_service as service\n"
            "from kaizen_components.savmi.contract import LEAVES\n"
            "root = Path(sys.argv[1])\n"
            "def entered(*args, **kwargs):\n"
            "    current = process_identity.capture_identity(os.getpid())\n"
            "    bound = binding.capture(root, current)\n"
            "    assert bound is not None\n"
            "    controller_id = 'codex-' + str(os.getpid())\n"
            "    controllers.join(controller_id, campaign_layout.campaign_id(root), harness='codex', pid=os.getpid(),\n"
            "                     workers=1, process_identity=current, launcher_binding=bound,\n"
            "                     max_total_workers=8, stale_seconds=60.0)\n"
            "    controllers.end(controller_id, 'complete')\n"
            "    return {'stop_reason': 'complete', 'controller_id': controller_id, 'files_claimed': 0,\n"
            "            'files_completed': 0, 'files_failed': 0, 'campaign_completed': 0, 'campaign_total': 1}\n"
            "with patch.object(service, '_provider', return_value=('codex', {})), patch.object(service, '_preflight'):\n"
            "    with patch.object(service.cooperative_loop, 'join_campaign', side_effect=entered):\n"
            "        result = service.join(LEAVES[('manage', 'engines', 'reprose')],\n"
            "                              {'--campaign': str(root), '--workers': '1', '--output_json': True})\n"
            "print(json.dumps(result), flush=True)\n",
            encoding="utf-8",
        )
        started = []
        spawn = launcher._spawn

        def remember(*args):
            controller = spawn(*args)
            started.append(controller)
            return controller

        with patch.object(launcher, "controller_command", return_value=[sys.executable, "-B", str(script), str(root)]):
            with patch.object(launcher, "_spawn", side_effect=remember):
                rows = launcher.launch(campaign, controllers=2, workers=1, provider="codex", stagger=0)
        try:
            for controller, row in zip(started, rows):
                self.assertEqual(controller.process.wait(timeout=30), 0, Path(row["log"]).read_text(encoding="utf-8"))
                result = json.loads(Path(row["log"]).read_text(encoding="utf-8"))
                self.assertEqual(result["stop_reason"], "complete")
            directory = root / "process/controllers"
            paths = list(directory.glob("launcher-recovery-*.json"))
            self.assertEqual(len(paths), 1)
            payload = json.loads(paths[0].read_bytes())
            adopted = launcher_process._controller_adoptions(
                directory, payload["controllers"], windows=True, launch_id=payload["launch_id"])
            assert adopted is not None
            self.assertEqual(len(adopted), 2)
            rows = {row["controller_id"]: row for row in controller_rows.listing(pair.campaign_id)}
            for item in adopted:
                row = rows[item["controller_id"]]
                self.assertEqual((row["state"], row["stop_reason"]), ("ended", "complete"))
                self.assertEqual(item["launcher_binding"], row["launcher_binding"])
            launcher.reconcile_launches(campaign)
            self.assertFalse(paths[0].exists())
            self.assertEqual(len(list((directory / "launcher-receipts").glob("*.json"))), 1)
        finally:
            live = [controller for controller in started if controller.process.poll() is None]
            if live:
                launcher_rollback._rollback_started(live)


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "subprocess",
    "subjects": [
        "kaizen_components.manage.engine_launch_service",
        "kaizen_components.reprose_engine.controllers.launcher",
        "kaizen_components.reprose_engine.controllers.launcher_rollback",
        "kaizen_components.reprose_engine.controllers.launcher_binding",
        "kaizen_components.reprose_engine.controllers.launcher_process",
        "kaizen_components.reprose_engine.controllers.launcher_recovery",
        "kaizen_components.reprose_engine.controllers.launcher_reconciliation",
        "kaizen_components.savmi.contract",
    ],
}
