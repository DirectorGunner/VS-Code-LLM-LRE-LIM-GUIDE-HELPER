"""The project context of the graph verbs over scratch repositories: an explicit selection wins over the active root
and every selection is labelled by how it was chosen, the selected project's code folder as the active project. Folder
and checkout identity are path-based; linked worktrees share optional Git lineage while keeping distinct folder
identities. Missing roots deny by name with their remedy, every checkout's store, build staging, page and chooser lie in
the selected project's data root, a checkout of another folder included, with no Kaizen folder made for that folder,
while its page, staging and setting hang off its id, and an operating system error names its files tool-root-relative.
A relative repository is taken from the tool root, a root under no declared root, a declared model root included, is
refused naming the declared roots by variable, a checkout on another volume, as simulated, is located under DEVROOT, and
a suggested command carries the location as one quoted shell word."""
import os
import shlex
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from kaizen_components import paths  # noqa: E402
from kaizen_components.denials import KaizenDenied  # noqa: E402
from kaizen_components.graph.knowledge import project  # noqa: E402
from tests.knowledge_graph import graph_fixture as fixture  # noqa: E402


class ProjectContext(unittest.TestCase):
    def setUp(self):
        if fixture.git_executable() is None:
            self.skipTest("git is unavailable, so no scratch repository can be built")
        self.scratch = fixture.scratch(self, "knowledge-project-")

    def repository(self, relative, files):
        repository = fixture.Repository(at=self.scratch / relative)
        repository.commit(files, "first")
        return repository

    def denial(self, root):
        with self.assertRaises(KaizenDenied) as raised:
            project.identify(root)
        return raised.exception

    def declare(self, **values):
        """Patch this process's environment for the rest of the test so the declared roots are the ones named."""
        patcher = patch.dict(os.environ, fixture.declared_environment(**values), clear=True)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_explicit_selection_wins_and_each_selection_is_labelled(self):
        first = self.repository("one/repo", {"a.py": "def a():\n    return 1\n"})
        second = self.repository("two/repo", {"b.py": "def b():\n    return 2\n"})
        self.declare(DEVROOT=str(self.scratch))
        explicit = project.select(str(first.root), second.root)
        self.assertEqual((explicit.root, explicit.selection, explicit.identity["name"]), (first.root, "explicit", "repo"))
        self.assertEqual(project.select(None, second.root).selection, "tool root")
        with patch.object(project, "SOURCE_ROOT", second.root):
            active = project.select(None, second.root)
        self.assertEqual((active.root, active.selection, active.identity["kaizen"]), (second.root, "active project", False))
        with patch.object(project, "ENGINE_ROOT", second.root):
            own = project.select(None, second.root)
            self.assertEqual((own.selection, own.identity["kaizen"], own.facts()["selection"]), ("kaizen", True, "kaizen"))
            self.assertEqual((own.repository_flag(), explicit.repository_flag()), ("", f' --repository "{explicit.identity["root"]}"'))
        for value in ("", "   "):
            with self.subTest(value=value):
                with self.assertRaises(KaizenDenied) as raised:
                    project.select(value, second.root)
                self.assertEqual(raised.exception.code, "DENIED_GRAPH_PROJECT_INVALID")

    def test_path_identities_stay_separate_while_worktrees_share_git_lineage(self):
        first = self.repository("one/repo", {"a.py": "def a():\n    return 1\n"})
        second = self.repository("two/repo", {"b.py": "def b():\n    return 2\n"})
        one, two = project.identify(first.root), project.identify(second.root)
        self.assertEqual((one["name"], two["name"], one["worktree"], two["worktree"]), ("repo", "repo", "main", "main"))
        self.assertNotEqual(one["checkout_id"], two["checkout_id"])
        self.assertNotEqual(one["project_id"], two["project_id"])
        self.assertEqual((len(one["checkout_id"]), len(one["project_id"])), (project.ID_DIGITS, project.ID_DIGITS))
        self.assertEqual(one["root"], project.shown(first.root))
        linked = self.scratch / "one" / "side"
        first.git("worktree", "add", str(linked), "-b", "side")
        side = project.identify(linked)
        self.assertEqual((side["worktree"], project.history.probe(linked)["project_id"], side["name"]),
                         ("linked", project.history.probe(first.root)["project_id"], "side"))
        self.assertNotEqual(side["project_id"], one["project_id"])
        self.assertNotEqual(side["checkout_id"], one["checkout_id"])
        self.assertTrue((linked / ".git").is_file())
        self.assertEqual(project.identify(first.root), one, "identification is stable across calls")
        if os.path.normcase("A") != "A":
            spelled = Path(str(first.root).swapcase())
            self.assertEqual(project.identify(spelled)["checkout_id"], one["checkout_id"], "one directory under two spellings is one checkout")

    def test_existing_folders_are_supported_and_missing_roots_deny_with_a_remedy(self):
        repository = self.repository("one/repo", {"pkg/a.py": "def a():\n    return 1\n"})
        missing = self.denial(self.scratch / "absent")
        self.assertEqual((missing.code, missing.exit_code, missing.fields["reason"]), ("DENIED_GRAPH_PROJECT_INVALID", 2, "no directory at the path"))
        self.assertTrue(missing.fields["required_action"])
        plain = self.scratch / "plain"
        plain.mkdir()
        for root in (plain, repository.root / "pkg"):
            with self.subTest(root=root):
                identified = project.identify(root)
                self.assertEqual((identified["worktree"], project.history.probe(root)["reason"]), ("folder", "not_repository"))
        empty = fixture.Repository(at=self.scratch / "empty")
        unborn = project.identify(empty.root)
        self.assertEqual(project.history.probe(empty.root)["reason"], "no_commits")
        self.assertEqual(project.identify(repository.root)["worktree"], "main")

    def test_every_graph_lies_in_the_selected_data_root_and_the_other_paths_hang_off_the_checkout_id(self):
        """Run from Kaizen, a checkout's store, pages and staging lie in the tool root; run from a project, they lie in
        that project's Kaizen folder, a checkout of another folder included, and no Kaizen folder is made for the
        checkout. The project's own folder keeps its store at db/graph/knowledge.db and any other folder at
        db/graph/<checkout id>/knowledge.db."""
        repository = self.repository("one/repo", {"a.py": "def a():\n    return 1\n"})
        self.declare(DEVROOT=str(self.scratch))
        data = self.scratch / "PROJECTS" / "Kaizen_app"
        kaizen = project.select(str(repository.root), self.scratch)
        with patch.multiple(project, SOURCE_ROOT=self.scratch / "app", DATA_ROOT=data):
            other = project.select(str(repository.root), self.scratch)
        with patch.multiple(project, SOURCE_ROOT=repository.root, DATA_ROOT=data):
            own = project.select(None, repository.root)
        checkout = kaizen.checkout_id
        for selected, root, store in ((kaizen, project.TOOL_ROOT, Path(checkout) / "knowledge.db"),
                                      (other, data, Path(checkout) / "knowledge.db"), (own, data, Path("knowledge.db"))):
            with self.subTest(data_root=root.name, selection=selected.selection):
                self.assertEqual((selected.checkout_id, selected.store_path, selected.ui_root, selected.staging),
                                 (checkout, root / "db" / "graph" / store, root / "graph" / "knowledge",
                                  root / "runtime" / "graph" / "knowledge" / checkout))
                self.assertEqual(selected.page_path, selected.ui_root / checkout / "knowledge_graph.html")
                self.assertEqual((selected.setting, selected.chooser_path), (f"knowledge_graph.checkout.{checkout}", selected.ui_root / "index.html"))
        self.assertEqual(own.selection, "active project")
        self.assertEqual(list(self.scratch.rglob("Kaizen_*")), [])

    def test_an_operating_system_error_names_its_files_by_their_shown_form(self):
        """An operating system error shows its type, error code and message with its file names tool-root-relative in
        place of the absolute paths its own message spells; any other exception shows its type and message."""
        source, target = project.TOOL_ROOT / "runtime" / "x.candidate", project.TOOL_ROOT / "generation" / "x.html"
        renamed = project.error_text(PermissionError(13, "Access is denied", str(source), None, str(target)))
        self.assertEqual(renamed, "PermissionError: [Errno 13] Access is denied: runtime/x.candidate -> generation/x.html")
        opened = project.error_text(FileNotFoundError(2, "No such file or directory", str(source)))
        self.assertEqual(opened, "FileNotFoundError: [Errno 2] No such file or directory: runtime/x.candidate")
        for text in (renamed, opened):
            self.assertNotIn(str(project.TOOL_ROOT), text)
            self.assertNotIn(project.TOOL_ROOT.as_posix(), text)
        self.assertEqual(project.error_text(RuntimeError("injected rendering failure")), "RuntimeError: injected rendering failure")

    def test_a_relative_repository_is_taken_from_the_tool_root(self):
        """A relative repository names one checkout from any working directory: it is taken from the tool root, never
        from the directory the command runs in."""
        repository = self.repository("one/my repo", {"a.py": "def a():\n    return 1\n"})
        self.declare(DEVROOT=str(self.scratch))
        elsewhere = self.scratch / "elsewhere"
        elsewhere.mkdir()
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(elsewhere)
        selected = project.select(project.shown(repository.root), self.scratch)
        self.assertEqual((selected.root, selected.selection, selected.identity), (repository.root, "explicit", project.identify(repository.root)))

    def test_a_root_under_no_declared_root_is_refused_naming_the_roots_by_variable(self):
        """A checkout lies under DEVROOT, or it is refused naming the declared roots by variable; a declared model root
        serves model use only, so a checkout under it is refused the same way, and with DEVROOT undeclared the tool root
        stands in for it."""
        held = {name: self.repository(f"{name}/repo", {"a.py": "def a():\n    return 1\n"}) for name in ("dev", "models", "outside")}
        self.declare(DEVROOT=str(self.scratch / "dev"), DEVMODELS1=str(self.scratch / "models"))
        self.assertEqual(project.identify(held["dev"].root)["root"], project.shown(held["dev"].root))
        for name in ("models", "outside"):
            with self.subTest(refused=name):
                denial = self.denial(held[name].root)
                self.assertEqual((denial.code, denial.fields["reason"], denial.fields["path"], denial.fields["roots"]),
                                 ("DENIED_GRAPH_PROJECT_UNSUPPORTED", "the repository lies under no declared root", project.shown(held[name].root),
                                  ["DEVROOT"]))
        self.declare()
        with patch.object(project, "TOOL_ROOT", self.scratch / "dev"), patch.object(paths, "TOOL_ROOT", self.scratch / "dev"):
            self.assertEqual(project.identify(held["dev"].root)["root"], "repo")
            self.assertEqual(self.denial(held["models"].root).fields["roots"], ["KAIZEN"])

    def test_the_command_word_quotes_the_location_as_one_shell_word(self):
        """A suggested command carries the location as one POSIX shell word: bare when it holds only letters, digits and
        ./_-, else in double quotes with $, backquote, double quote and backslash escaped, the variable of a declared root
        on another volume left for the shell to expand. Split as shlex splits it, the word is the location; shlex keeps
        the backslash before $ and backquote inside double quotes, so those words are compared as text only."""
        cases = {(None, "work/repo"): "work/repo", (None, "dev/my repo"): '"dev/my repo"', (None, 'a "b" \\c'): '"a \\"b\\" \\\\c"',
                 (None, "a$b`c"): '"a\\$b\\`c"', ("DEVMODELS1", "."): '"$DEVMODELS1"', ("DEVMODELS1", "far repo"): '"$DEVMODELS1/far repo"',
                 ("DEVMODELS1", "x$y"): '"$DEVMODELS1/x\\$y"'}
        for placed, word in cases.items():
            with self.subTest(placed=placed), patch.object(project, "placement", lambda root, placed=placed: placed):
                self.assertEqual(project.command_word(self.scratch), word)
                if not set("$`") & set(placed[1]):
                    self.assertEqual(shlex.split(word), [project.location(self.scratch)])

    def test_a_checkout_on_another_volume_is_located_under_its_declared_root(self):
        """Simulated through an os.path.relpath that raises for the scratch paths against the tool root, as across drives:
        a checkout on another volume is located as $DEVROOT/<path>, the variable alone for a checkout at DEVROOT itself,
        and the suggested command, split as a shell splits it and expanded, names the checkout again."""
        far = self.repository("dev/far repo", {"pkg/a.py": "def a():\n    return 1\n"})
        whole = self.repository("whole", {"b.py": "def b():\n    return 2\n"})
        with patch.object(os.path, "relpath", fixture.other_volume(self.scratch, project.TOOL_ROOT)):
            for name, repository, devroot, expected in (("far", far, self.scratch / "dev", "$DEVROOT/far repo"),
                                                        ("whole", whole, whole.root, "$DEVROOT")):
                with self.subTest(checkout=name):
                    self.declare(DEVROOT=str(devroot))
                    selected = project.select(str(repository.root), self.scratch)
                    self.assertEqual(selected.identity["root"], expected)
                    words = shlex.split(selected.repository_flag())
                    self.assertEqual((words[0], project.select(os.path.expandvars(words[1]), self.scratch).checkout_id), ("--repository", selected.checkout_id))
            self.declare(DEVROOT=str(self.scratch / "dev"))
            inside = project.identify(far.root / "pkg")
            self.assertEqual((inside["root"], project.history.probe(far.root / "pkg")["reason"]), ("$DEVROOT/far repo/pkg", "not_repository"))
            self.declare(DEVROOT=str(self.scratch))
            self.assertEqual(project.identify(far.root)["root"], "$DEVROOT/dev/far repo")


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "subprocess",
    "subjects": ["kaizen_components.graph.knowledge.project", "kaizen_components.graph.knowledge.inputs"],
}


if __name__ == "__main__":
    unittest.main()
