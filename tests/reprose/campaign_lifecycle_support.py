"""Shared helpers of the campaign lifecycle and campaign root tests: the scratch folder, the file readers and writer,
the simulated link and other volume, the roots elsewhere, the initialized scratch project with its child environment,
and the fixture whose anchors, campaign database and discovery sit in the scratch folder with one staged fixture
skill."""

from __future__ import annotations

from contextlib import contextmanager, redirect_stderr, redirect_stdout
import hashlib
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import tomllib
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from tests.project_fixture import ScratchRoots
from tests.reprose import campaign_fixture, test_settings
from kaizen_components import configuration_settings, paths
from kaizen_components.denials import KaizenDenied
from kaizen_components.manage import engine_service
from kaizen_components.reprose_engine import discovery_roots
from kaizen_components.reprose_engine.campaign import campaign_commands
from kaizen_components.reprose_engine.controllers import succession
from kaizen_components.reprose_engine.database import campaigns as campaign_rows, controllers as controller_rows
from kaizen_components.savmi import catalogue, parser


NAME = "alpha_beta_gamma"
RENAMED = "delta_epsilon_zeta"
GUI_LEAF = SimpleNamespace(family="manage", area="gui", verb="monitor")
SUCCESSION = "kaizen_components.reprose_engine.controllers.succession_command"
CHILD = """import json
import sys
from pathlib import Path

from kaizen_components import paths
from kaizen_components.reprose_engine import campaign_init, campaign_layout
from kaizen_components.reprose_engine.database.connection import database_path

result = campaign_init.create_campaign("sibling_campaign_run", Path(sys.argv[1]), "fixture")
print(json.dumps({
    "data_root": str(paths.DATA_ROOT), "campaigns_root": str(campaign_layout.CAMPAIGNS_ROOT),
    "work_root": str(campaign_layout.WORK_ROOT), "database": str(database_path()),
    "campaign_id": result["campaign_id"], "campaign_folder": result["campaign_folder"],
    "work_folder": result["work_folder"],
}))
"""


def scratch(test: unittest.TestCase) -> Path:
    """A folder in the run's fixture root, removed when the test ends."""

    temporary = tempfile.TemporaryDirectory(dir=os.environ["KAIZEN_TEST_FIXTURE_ROOT"], prefix="campaign-lifecycle-")
    test.addCleanup(temporary.cleanup)
    return Path(temporary.name).resolve()


def files(folder: Path) -> dict[str, str]:
    """Every file below folder with the sha256 of its bytes."""

    return {path.relative_to(folder).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
            for path in sorted(folder.rglob("*")) if path.is_file()}


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


def entries(folder: Path) -> dict[str, tuple]:
    """Every entry under folder, the folder itself included, by relative POSIX path: whether it is a folder, its size,
    its modification time and, for a file, its sha256."""

    listed = {}
    for path in [folder, *sorted(folder.rglob("*"))]:
        status = path.lstat()
        digest = hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None
        listed[path.relative_to(folder).as_posix()] = (path.is_dir(), status.st_size, status.st_mtime_ns, digest)
    return listed


def make_link(test: unittest.TestCase, link: Path, target: Path) -> bool:
    """A directory link at link, a junction on Windows and a symlink elsewhere, removed before the scratch folder is;
    False when this platform cannot make one here."""

    try:
        if os.name == "nt":
            import _winapi

            _winapi.CreateJunction(str(target), str(link))
        else:
            os.symlink(str(target), str(link), target_is_directory=True)
    except (AttributeError, ImportError, NotImplementedError, OSError, ValueError):
        return False
    test.addCleanup(os.rmdir if os.name == "nt" else os.unlink, link)
    return True


def other_volume(root: Path):
    """An os.path.relpath that raises for a path inside root, as it does for a path on another drive than its start."""

    relpath = os.path.relpath
    inside = os.path.normcase(str(root))

    def raising(path, start=None):
        target = os.path.normcase(os.path.abspath(os.fspath(path)))
        if target == inside or target.startswith(inside + os.sep):
            raise ValueError("path is on another mount than start")
        return relpath(path, start)

    return raising


def unshown(test: unittest.TestCase, root: Path, text: str) -> None:
    """Assert that text names no absolute spelling of root, in any letter case."""

    for spelling in (str(root), root.as_posix(), json.dumps(str(root))[1:-1]):
        test.assertNotIn(spelling.casefold(), text.casefold())


@contextmanager
def roots_elsewhere(base: Path):
    """Every declared root moved into base/dev, which holds none of the scratch folders: DEVROOT there, and the selected
    project's code folder and Kaizen folder in it."""

    dev = base / "dev"
    with patch.dict(os.environ, {"DEVROOT": str(dev)}), \
            patch.multiple(paths, SOURCE_ROOT=dev / "app", DATA_ROOT=dev / "PROJECTS" / "Kaizen_app"):
        yield


def initialized_project(test: unittest.TestCase) -> tuple[ScratchRoots, Path]:
    """Scratch roots holding the code folder app, a plain folder whose Kaizen folder manage projects initialize makes."""

    roots = ScratchRoots(scratch(test))
    roots.reconcile()
    project = roots.code_folder("app", git=False)
    answer, code = roots.run(project, "manage", "projects", "initialize")
    test.assertEqual((code, answer.get("data_root")), (0, "Kaizen_app"), answer)
    return roots, project


def project_environment(roots: ScratchRoots) -> dict[str, str]:
    """The environment of a child started in the scratch project's code folder: the scratch KAIZEN and DEVROOT, no
    declared model root, and the engine first on the import path, since that folder holds no engine code."""

    return paths.child_environment({name: value for name, value in roots.environment().items()
                                    if not name.startswith("DEVMODELS")})


class CampaignCommandFixture(unittest.TestCase):
    """Both anchors, the campaign database and discovery inside the scratch folder, with one staged fixture skill."""

    def setUp(self) -> None:
        self.base = scratch(self)
        self.campaigns, self.work = campaign_fixture.anchor_campaigns(self, self.base)
        self.staged = self.base / "staged"
        self.source = self.staged / "fixture"
        write(self.source / "guide.md", "# Guide\n\nThe widget stores one named value.\n")
        write(self.source / "notes.md", "# Notes\n\nA second page holds a longer note about the widget and its value.\n")
        tree = tomllib.loads(test_settings.CONFIGURATION)
        self.patch(configuration_settings, "document", side_effect=lambda: test_settings.fixture_document(tree))
        self.patch(catalogue, "pack_name", return_value="english")
        catalogue.forget()
        self.addCleanup(catalogue.forget)
        declared = discovery_roots.load
        self.patch(discovery_roots, "load",
                   side_effect=lambda path=None, *, tool_root=None: declared(path, tool_root=tool_root or self.base))
        self.patch(sys, "stdin", new=io.StringIO(""))

    def patch(self, target, name, **kwargs):
        replacement = patch.object(target, name, **kwargs)
        self.addCleanup(replacement.stop)
        return replacement.start()

    def invoke(self, *arguments: str) -> dict:
        invocation = parser.parse(["manage", "engines", "reprose", *arguments, "--output_json"])
        assert isinstance(invocation, parser.Invocation)
        return engine_service._engine(invocation.leaf, invocation.leaf.verb, invocation.options)

    def refused(self, code: str, *arguments: str) -> KaizenDenied:
        with self.assertRaises(KaizenDenied) as denied:
            self.invoke(*arguments)
        self.assertEqual(denied.exception.code, code, denied.exception.fields)
        return denied.exception

    def create(self, name: str = NAME, *arguments: str) -> dict:
        return self.invoke("--create_campaign", name, "--input_dir", str(self.source), *arguments)

    def delete(self, identifier: str, answer: str) -> tuple[dict | KaizenDenied, str]:
        prompt = io.StringIO()
        with patch.object(sys, "stdin", io.StringIO(answer + "\n")), redirect_stderr(prompt):
            try:
                result = self.invoke("--delete_campaign", identifier)
            except KaizenDenied as denied:
                result = denied
        return result, prompt.getvalue()

    def rows(self) -> list[dict]:
        """Every campaign row of the scratch folder's campaign database, by ID; none before the first campaign."""

        return list(campaign_rows.registered().values())

    def controllers(self) -> list[dict]:
        """Every controller row of the scratch folder's campaign database, newest start first."""

        return controller_rows.listing()

    def helper(self, *arguments: str) -> dict:
        output = io.StringIO()
        with redirect_stdout(output):
            code = campaign_commands.main(list(arguments))
        self.assertEqual(code, 0, output.getvalue())
        return json.loads(output.getvalue())

    def supervise(self, first: Path, campaigns_root: str | os.PathLike[str] | None = None,
                  **options) -> tuple[dict, list[dict]]:
        events: list[dict] = []

        def join(*_arguments, **_options):
            raise AssertionError("a complete campaign is never joined")

        with patch.object(succession.JoinSettings, "resolved", lambda settings, _harness: settings), \
                patch.object(succession, "load_settings", return_value=SimpleNamespace(automatic_relaunch_limit=0)):
            result = succession.supervise_campaigns(
                staged_root=self.staged, campaigns_root=campaigns_root or self.campaigns, first_campaign=first,
                supervisor_lock=self.base / "succession.lock", harness="codex",
                emit=events.append, join=join,
                completion_probe=lambda *_arguments, **_options: succession.CompletionState(1, 1, True), **options,
            )
        return result, [event for event in events if event.get("event") == "campaign-selected"]
