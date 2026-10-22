"""The roots of a reprose campaign: the supervisor's campaigns root, the monitor window's campaign root, the source
root and a project's data root.

Every spelling of the campaigns folder names the supervisor's campaigns root, and any other root stops before
selection, from the function and from the succession command, naming the expected folder in its shown form. The
monitor window's --campaign-root, with the spawn patched, opens a campaign's work folder from any spelling of either
folder and refuses anything else in the shown form. A source in the selected project's code folder on another volume,
simulated by an os.path.relpath that raises, is stored as $SOURCE_ROOT/<path> and read back by the campaign loader,
discovery and the delete refusal; a source outside every declared root is refused before any folder exists, and a
stored $SOURCE_ROOT path that leads outside them does not load. Child processes start in a scratch project's code
folder, with KAIZEN naming a scratch tool root and DEVROOT a scratch folder holding the project and its Kaizen folder,
which manage projects initialize makes: one creates a campaign, which lands in the project's Kaizen folder, and
kaizen.py and the succession command create, load and supervise with --dry-run a campaign of the project, writing only
under its Kaizen folder.
"""

from __future__ import annotations

from contextlib import redirect_stdout
import io
import json
import os
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from tests.reprose.campaign_lifecycle_support import CHILD, GUI_LEAF, NAME, SUCCESSION, CampaignCommandFixture
from tests.reprose.campaign_lifecycle_support import entries, initialized_project, make_link, other_volume
from tests.reprose.campaign_lifecycle_support import project_environment, roots_elsewhere, unshown, write
from kaizen_components import paths
from kaizen_components.denials import KaizenDenied
from kaizen_components.manage import gui_service
from kaizen_components.reprose_engine import campaign_init, campaign_layout
from kaizen_components.reprose_engine.campaign import configuration
from kaizen_components.reprose_engine.controllers import succession, succession_command
from kaizen_components.reprose_engine.database import campaigns as campaign_rows
from kaizen_components.reprose_engine.monitor import campaign_discovery

KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "subprocess",
    "subjects": [
        "kaizen_components.manage.engine_service",
        "kaizen_components.manage.gui_service",
        "kaizen_components.reprose_engine.campaign_init",
        "kaizen_components.reprose_engine.campaign_layout",
        "kaizen_components.reprose_engine.campaign.campaign_commands",
        "kaizen_components.reprose_engine.campaign.configuration",
        "kaizen_components.reprose_engine.database.campaigns",
        "kaizen_components.reprose_engine.controllers.succession",
        "kaizen_components.reprose_engine.controllers.succession_command",
        "kaizen_components.reprose_engine.monitor.campaign_discovery",
    ],
}


class CampaignsRootChecks(CampaignCommandFixture):
    """The supervisor's campaigns root: every spelling of the campaigns folder names it, and any other root stops before
    selection naming the expected folder in its shown form, never an absolute path."""

    def setUp(self) -> None:
        super().setUp()
        self.first = campaign_layout.pair_for(self.create()["campaign_id"]).campaign_folder
        self.expected = paths.shown_path(self.campaigns)

    def test_every_spelling_of_the_campaigns_folder_names_it(self) -> None:
        folder = str(self.campaigns)
        spellings: dict[str, str | None] = {
            "absolute": folder, "relative": os.path.relpath(folder), "forward slashes": self.campaigns.as_posix(),
            "trailing separator": folder + os.sep, "dotted": str(self.campaigns / ".." / "campaigns")}
        if os.name == "nt":
            spellings.update({"other case": folder.swapcase(), "mixed separators": folder.replace("\\", "/", 2)})
        link = self.base / "campaigns-link"
        spellings["link"] = str(link) if make_link(self, link, self.campaigns) else None
        for label, spelling in spellings.items():
            with self.subTest(spelling=label):
                if spelling is None:
                    self.skipTest("this platform cannot create a directory link here")
                self.assertEqual(succession.require_campaigns_folder(spelling), self.campaigns)
                inspection, _selected = self.supervise(self.first, campaigns_root=spelling, dry_run=True)
                self.assertEqual(inspection["stop_reason"], "dry-run", inspection)
                result, selected = self.supervise(self.first, campaigns_root=spelling)
                self.assertEqual(result["stop_reason"], "complete", result)
                self.assertEqual([Path(event["campaign"]) for event in selected], [self.first])
        self.assertEqual([path.name for path in self.campaigns.iterdir()], [self.first.name])

    def test_any_other_root_stops_before_selection_naming_the_expected_folder(self) -> None:
        elsewhere = self.base / "elsewhere"
        elsewhere.mkdir()
        rows = self.rows()
        refused = {"a folder beside it": elsewhere, "its parent": self.campaigns.parent, "a campaign in it": self.first,
                   "the work anchor": self.work, "a folder that does not exist": self.base / "absent" / "campaigns",
                   "Kaizen's own campaigns folder": paths.DATA_ROOT / "generation" / "reprose" / "campaigns"}
        for label, root in refused.items():
            with self.subTest(root=label):
                with self.assertRaises(succession.SuccessionStop) as stopped:
                    succession.require_campaigns_folder(root)
                detail = stopped.exception.detail
                self.assertEqual((stopped.exception.reason, detail["campaigns_root"], detail["campaigns_folder"]),
                                 ("campaigns-root-mismatch", paths.shown_path(root), self.expected))
                self.assertIn(f"--campaigns-root {self.expected}", detail["required_action"])
                unshown(self, paths.TOOL_ROOT, json.dumps(detail))
                result, selected = self.supervise(self.first, campaigns_root=root)
                self.assertEqual((result["stop_reason"], selected), ("campaigns-root-mismatch", []))
        self.assertEqual([path.name for path in self.campaigns.iterdir()], [self.first.name])
        self.assertEqual(list(elsewhere.iterdir()), [])
        self.assertEqual(self.rows(), rows)

    def test_a_root_the_tool_root_cannot_reach_or_that_cannot_resolve_stops_without_raising(self) -> None:
        with patch.object(os.path, "relpath", side_effect=ValueError("path is on another mount than start")):
            for root in (self.base / "elsewhere", "bad\0root"):
                with self.subTest(root=repr(root)):
                    with self.assertRaises(succession.SuccessionStop) as stopped:
                        succession.require_campaigns_folder(root)
                    self.assertEqual((stopped.exception.reason, stopped.exception.detail["campaigns_folder"]),
                                     ("campaigns-root-mismatch", self.expected))
                    unshown(self, paths.TOOL_ROOT, json.dumps(stopped.exception.detail))

    def test_the_succession_command_documents_the_option_and_stops_before_checking_the_other_paths(self) -> None:
        options = {action.dest: action for action in succession_command._parser()._actions}
        self.assertEqual(options["campaigns_root"].help, succession_command.CAMPAIGNS_ROOT_HELP)
        elsewhere = self.base / "elsewhere"
        elsewhere.mkdir()
        for root in (elsewhere, self.base / "absent"):
            with self.subTest(root=root.name):
                output = io.StringIO()
                with redirect_stdout(output):
                    code = succession_command.main([
                        "--agent", "codex", "--staged-root", str(self.staged), "--campaigns-root", str(root),
                        "--first-campaign", str(self.first), "--supervisor-lock", str(self.campaigns / "succession.lock"),
                        "--dry-run",
                    ])
                record = json.loads(output.getvalue())
                self.assertEqual((code, record["stop_reason"], record["campaigns_root"], record["campaigns_folder"]),
                                 (2, "campaigns-root-mismatch", paths.shown_path(root), self.expected))
                unshown(self, paths.TOOL_ROOT, output.getvalue())


class MonitorCampaignRootChecks(CampaignCommandFixture):
    """manage gui monitor --reprose --campaign-root with the spawn patched, so no window opens: any spelling of either
    folder of a campaign opens its work folder, and a refusal shows the value and both anchors in their shown form."""

    def setUp(self) -> None:
        super().setUp()
        self.pair = campaign_layout.pair_for(self.create()["campaign_id"])

    def monitor(self, value: str) -> tuple[dict | KaizenDenied, list]:
        child = SimpleNamespace(pid=4242, poll=lambda: None)
        with patch.object(gui_service, "_spawn", return_value=child) as spawn, \
                patch.object(gui_service, "_STARTUP_GRACE_SECONDS", 0):
            try:
                result = gui_service._gui(GUI_LEAF, "monitor", {"--reprose": True, "--campaign-root": value})
            except KaizenDenied as denied:
                result = denied
        return result, spawn.call_args_list

    def test_any_spelling_of_either_folder_opens_the_campaign_work_folder(self) -> None:
        work = self.pair.work_folder
        spellings = {}
        for name, folder in (("campaign files", self.pair.campaign_folder), ("work", work)):
            spellings.update({f"{name} absolute": str(folder), f"{name} relative": os.path.relpath(folder),
                              f"{name} forward slashes": folder.as_posix(),
                              f"{name} trailing separator": str(folder) + os.sep})
            if os.name == "nt":
                spellings[f"{name} other case"] = str(folder).swapcase()
        link = self.base / "work-link"
        spellings["link"] = str(link) if make_link(self, link, work) else None
        for label, spelling in spellings.items():
            with self.subTest(spelling=label):
                if spelling is None:
                    self.skipTest("this platform cannot create a directory link here")
                result, calls = self.monitor(spelling)
                assert isinstance(result, dict), getattr(result, "fields", result)
                self.assertEqual(result["status"], "OK", getattr(result, "fields", result))
                self.assertEqual(calls[0].args[0][-2:], ["--campaign-root", str(work)])

    def test_a_folder_outside_both_anchors_is_refused_in_its_shown_form_before_any_spawn(self) -> None:
        elsewhere = self.base / "elsewhere"
        elsewhere.mkdir()
        required = (f"pass a --campaign-root at or beneath an allocated {paths.shown_path(self.campaigns)}/<campaign ID>/ "
                    f"or {paths.shown_path(self.work)}/<campaign ID>/ folder and resubmit")
        for value in (elsewhere, self.campaigns, self.work, self.base):
            with self.subTest(value=value.name):
                denied, calls = self.monitor(str(value))
                assert isinstance(denied, KaizenDenied)
                self.assertEqual((denied.code, calls), ("DENIED_INTERFACE_LAUNCH", []))
                self.assertEqual((denied.fields["campaign_root"], denied.fields["required_action"]),
                                 (paths.shown_path(value), required))
                self.assertIn("outside every allocated folder of", denied.fields["message"])
                unshown(self, paths.TOOL_ROOT, json.dumps(denied.fields))

    def test_a_campaign_root_outside_every_declared_root_is_refused_in_its_shown_form(self) -> None:
        shown = paths.shown_path(self.pair.work_folder)
        with roots_elsewhere(self.base):
            denied, calls = self.monitor(str(self.pair.work_folder))
        assert isinstance(denied, KaizenDenied)
        self.assertEqual((denied.code, calls, denied.fields["campaign_root"]), ("DENIED_INTERFACE_LAUNCH", [], shown))
        self.assertEqual(denied.fields["message"], f"campaign root lies outside every declared root: {shown}")
        cause = denied.__cause__
        assert isinstance(cause, KaizenDenied)
        self.assertEqual(cause.code, "DENIED_PATH_OUTSIDE_ROOTS")
        unshown(self, paths.TOOL_ROOT, json.dumps(denied.fields))

    def test_a_campaign_root_that_is_no_directory_is_refused_with_the_window_remedy(self) -> None:
        missing = self.pair.work_folder / "process" / "absent"
        denied, calls = self.monitor(str(missing))
        assert isinstance(denied, KaizenDenied)
        self.assertEqual((denied.code, calls, denied.fields["campaign_root"]),
                         ("DENIED_INTERFACE_LAUNCH", [], paths.shown_path(missing)))
        self.assertEqual(denied.fields["message"], f"campaign root is not a directory: {paths.shown_path(missing)}")
        self.assertEqual(denied.fields["required_action"],
                         gui_service._interface_remedy(gui_service._WINDOWS["monitor"]["--reprose"]))
        self.assertIn("--campaign-root", denied.fields["required_action"])


class SourceRootChecks(CampaignCommandFixture):
    """The campaign source as campaign.json stores it and its three readers: the campaign loader, discovery and the
    delete refusal. The selected project's code folder is a folder in the scratch folder."""

    def setUp(self) -> None:
        super().setUp()
        self.project = self.base / "project"
        self.inside = self.project / "docs" / "fixture"
        write(self.inside / "guide.md", "# Guide\n\nThe widget stores one named value.\n")
        self.patch(paths, "SOURCE_ROOT", new=self.project)

    def test_a_source_on_another_volume_is_stored_below_the_code_folder_and_read_back_by_every_reader(self) -> None:
        reader = configuration.stored_source_root
        read = []

        def recorded(stored):
            read.append((stored, reader(stored)))
            return read[-1][1]

        with patch.object(os.path, "relpath", other_volume(self.project)):
            identifier = self.invoke("--create_campaign", NAME, "--input_dir", str(self.inside))["campaign_id"]
            config = campaign_layout.pair_for(identifier).campaign_folder / "campaign.json"
            self.assertEqual(json.loads(config.read_text(encoding="utf-8"))["source_root"], "$SOURCE_ROOT/docs/fixture")
            self.assertEqual(configuration.load_campaign(config).source_root, self.inside)
            found = [campaign for campaign in campaign_discovery.find_campaigns() if campaign.identifier == identifier]
            self.assertEqual([(campaign.source_root, [text for text in campaign.warnings if "source_root" in text])
                              for campaign in found], [(self.inside, [])])
            with patch.object(configuration, "stored_source_root", side_effect=recorded):
                result, _prompt = self.delete(identifier, "no")
        assert isinstance(result, KaizenDenied)
        self.assertEqual(result.code, "DENIED_ENGINE_DELETE_NOT_CONFIRMED")
        self.assertEqual(read, [("$SOURCE_ROOT/docs/fixture", self.inside)])
        self.assertEqual(configuration.load_campaign(config).source_root, self.inside)

    def test_the_delete_refusal_reads_a_code_folder_source_inside_the_campaign_files(self) -> None:
        identifier = self.create()["campaign_id"]
        pair = campaign_layout.pair_for(identifier)
        config = pair.campaign_folder / "campaign.json"
        stored = json.loads(config.read_text(encoding="utf-8"))
        stored["source_root"] = "$SOURCE_ROOT/" + (pair.campaign_folder / "documents").relative_to(self.base).as_posix()
        write(config, json.dumps(stored))
        with patch.object(paths, "SOURCE_ROOT", self.base):
            result, prompt = self.delete(identifier, "yes")
        assert isinstance(result, KaizenDenied)
        self.assertEqual((result.code, prompt), ("DENIED_ENGINE_CAMPAIGN_SOURCE", ""))
        self.assertTrue(config.is_file())
        self.assertEqual([row["campaign_id"] for row in self.rows()], [identifier])

    def test_a_source_outside_every_declared_root_is_refused_before_any_folder_exists(self) -> None:
        shown = paths.shown_path(self.source)
        with roots_elsewhere(self.base):
            denied = self.refused("DENIED_ENGINE_INPUT", "--create_campaign", NAME, "--input_dir", str(self.source))
            with self.assertRaises(campaign_init.InitError) as refused:
                campaign_init.create_campaign(NAME, self.source, "fixture")
        self.assertEqual(denied.fields["message"], f"input directory lies outside every declared root: {shown}")
        self.assertEqual(str(refused.exception), f"source root lies outside every declared root: {shown}")
        for text in (json.dumps(denied.fields), str(refused.exception)):
            unshown(self, paths.TOOL_ROOT, text)
        self.assertFalse(self.campaigns.exists())
        self.assertFalse(self.work.exists())
        self.assertEqual(self.rows(), [])

    def test_a_stored_source_outside_every_declared_root_does_not_load_in_either_form(self) -> None:
        config = campaign_layout.pair_for(self.create()["campaign_id"]).campaign_folder / "campaign.json"
        stored = json.loads(config.read_text(encoding="utf-8"))
        before = config.read_bytes()
        with roots_elsewhere(self.base):
            with self.assertRaises(configuration.PipelineError) as refused:
                configuration.load_campaign(config)
        self.assertEqual(str(refused.exception),
                         f"source root refused (DENIED_PATH_OUTSIDE_ROOTS): {stored['source_root']}")
        self.assertEqual(config.read_bytes(), before)
        write(config, json.dumps({**stored, "source_root": "$SOURCE_ROOT/../../docs/fixture"}))
        with roots_elsewhere(self.base):
            with self.assertRaises(configuration.PipelineError) as refused:
                configuration.load_campaign(config)
        self.assertEqual(str(refused.exception),
                         "source root refused (DENIED_PATH_OUTSIDE_ROOTS): $SOURCE_ROOT/../../docs/fixture")


class DataRootChecks(unittest.TestCase):
    """A child process started in a scratch project's code folder, whose tool root, DEVROOT, Kaizen folder and campaign
    source all lie in one scratch folder."""

    def test_a_project_keeps_its_campaign_and_database_in_its_kaizen_folder(self) -> None:
        roots, project = initialized_project(self)
        source = roots.devroot / "docs" / "fixture"
        write(source / "guide.md", "# Guide\n\nThe widget stores one named value.\n")
        write(roots.base / "create_child.py", CHILD)
        tool = entries(roots.tool)
        completed = subprocess.run([sys.executable, "-B", str(roots.base / "create_child.py"), str(source)],
                                   cwd=str(project), env=project_environment(roots), capture_output=True, text=True,
                                   encoding="utf-8", errors="replace", timeout=300)
        self.assertEqual(completed.returncode, 0, completed.stdout[-2000:] + completed.stderr[-2000:])
        answer = json.loads(completed.stdout)
        sibling = roots.projects / "Kaizen_app"
        identifier = answer["campaign_id"]
        campaigns = sibling / "generation" / "reprose" / "campaigns"
        self.assertEqual({key: Path(answer[key]) for key in ("data_root", "campaigns_root", "work_root", "database")},
                         {"data_root": sibling, "campaigns_root": campaigns, "work_root": sibling / "work",
                          "database": sibling / "db" / "reprose.db"})
        self.assertEqual((Path(answer["campaign_folder"]), Path(answer["work_folder"])),
                         (campaigns / identifier, sibling / "work" / identifier))
        self.assertTrue((campaigns / identifier / "campaign.json").is_file())
        self.assertTrue((sibling / "work" / identifier / "working").is_dir())
        self.assertEqual(list(campaign_rows.registered(path=sibling / "db" / "reprose.db")), [identifier])
        self.assertEqual([path.relative_to(project).as_posix() for path in project.rglob("*")], ["app.py"])
        self.assertEqual(entries(roots.tool), tool)
        self.assertEqual(sorted(entry.name for entry in roots.devroot.iterdir()), ["PROJECTS", "app", "docs"])
        self.assertEqual([entry.name for entry in roots.projects.iterdir()], ["Kaizen_app"])


class ExternalProjectChecks(unittest.TestCase):
    """kaizen.py and the succession command as child processes started in a project's code folder app, whose tool root,
    DEVROOT and Kaizen folder lie in one scratch folder and whose campaign source lies in the project. The succession
    command has no kaizen.py leaf, so it runs as its module. No runner, provider CLI or window starts."""

    def setUp(self) -> None:
        self.roots, self.project = initialized_project(self)
        self.source = self.project / "staged" / "fixture"
        write(self.source / "guide.md", "# Guide\n\nThe widget stores one named value.\n")
        self.sibling = self.roots.projects / "Kaizen_app"
        self.campaigns = self.sibling / "generation" / "reprose" / "campaigns"

    def child(self, command: list[str]) -> subprocess.CompletedProcess:
        return subprocess.run(command, cwd=str(self.project), env=project_environment(self.roots), stdin=subprocess.DEVNULL,
                              capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300)

    def kaizen(self, *arguments: str) -> dict:
        completed = self.child([sys.executable, "-B", str(paths.ENGINE_ROOT / "kaizen.py"), *arguments, "--output_json"])
        self.assertEqual(completed.returncode, 0, completed.stdout[-2000:] + completed.stderr[-2000:])
        return json.loads(completed.stdout)

    def succession(self, campaigns_root: str, first: Path) -> tuple[int, dict, str]:
        completed = self.child([sys.executable, "-m", SUCCESSION, "--agent", "codex",
                                "--staged-root", str(self.project / "staged"), "--campaigns-root", campaigns_root,
                                "--first-campaign", str(first), "--supervisor-lock", str(self.campaigns / "succession.lock"),
                                "--dry-run"])
        output = completed.stdout + completed.stderr
        self.assertNotIn("Traceback", completed.stderr, output[-2000:])
        return completed.returncode, json.loads(completed.stdout.splitlines()[-1]), output

    def test_an_external_project_creates_loads_and_supervises_its_campaign_under_its_data_root(self) -> None:
        data = "devroot/PROJECTS/Kaizen_app"
        before = entries(self.roots.base)
        created = self.kaizen("manage", "engines", "reprose", "--create_campaign", NAME, "--input_dir", str(self.source))
        identifier = created["campaign_id"]
        first = self.campaigns / identifier
        self.assertEqual((created["status"], created["skill"], created["campaign_folder"], created["work_folder"]),
                         ("CREATED", "fixture", f"$DATA_ROOT/generation/reprose/campaigns/{identifier}",
                          f"$DATA_ROOT/work/{identifier}"))
        stored = json.loads((first / "campaign.json").read_text(encoding="utf-8"))
        self.assertEqual(stored["source_root"], "$SOURCE_ROOT/staged/fixture")
        loaded = self.kaizen("manage", "engines", "reprose", "--campaign", str(first / "campaign.json"),
                             "--provider", "codex", "--dry_run")
        self.assertEqual((loaded["status"], loaded["campaign_id"], loaded["name"]), ("PREVIEW", identifier, NAME))
        spellings = {"relative": "../PROJECTS/Kaizen_app/generation/reprose/campaigns", "absolute": str(self.campaigns),
                     "forward slashes": self.campaigns.as_posix(), "trailing separator": str(self.campaigns) + os.sep}
        if os.name == "nt":
            spellings.update({"backslashes": "..\\PROJECTS\\Kaizen_app\\generation\\reprose\\campaigns",
                              "other case": str(self.campaigns).swapcase()})
        for label, spelling in spellings.items():
            with self.subTest(spelling=label):
                code, record, output = self.succession(spelling, first)
                self.assertEqual((code, record["stop_reason"]), (0, "dry-run"), output[-2000:])
                self.assertEqual([(row["skill"], row["campaigns"], row["names"], row["missing"])
                                  for row in record["skills"]],
                                 [("fixture", [f"$DATA_ROOT/generation/reprose/campaigns/{identifier}"], [NAME], False)])
        expected = "Kaizen_app/generation/reprose/campaigns"
        refused = {"Kaizen's own campaigns folder": (self.roots.tool / "generation" / "reprose" / "campaigns",
                                                     "generation/reprose/campaigns"),
                   "the parent in the data root": (self.sibling / "generation" / "reprose", "Kaizen_app/generation/reprose"),
                   "a folder outside both roots": (self.roots.base / "elsewhere", "elsewhere")}
        for label, (root, shown) in refused.items():
            with self.subTest(refused=label):
                code, record, output = self.succession(str(root), first)
                self.assertEqual((code, record["stop_reason"], record["campaigns_root"], record["campaigns_folder"]),
                                 (2, "campaigns-root-mismatch", shown, expected))
                self.assertIn(f"--campaigns-root {expected}", record["required_action"])
                unshown(self, self.roots.base, output)
        after = entries(self.roots.base)
        changed = sorted(name for name in before.keys() | after.keys() if before.get(name) != after.get(name))
        self.assertEqual([name for name in changed if name != data and not name.startswith(data + "/")], [])
        for written in (f"{data}/generation/reprose/campaigns/{identifier}/campaign.json", f"{data}/work/{identifier}",
                        f"{data}/db/reprose.db"):
            self.assertIn(written, changed)
        self.assertFalse((self.roots.tool / "generation" / "reprose").exists())
        self.assertFalse((self.roots.tool / "db" / "reprose.db").exists())
        self.assertEqual(list(campaign_rows.registered(path=self.sibling / "db" / "reprose.db")), [identifier])


if __name__ == "__main__":
    unittest.main()
