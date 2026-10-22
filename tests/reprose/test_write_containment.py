"""Every reprose writer refuses a location outside an allocated folder of its anchor before its first write."""

from __future__ import annotations

import io
import os
import tempfile
import unittest
from contextlib import redirect_stderr
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from tests.reprose import campaign_fixture
from kaizen_components import paths
from kaizen_components.denials import KaizenDenied
from kaizen_components.manage import engine_launch_service, engine_service, engine_templates, gui_service
from kaizen_components.reprose_engine import campaign_init, campaign_root
from kaizen_components.reprose_engine.controllers import launcher
from kaizen_components.reprose_engine.coordination import scheduler_commands
from kaizen_components.reprose_engine.monitor.campaign_controller import ReproseController
from kaizen_components.reprose_engine.monitor.controller_bounds import ControllerError
from kaizen_components.reprose_engine.runners import claude_runner, codex_runner

ALLOCATED = "202609280000_alpha_beta_gamma"
LEAF = SimpleNamespace(family="manage", area="engines", verb="reprose")
REFUSAL = "outside every allocated folder of"


class ContainmentFixture(unittest.TestCase):
    """A fake work root and campaigns anchor inside this test's temporary directory, the work root holding
    one allocated folder, and an unallocated directory beside them, so a refusal that failed would still
    write inside the run root."""

    def setUp(self) -> None:
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        base = Path(scratch.name).resolve()
        self.work = base / "work"
        self.allocated = self.work / ALLOCATED
        self.allocated.mkdir(parents=True)
        self.outside = base / "outside"
        self.outside.mkdir()
        patcher = patch.object(paths, "WORK_ROOT", self.work)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.campaigns, _ = campaign_fixture.anchor_campaigns(self, base)
        environment = patch.dict(os.environ)
        environment.start()
        self.addCleanup(environment.stop)
        os.environ.pop(campaign_root.ENVIRONMENT_KEY, None)
        self.addCleanup(campaign_root.unbind)

    def assertUnwritten(self, *kept: str) -> None:
        self.assertEqual(sorted(path.name for path in self.outside.iterdir()), sorted(kept))


class CampaignRootChecks(ContainmentFixture):
    def test_bind_refuses_a_relative_root(self) -> None:
        with self.assertRaises(campaign_root.CampaignRootError):
            campaign_root.bind(Path("work") / ALLOCATED)

    def test_bind_refuses_the_repository_root(self) -> None:
        with self.assertRaises(campaign_root.CampaignRootError):
            campaign_root.bind(paths.TOOL_ROOT)

    def test_bind_refuses_an_unallocated_root(self) -> None:
        with self.assertRaises(campaign_root.CampaignRootError):
            campaign_root.bind(self.outside)
        self.assertIsNone(campaign_root.declared_root())

    def test_bind_accepts_an_allocated_root(self) -> None:
        self.assertEqual(campaign_root.bind(self.allocated), self.allocated.resolve())

    def test_environment_root_outside_allocated_work_refuses(self) -> None:
        os.environ[campaign_root.ENVIRONMENT_KEY] = str(self.outside)
        with self.assertRaises(campaign_root.CampaignRootError):
            campaign_root.declared_root()


class ControllerChecks(ContainmentFixture):
    def test_controller_refuses_an_unallocated_root(self) -> None:
        os.environ.pop("REPROSE_RUNNER", None)
        with self.assertRaisesRegex(ControllerError, "campaign root refused"):
            ReproseController(self.outside)
        self.assertUnwritten()

    def test_scheduler_refuses_an_unallocated_root(self) -> None:
        stderr = io.StringIO()
        with redirect_stderr(stderr):
            status = scheduler_commands.main(["--campaign-root", str(self.outside), "--runner", __file__])
        self.assertEqual(status, 3)
        self.assertIn("campaign root refused", stderr.getvalue())
        self.assertUnwritten()


class EntryChecks(ContainmentFixture):
    """Each audited entry, handed a campaign outside allocated work, refuses and leaves it as it was."""

    def setUp(self) -> None:
        super().setUp()
        self.campaign = self.outside / "campaign.json"
        self.campaign.write_bytes(b"{}\n")

    def assertDenied(self, code: str, call, *args, **kwargs) -> None:
        with self.assertRaises(KaizenDenied) as caught:
            call(*args, **kwargs)
        self.assertEqual(caught.exception.code, code)
        self.assertIn(REFUSAL, caught.exception.fields["message"])
        self.assertUnwritten("campaign.json")

    def assertExit(self, status: int, main, argv: list[str]) -> None:
        stderr = io.StringIO()
        with redirect_stderr(stderr):
            self.assertEqual(main(argv), status)
        self.assertIn(REFUSAL, stderr.getvalue())
        self.assertUnwritten("campaign.json")

    def test_monitor_window_refuses_before_spawning(self) -> None:
        options = {"--reprose": True, "--campaign-root": str(self.outside)}
        with patch.object(gui_service, "_spawn", side_effect=AssertionError("window spawned")):
            self.assertDenied("DENIED_INTERFACE_LAUNCH", gui_service._gui, LEAF, "monitor", options)

    def test_join_refuses_before_admission(self) -> None:
        options = {"--campaign": str(self.campaign), "--provider": "codex"}
        with patch.object(launcher, "admit_controller", side_effect=AssertionError("controller admitted")):
            self.assertDenied("DENIED_ENGINE_CAMPAIGN", engine_launch_service.join, LEAF, options)

    def test_recover_launches_refuses_before_reconciling(self) -> None:
        options = {"--recover_launches": str(self.campaign)}
        self.assertDenied("DENIED_ENGINE_CAMPAIGN", engine_service._engine_recover_launches, LEAF, options)

    def test_stop_and_shutdown_refuse_before_writing(self) -> None:
        for flag, hard in (("--stop", True), ("--shutdown", False)):
            with self.subTest(flag=flag):
                options = {flag: str(self.campaign)}
                self.assertDenied("DENIED_ENGINE_CAMPAIGN", engine_service._engine_stop, LEAF, options, hard=hard)

    def test_initialize_refuses_before_writing(self) -> None:
        folder = self.campaigns / ALLOCATED
        folder.mkdir(parents=True)
        for campaign_folder, work_folder in ((self.outside / "campaign", self.allocated), (folder, self.outside / "work")):
            with self.subTest(campaign_folder=campaign_folder), self.assertRaisesRegex(campaign_init.InitError, REFUSAL):
                campaign_init.initialize(self.allocated, "skill", campaign_folder, work_folder)
        self.assertUnwritten("campaign.json")
        self.assertEqual(list(folder.iterdir()), [])

    def test_initialize_shards_refuses_before_writing(self) -> None:
        with self.assertRaisesRegex(campaign_init.InitError, REFUSAL):
            campaign_init.initialize_shards(self.allocated, "skill", self.outside / "fleet", self.allocated, 2)
        self.assertUnwritten("campaign.json")

    def test_repin_refuses_before_locking(self) -> None:
        with self.assertRaisesRegex(campaign_init.InitError, REFUSAL):
            campaign_init.repin(self.campaign)
        self.assertUnwritten("campaign.json")

    def test_launcher_refuses_before_admission(self) -> None:
        self.assertExit(3, launcher.main, ["--campaign", str(self.campaign), "--provider", "codex", "--dry-run"])

    def test_template_activation_refuses_before_locking(self) -> None:
        options = {"--activate_templates": str(self.campaign), "--preview_sha256": "0" * 64}
        self.assertDenied("DENIED_CONTENT_TEMPLATES", engine_templates.dispatch, "--activate_templates", options)

    def test_claude_runner_refuses_before_scratch(self) -> None:
        argv = ["--scratch", str(self.outside / "scratch"), "--campaign-root", str(self.outside)]
        with patch.object(claude_runner, "resolve_runner", side_effect=lambda provider, args: args), \
                patch.object(claude_runner, "resolve_claude", side_effect=AssertionError("provider resolved")):
            self.assertExit(2, claude_runner.main, argv)

    @unittest.skipUnless(os.name == "nt", "the Codex runner refuses every POSIX scratch before containment")
    def test_codex_runner_refuses_before_scratch(self) -> None:
        scratch = self.outside / "process" / "scratch" / "worker"
        argv = ["--scratch", str(scratch), "--campaign-root", str(self.outside)]
        with patch.object(codex_runner, "resolve_runner", side_effect=lambda provider, args: args):
            self.assertExit(2, codex_runner.main, argv)


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "filesystem",
    "subjects": [
        "kaizen_components.reprose_engine.campaign_root",
        "kaizen_components.reprose_engine.monitor.campaign_controller",
        "kaizen_components.reprose_engine.coordination.scheduler_commands",
        "kaizen_components.manage.gui_service",
        "kaizen_components.manage.engine_launch_service",
        "kaizen_components.manage.engine_service",
        "kaizen_components.manage.engine_templates",
        "kaizen_components.reprose_engine.campaign_init",
        "kaizen_components.reprose_engine.controllers.launcher",
        "kaizen_components.reprose_engine.classification.activation",
        "kaizen_components.reprose_engine.runners.claude_runner",
        "kaizen_components.reprose_engine.runners.codex_runner",
    ],
}


if __name__ == "__main__":
    unittest.main()
