"""Focused checks for the declared path roots: a payload or content path resolves under DEVROOT and the
selected project's code folder and Kaizen folder, a declared model root admits a model asset and
nothing else, a path outside every root answers the typed denial that shows the path tool-root-relative
or by name and names each root by the variable that declares it, a missing model asset names the model
root variables searched, a refused transcript source shows its path the same way, and the tool root
stands in, named KAIZEN, when DEVROOT is undeclared. The tool root, the code folder and the data root
are the selection's, with the record anchors in the data root and the machine-wide ones in the tool
root; a process refuses to act once KAIZEN names another folder than it selected from; a folder made on
first use must lie in the data root, and importing the package makes no folder. No folder stands in
for an undeclared DEVROOT in the model catalog, the skill stores, the ComfyUI home, the code audit and
code vector DEVROOT or the local runtime pointer root either: the catalogs of the declared model roots
need no DEVROOT, a named skill store lies inside $DEVSKILLS, $DEVROOT or $KAIZEN, an override of the
ComfyUI home or the pointer root inside $DEVROOT or $KAIZEN, and a dev_root inside DEVROOT. An
incomplete code audit keeps the required_action of the denial beneath it, such as declaring DEVROOT.
The code folder and the Kaizen folder are declared roots themselves, never their parents or drive. A
stored path is written below $KAIZEN with no prefix or as $SOURCE_ROOT, $DATA_ROOT, $DEVSKILLS,
$DEVMODELS<n> or $DEVROOT and the path below that folder, the most specific folder that holds it, a
path under none of them is refused, and every form reads back to the same file wherever the folder
lies, on another volume too. Those checks keep every root in the run's fixture root and simulate
another volume with an os.path.relpath that raises, so no other volume is touched; the import check
runs a child process over scratch roots (tests/project_fixture.py)."""

from __future__ import annotations

import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from kaizen_components import (
    blocker_evaluation_evidence, comfy_runtime, delegation_review, glld_evidence, model_catalog, model_roots, paths,
    project_selection)
from kaizen_components.denials import KaizenDenied
from kaizen_components.hashing import file_sha256, utc_text_hash
from kaizen_components.manage import skill_dispatch, vector_commands
from kaizen_components.orchestration import local_runtime_pointer
from kaizen_components.session_import import source_paths
from kaizen_components.skill_context_management import inventory
from kaizen_components.verify.code_audit import command as code_audit_command
from kaizen_components.verify.code_line_audit_scan import AuditError
from tests.project_fixture import FLAGS, ScratchRoots

CHECKED_AT = "2026-09-29T00:00:00Z"
PROJECT_ROOTS = ["DEVROOT", "SOURCE_ROOT", "DATA_ROOT"]
# Kaizen's own configuration.toml, which a fixture tool root receives when a reader under test reads a setting.
CONFIGURATION = paths.TOOL_ROOT / "configuration.toml"


def fixture_base(test: unittest.TestCase, prefix: str) -> Path:
    """A folder in the run's fixture root, removed when the test ends."""
    temporary = tempfile.TemporaryDirectory(dir=os.environ["KAIZEN_TEST_FIXTURE_ROOT"], prefix=prefix)
    test.addCleanup(temporary.cleanup)
    return Path(temporary.name).resolve()


def listing(base: Path) -> list[str]:
    return sorted(path.relative_to(base).as_posix() for path in base.rglob("*"))


class DeclaredRootChecks(unittest.TestCase):
    """DEVROOT, a code folder and a Kaizen folder in it standing for a selected project's, two declared model roots and
    a folder outside them, all in the run's fixture root, since Kaizen's own roots, the tool root, hold that root."""

    def setUp(self):
        self.base = fixture_base(self, "path-roots-")
        self.devroot = self.base / "dev"
        self.source = self.devroot / "app"
        self.data = self.devroot / "PROJECTS" / "Kaizen_app"
        self.models1 = self.base / "models1"
        self.models2 = self.base / "models2"
        self.outside = self.base / "elsewhere"
        for directory in (self.devroot, self.models1, self.models2, self.outside):
            directory.mkdir()
            (directory / "request.json").write_text("{}", encoding="utf-8", newline="\n")
        for directory in (self.source, self.data):
            directory.mkdir(parents=True)
        for patcher in (mock.patch.dict(os.environ, {"DEVROOT": str(self.devroot), "DEVMODELS1": str(self.models1),
                                                     "DEVMODELS2": str(self.models2)}),
                        mock.patch.multiple(paths, SOURCE_ROOT=self.source, DATA_ROOT=self.data)):
            patcher.start()
            self.addCleanup(patcher.stop)

    def refused(self, call, *arguments, **keywords) -> dict:
        with self.assertRaises(KaizenDenied) as denied:
            call(*arguments, **keywords)
        self.assertEqual(denied.exception.code, "DENIED_PATH_OUTSIDE_ROOTS")
        return denied.exception.fields

    def test_the_roots_are_devroot_the_code_folder_and_the_kaizen_folder_and_no_model_root(self):
        self.assertEqual(paths.declared_roots(), (self.devroot, self.source, self.data))

    def test_a_model_root_admits_a_model_asset_and_nothing_else(self):
        target = self.models2 / "request.json"
        self.assertEqual(paths.resolve_declared_path(str(target), model_asset=True), target.resolve())
        self.assertEqual(paths.declared_path_value(str(target), field="path", model_asset=True), str(target))
        for name, call, arguments, keywords in (
                ("resolve_declared_path", paths.resolve_declared_path, (str(target),), {}),
                ("read_text_file", paths.read_text_file, (str(target),), {}),
                ("resolve_user_path", paths.resolve_user_path, (str(target),), {"require_file": True}),
                ("declared_path_value", paths.declared_path_value, (str(target),), {"field": "path"})):
            with self.subTest(call=name):
                self.assertEqual(self.refused(call, *arguments, **keywords)["roots"], PROJECT_ROOTS)
        fields = self.refused(paths.resolve_declared_path, str(self.outside / "request.json"), model_asset=True)
        self.assertEqual(fields["roots"], [*PROJECT_ROOTS, "DEVMODELS1", "DEVMODELS2"])

    def test_path_outside_every_root_answers_the_denial_naming_the_roots(self):
        target = self.outside / "request.json"
        fields = self.refused(paths.read_text_file, str(target))
        self.assertEqual(fields["roots"], PROJECT_ROOTS)
        self.assertEqual(fields["path"], target.resolve().relative_to(paths.TOOL_ROOT).as_posix())
        self.refused(paths.resolve_user_path, str(target), require_file=True)

    def test_a_missing_model_asset_names_the_model_root_variables_searched(self):
        with self.assertRaises(KaizenDenied) as denied:
            model_roots.resolve_model_asset("missing.gguf")
        self.assertEqual((denied.exception.code, denied.exception.fields["searched"]),
                         ("DENIED_MODEL_ASSET_NOT_FOUND", ["DEVMODELS1", "DEVMODELS2"]))

    def test_tool_root_stands_in_without_devroot(self):
        with mock.patch.dict(os.environ, {"DEVROOT": ""}):
            self.assertEqual(paths.declared_roots(), (paths.TOOL_ROOT, self.source, self.data))
            resolved = paths.resolve_user_path("README.md", require_file=True)
            self.assertEqual(resolved, (paths.TOOL_ROOT / "README.md").resolve())

    def test_declared_path_value_checks_and_hands_the_value_back(self):
        value = str(self.devroot / "request.json")
        self.assertEqual(paths.declared_path_value(value, field="path"), value)
        self.assertIsNone(paths.declared_path_value(None, field="path"))
        with self.assertRaises(KaizenDenied) as denied:
            paths.declared_path_value(str(self.outside / "request.json"), field="store_root")
        self.assertEqual(denied.exception.fields["field"], "store_root")


class SelectionRootChecks(unittest.TestCase):
    """The roots this process selected, the staleness check, folders made on first use, and a child process importing
    the package in an uninitialized project over scratch roots."""

    def test_the_roots_are_the_selections_with_record_anchors_in_the_data_root(self):
        selection = project_selection.SELECTION
        self.assertEqual((paths.TOOL_ROOT, paths.SOURCE_ROOT, paths.DATA_ROOT),
                         (selection.tool_root, selection.source_root, selection.data_root))
        tool, data = paths.TOOL_ROOT, paths.DATA_ROOT
        self.assertEqual(paths.DB_ROOT, tool / "db")
        self.assertEqual(paths.DB_PATH, data / "db" / "kaizen.db")
        for anchor, name in ((paths.BACKUP_ROOT, "backups"), (paths.VECTORS_ROOT, "vectors")):
            self.assertEqual(anchor, data / "db" / name)
        self.assertEqual(paths.WORK_ROOT, data / "work")
        self.assertEqual(paths.GENERATED_ROOT, data / "generation")
        self.assertEqual(paths.USER_ROOT, data / "user")
        self.assertEqual(paths.REPORT_ROOT, data / "user" / "reports")
        self.assertEqual(paths.RUNTIME_ROOT, tool / "runtime")
        self.assertEqual(paths.PROJECT_RUNTIME_ROOT, data / "runtime")
        self.assertEqual(paths.YT_TRANSCRIPTS_ROOT, data / "generation" / "transcriptor" / "YT_transcripts")
        self.assertEqual(paths.FLEET_DB_PATH, tool / "db" / "fleet.db")
        self.assertEqual(paths.NODE_IDENTITY_PATH, tool / "db" / "node_identity.json")
        if data == tool:
            self.assertEqual(paths.ensure_data_dirs(), [])

    def test_kaizen_naming_another_folder_after_the_import_is_refused(self):
        other = fixture_base(self, "stale-")
        with mock.patch.dict(os.environ, {"KAIZEN": str(other)}), self.assertRaises(RuntimeError):
            paths.assert_selection_not_stale()
        for text in (str(paths.TOOL_ROOT), ""):
            with self.subTest(kaizen=text), mock.patch.dict(os.environ, {"KAIZEN": text}):
                paths.assert_selection_not_stale()

    def test_a_folder_made_on_first_use_must_lie_in_the_data_root(self):
        base = fixture_base(self, "data-folder-")
        data, elsewhere = base / "Kaizen_app", base / "elsewhere"
        data.mkdir()
        with mock.patch.object(paths, "DATA_ROOT", data):
            self.assertEqual(paths.ensure_data_folder(data / "runtime" / "funnels"), data / "runtime" / "funnels")
            with self.assertRaises(ValueError):
                paths.ensure_data_folder(elsewhere / "runtime")
        self.assertEqual(listing(base), ["Kaizen_app", "Kaizen_app/runtime", "Kaizen_app/runtime/funnels"])

    def test_importing_the_package_in_an_uninitialized_project_makes_no_folder(self):
        """The module the gui leaf starts, imported in a code folder no pointer names, whose Kaizen folder would be
        Kaizen_app: its import chain, paths included, makes nothing under the scratch roots."""
        roots = ScratchRoots(fixture_base(self, "import-"))
        code = roots.code_folder("app", git=False)
        before = listing(roots.base)
        done = subprocess.run(
            [sys.executable, "-B", "-m", "kaizen_components.database_explorer.explorer_commands", "--help"],
            cwd=str(code), env=paths.child_environment(roots.environment(PYTHONPATH=None)), capture_output=True,
            text=True, encoding="utf-8", stdin=subprocess.DEVNULL, creationflags=FLAGS, timeout=120)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(listing(roots.base), before)


class DevrootConsumerChecks(unittest.TestCase):
    """The model catalog, the skill stores, the ComfyUI home, the code audit and code vector DEVROOT and the local
    runtime pointer root, with DEVROOT, DEVSKILLS, KAIZEN_SKILLS_ROOT, KAIZEN_COMFYUI_HOME,
    KAIZEN_LOCAL_RUNTIME_DEVROOT and every model root undeclared until a case declares one; every declared folder,
    and a tool root standing in for $KAIZEN, lies in the run's fixture root, since the real tool root holds the
    fixture root."""

    CLEARED = ("DEVROOT", "DEVSKILLS", "KAIZEN_SKILLS_ROOT", "KAIZEN_COMFYUI_HOME", "KAIZEN_LOCAL_RUNTIME_DEVROOT")

    def setUp(self):
        self.base = fixture_base(self, "devroot-consumers-")
        self.devroot, self.skills, self.models, self.outside, self.tool = (
            self.base / name for name in ("dev", "skills", "models", "elsewhere", "tool"))
        for folder in (self.devroot, self.skills, self.models, self.outside, self.tool):
            folder.mkdir()
        environment = {name: value for name, value in os.environ.items()
                       if name not in self.CLEARED and not name.startswith("DEVMODELS")}
        for patcher in (mock.patch.dict(os.environ, environment, clear=True),
                        mock.patch.object(skill_dispatch, "TOOL_ROOT", self.tool),
                        mock.patch.object(paths, "TOOL_ROOT", self.tool)):
            patcher.start()
            self.addCleanup(patcher.stop)

    def store(self, store_root: str | None = None) -> Path:
        return skill_dispatch._skill_store_root(SimpleNamespace(store_root=store_root))

    def refusal(self, code: str, call, *arguments, exit_code: int = 2) -> dict:
        """The fields of the typed denial a call answers, which name no fixture path."""
        with self.assertRaises(KaizenDenied) as denied:
            call(*arguments)
        self.assertEqual((denied.exception.code, denied.exception.exit_code), (code, exit_code))
        for value in denied.exception.fields.values():
            for spelling in (str(self.base), self.base.as_posix()):
                self.assertNotIn(spelling, str(value))
        return denied.exception.fields

    def denied(self, code: str, store_root: str | None = None) -> dict:
        return self.refusal(code, self.store, store_root)

    def test_the_model_catalog_reads_ollama_only_from_devroot_and_the_model_roots_without_it(self):
        """With DEVROOT undeclared no folder stands in for it: there is no Ollama catalog, while the GGUF catalog of a
        declared model root is read and every target keeps a catalog identity; declared, DEVROOT holds the Ollama one."""
        (self.models / "tiny.gguf").write_bytes(b"GGUF")
        os.environ["DEVMODELS1"] = str(self.models)
        self.assertIsNone(model_catalog.resolve_devroot())
        with mock.patch.object(model_catalog, "_ollama_models", return_value=[]) as ollama:
            undeclared = model_catalog.discover_target_descriptors(checked_at=CHECKED_AT)
            ollama.assert_not_called()
            os.environ["DEVROOT"] = str(self.devroot)
            self.assertEqual(model_catalog.resolve_devroot(), self.devroot)
            declared = model_catalog.discover_target_descriptors(checked_at=CHECKED_AT)
            ollama.assert_called_once_with(self.devroot, CHECKED_AT)
        self.assertEqual(undeclared["ollama"]["models"], [])
        for catalogs in (undeclared, declared):
            self.assertEqual([model["id"] for model in catalogs["llama-cpp"]["models"]], ["tiny.gguf"])
            for descriptor in catalogs.values():
                self.assertRegex(descriptor["provenance"]["catalog_root_hash"], "^[0-9a-f]{64}$")
        self.assertNotEqual(undeclared["transformers"]["provenance"]["catalog_root_hash"],
                            declared["transformers"]["provenance"]["catalog_root_hash"])

    def test_no_folder_stands_in_for_an_undeclared_devroot_as_the_skill_store(self):
        fields = self.denied("DENIED_DEVROOT_UNDECLARED")
        self.assertEqual(sorted(fields), ["required_action"])
        os.environ["DEVROOT"] = str(self.devroot)
        self.assertEqual(self.store(), self.devroot / "SKILLS")

    def test_a_named_skill_store_lies_inside_devskills_devroot_or_kaizen(self):
        """store_root, then KAIZEN_SKILLS_ROOT, then DEVSKILLS names the store, which must lie inside $DEVSKILLS,
        $DEVROOT or $KAIZEN, or it is refused naming the field and those variables."""
        self.assertEqual(self.denied("DENIED_SKILL_STORE_OUTSIDE_ROOTS", str(self.outside))["field"], "store_root")
        os.environ["DEVROOT"] = str(self.devroot)
        self.assertEqual(self.store(str(self.devroot / "library")), self.devroot / "library")
        self.assertEqual((self.store(str(self.tool / "library")), self.store("library")), (self.tool / "library",) * 2)
        fields = self.denied("DENIED_SKILL_STORE_OUTSIDE_ROOTS", str(self.outside))
        self.assertEqual((fields["field"], fields["roots"]), ("store_root", ["DEVSKILLS", "DEVROOT", "KAIZEN"]))
        os.environ["KAIZEN_SKILLS_ROOT"] = str(self.outside)
        self.assertEqual(self.denied("DENIED_SKILL_STORE_OUTSIDE_ROOTS")["field"], "KAIZEN_SKILLS_ROOT")
        os.environ["DEVSKILLS"] = str(self.outside)
        self.assertEqual(self.store(), self.outside)
        del os.environ["KAIZEN_SKILLS_ROOT"]
        os.environ["DEVSKILLS"] = str(self.skills)
        self.assertEqual((self.store(), self.store(str(self.skills / "nested"))), (self.skills, self.skills / "nested"))
        self.assertEqual(listing(self.base), ["dev", "elsewhere", "models", "skills", "tool"])

    def test_the_skill_context_store_follows_the_skill_store_rule_and_must_exist(self):
        """manage skills reconcile resolves its store by the same rule, then refuses a store folder that is missing."""
        def store(store_root: str | None = None) -> Path:
            return inventory._store_root(SimpleNamespace(store_root=store_root))

        self.assertEqual(sorted(self.refusal("DENIED_DEVROOT_UNDECLARED", store)), ["required_action"])
        self.assertEqual(self.refusal("DENIED_SKILL_STORE_OUTSIDE_ROOTS", store, str(self.outside))["field"], "store_root")
        os.environ["DEVROOT"] = str(self.devroot)
        self.refusal("DENIED_SKILL_STORE_NOT_FOUND", store, exit_code=1)
        (self.devroot / "SKILLS").mkdir()
        os.environ["DEVSKILLS"] = str(self.skills)
        self.assertEqual((store(str(self.devroot / "SKILLS")), store()), (self.devroot / "SKILLS", self.skills))

    def test_the_comfyui_home_is_devroot_comfyui_or_an_override_inside_devroot_or_kaizen(self):
        """No folder stands in for an undeclared DEVROOT as the ComfyUI home, and KAIZEN_COMFYUI_HOME must lie inside
        $DEVROOT or $KAIZEN."""
        with mock.patch.object(comfy_runtime, "TOOL_ROOT", self.tool):
            self.assertEqual(sorted(self.refusal("DENIED_DEVROOT_UNDECLARED", comfy_runtime._runtime_home)),
                             ["required_action"])
            os.environ["KAIZEN_COMFYUI_HOME"] = str(self.tool / "ComfyUI")
            self.assertEqual(comfy_runtime._runtime_home(), self.tool / "ComfyUI")
            os.environ["DEVROOT"] = str(self.devroot)
            os.environ["KAIZEN_COMFYUI_HOME"] = str(self.outside)
            fields = self.refusal("DENIED_RUNTIME_HOME_OUTSIDE_ROOTS", comfy_runtime._runtime_home)
            self.assertEqual((fields["field"], fields["roots"]), ("KAIZEN_COMFYUI_HOME", ["DEVROOT", "KAIZEN"]))
            del os.environ["KAIZEN_COMFYUI_HOME"]
            self.assertEqual(comfy_runtime._runtime_home(), self.devroot / "ComfyUI")

    def test_the_code_audit_devroot_is_devroot_or_a_dev_root_inside_it(self):
        """A dev_root alone authorizes nothing: with DEVROOT undeclared the audit's DEVROOT is refused, and with it
        declared a dev_root outside it is refused, each with the module's AuditError and no path."""
        (self.devroot / "python").mkdir()

        def refused(dev_root: str | None) -> str:
            with self.assertRaises(AuditError) as denied:
                code_audit_command._devroot(SimpleNamespace(dev_root=dev_root))
            self.assertEqual(denied.exception.code, AuditError.DEFAULT_CODE)
            for spelling in (str(self.base), self.base.as_posix()):
                self.assertNotIn(spelling, str(denied.exception) + denied.exception.required_action)
            return f"{denied.exception}: {denied.exception.required_action}"

        for dev_root in (None, str(self.devroot)):
            self.assertRegex(refused(dev_root), "^DEVROOT is undeclared: declare DEVROOT")
        os.environ["DEVROOT"] = str(self.devroot)
        self.assertRegex(refused(str(self.outside)), r"^dev_root lies outside DEVROOT: .*inside \$DEVROOT")
        audited = [code_audit_command._devroot(SimpleNamespace(dev_root=value))
                   for value in (None, str(self.devroot / "python"))]
        self.assertEqual(audited, [self.devroot, self.devroot / "python"])

    def test_an_incomplete_code_audit_keeps_the_required_action_of_the_denial_beneath_it(self):
        """The audit answers DENIED_CODE_AUDIT_INCOMPLETE with the failure's message and marks its run with it. The
        required_action is that of a KaizenDenied the failure was raised from, or an AuditError's own declared action
        such as declaring DEVROOT; any other failure keeps the generic action. The run store is patched, so nothing is
        written."""
        generic = "correct the reported audit boundary or runtime failure and rerun `verify audit lint` with no path"
        arguments = SimpleNamespace(dev_root=None, path=None, audit_target=None, exclude=None, relocate=None)

        def incomplete(failure: Exception | None) -> tuple[dict, list]:
            marks = []
            with mock.patch.object(code_audit_command, "begin_run", return_value="run"), \
                    mock.patch.object(code_audit_command, "mark_incomplete", side_effect=lambda *call: marks.append(call)), \
                    mock.patch.object(code_audit_command, "load_audit_limits", side_effect=failure), \
                    self.assertRaises(KaizenDenied) as denied:
                code_audit_command._run_audit(arguments)
            self.assertEqual((denied.exception.code, denied.exception.exit_code), ("DENIED_CODE_AUDIT_INCOMPLETE", 2))
            self.assertEqual(sorted(denied.exception.fields), ["message", "required_action"])
            return denied.exception.fields, marks

        fields, marks = incomplete(None)
        self.assertEqual((fields["message"], marks), ("DEVROOT is undeclared", []))
        self.assertEqual(fields["required_action"],
                         "declare DEVROOT, the folder holding the shared Python environment and model servers, then rerun")
        os.environ["DEVROOT"] = str(self.devroot)
        beneath = RuntimeError("limits unreadable")
        beneath.__cause__ = KaizenDenied("DENIED_EXAMPLE", {"required_action": "repair the example"}, exit_code=2)
        for failure, action in ((beneath, "repair the example"),
                                (AuditError("limits unreadable", required_action="repair the limits"), "repair the limits"),
                                (RuntimeError("limits unreadable"), generic),
                                (AuditError("limits unreadable"), generic)):
            with self.subTest(failure=type(failure).__name__, action=action):
                fields, marks = incomplete(failure)
                self.assertEqual(fields, {"message": "limits unreadable", "required_action": action})
                self.assertEqual(marks, [("run", "DENIED_CODE_AUDIT_INCOMPLETE", "limits unreadable")])

    def test_the_code_vector_devroot_is_devroot_or_a_dev_root_inside_it(self):
        """A dev_root alone authorizes nothing: with DEVROOT undeclared the code vector DEVROOT is refused, and with it
        declared a dev_root outside it is refused, each as DENIED_CODE_VECTOR_DEVROOT naming no path."""
        (self.devroot / "python").mkdir()

        def devroot(dev_root: str | None = None) -> Path:
            return vector_commands._devroot(SimpleNamespace(dev_root=dev_root))

        for dev_root in (None, str(self.devroot)):
            fields = self.refusal("DENIED_CODE_VECTOR_DEVROOT", devroot, dev_root)
            self.assertEqual(sorted(fields), ["required_action"])
            self.assertIn("declare DEVROOT", fields["required_action"])
        os.environ["DEVROOT"] = str(self.devroot)
        fields = self.refusal("DENIED_CODE_VECTOR_DEVROOT", devroot, str(self.outside))
        self.assertEqual((fields["field"], fields["roots"]), ("dev_root", ["DEVROOT"]))
        self.assertEqual((devroot(), devroot(str(self.devroot / "python"))), (self.devroot, self.devroot / "python"))

    def test_the_local_runtime_pointer_root_is_devroot_or_an_override_inside_devroot_or_kaizen(self):
        """No folder stands in for an undeclared DEVROOT as the pointer root, and a KAIZEN_LOCAL_RUNTIME_DEVROOT outside
        $DEVROOT and $KAIZEN gives no root either."""
        with mock.patch.object(paths, "TOOL_ROOT", self.tool):
            self.assertIsNone(local_runtime_pointer.resolve_devroot())
            os.environ["KAIZEN_LOCAL_RUNTIME_DEVROOT"] = str(self.outside)
            self.assertIsNone(local_runtime_pointer.resolve_devroot())
            os.environ["KAIZEN_LOCAL_RUNTIME_DEVROOT"] = str(self.tool)
            self.assertEqual(local_runtime_pointer.resolve_devroot(), self.tool)
            os.environ["DEVROOT"] = str(self.devroot)
            os.environ["KAIZEN_LOCAL_RUNTIME_DEVROOT"] = str(self.outside)
            self.assertIsNone(local_runtime_pointer.resolve_devroot())
            del os.environ["KAIZEN_LOCAL_RUNTIME_DEVROOT"]
            self.assertEqual(local_runtime_pointer.resolve_devroot(), self.devroot)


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


class SourceRootChecks(unittest.TestCase):
    """The selected code folder and Kaizen folder in the declared roots, the stored form and its readers. DEVROOT, the
    tool root, the code folder, which lies outside DEVROOT, and the Kaizen folder are folders in the run's fixture root;
    the folder that holds the code folder stands for another volume through other_volume."""

    def setUp(self):
        base = fixture_base(self, "source-root-")
        self.devroot, self.tool, self.away = base / "dev", base / "dev" / "tool", base / "away"
        self.source, self.data = self.away / "app", self.devroot / "PROJECTS" / "Kaizen_app"
        for folder in (self.tool, self.source, self.data):
            folder.mkdir(parents=True)
        environment = {name: value for name, value in os.environ.items() if not name.startswith("DEVMODELS")}
        environment["DEVROOT"] = str(self.devroot)
        for patcher in (mock.patch.dict(os.environ, environment, clear=True),
                        mock.patch.multiple(paths, TOOL_ROOT=self.tool, SOURCE_ROOT=self.source, DATA_ROOT=self.data)):
            patcher.start()
            self.addCleanup(patcher.stop)

    def refused(self, code: str, call, *arguments, **keywords) -> None:
        with self.assertRaises(KaizenDenied) as denied:
            call(*arguments, **keywords)
        self.assertEqual(denied.exception.code, code)

    def test_the_code_folder_and_the_kaizen_folder_follow_devroot_and_each_root_is_listed_once(self):
        self.assertEqual(paths.declared_roots(), (self.devroot, self.source, self.data))
        with mock.patch.multiple(paths, SOURCE_ROOT=self.tool, DATA_ROOT=self.tool):
            self.assertEqual(paths.declared_roots(), (self.devroot, self.tool))
        with mock.patch.object(paths, "SOURCE_ROOT", self.devroot):
            self.assertEqual(paths.declared_roots(), (self.devroot, self.data))

    def test_a_code_folder_outside_devroot_is_stored_below_its_variable_and_reads_back_inside_it(self):
        target = self.source / "docs" / "notes.md"
        stored = paths.stored_path(target)
        self.assertEqual(stored, "$SOURCE_ROOT/docs/notes.md")
        self.assertEqual(paths.resolve_user_path(stored, require_file=False), target)
        for outside in ("../../away/beside/notes.md", "../../away", str(self.away / "beside" / "notes.md")):
            with self.subTest(outside=Path(outside).name):
                self.refused("DENIED_PATH_OUTSIDE_ROOTS", paths.resolve_user_path, outside, require_file=False)

    def test_a_path_on_another_volume_is_stored_below_the_code_folder_and_reads_back_inside_it(self):
        inside = self.source / "docs" / "notes.md"
        with mock.patch.object(os.path, "relpath", other_volume(self.away)):
            self.assertEqual(paths.stored_path(inside), "$SOURCE_ROOT/docs/notes.md")
            self.assertEqual(paths.stored_path(self.source), "$SOURCE_ROOT")
            self.assertEqual(paths.resolve_user_path("$SOURCE_ROOT/docs/notes.md", require_file=False), inside)
            self.assertEqual(paths.resolve_user_path("$SOURCE_ROOT", require_file=False), self.source)
            for outside in (self.away / "beside" / "notes.md", self.away):
                with self.subTest(outside=outside.name):
                    self.refused("DENIED_PATH_OUTSIDE_ROOTS", paths.stored_path, outside)
                    self.assertEqual(paths.shown_path(outside), outside.name)
                    self.refused("DENIED_PATH_OUTSIDE_ROOTS", paths.resolve_user_path, str(outside), require_file=False)
            self.refused("DENIED_PATH_OUTSIDE_ROOTS", paths.resolve_user_path, "$SOURCE_ROOT/../beside/notes.md",
                         require_file=False)

    def test_every_variable_form_is_written_for_the_most_specific_folder_and_reads_back(self):
        """$KAIZEN plain, then $SOURCE_ROOT, $DATA_ROOT, $DEVSKILLS, $DEVMODELS<n> and $DEVROOT, the deepest folder that
        holds the path winning, and each form reads back to the file it was written for."""
        skills, models = self.devroot / "SKILLS", self.devroot / "models"
        for folder in (skills, models):
            folder.mkdir()
        with mock.patch.dict(os.environ, {"DEVSKILLS": str(skills), "DEVMODELS1": str(models)}):
            self.assertEqual([variable for _root, variable in paths.named_folders()],
                             ["KAIZEN", "SOURCE_ROOT", "DATA_ROOT", "DEVSKILLS", "DEVMODELS1", "DEVROOT"])
            cases = {
                self.tool / "docs" / "notes.md": "docs/notes.md",
                self.tool: ".",
                self.source / "docs" / "notes.md": "$SOURCE_ROOT/docs/notes.md",
                self.data / "db" / "kaizen.db": "$DATA_ROOT/db/kaizen.db",
                self.data: "$DATA_ROOT",
                skills / "ableton-live" / "SKILL.md": "$DEVSKILLS/ableton-live/SKILL.md",
                models / "models--a--b" / "snapshots" / "x" / "w.bin": "$DEVMODELS1/models--a--b/snapshots/x/w.bin",
                self.devroot / "other" / "notes.md": "$DEVROOT/other/notes.md",
            }
            for target, form in cases.items():
                with self.subTest(form=form):
                    self.assertEqual(paths.stored_path(target), form)
                    self.assertEqual(paths.shown_path(target), form)
                    self.assertEqual(paths.resolve_user_path(form, require_file=False), target)
            self.assertEqual(paths.resolve_user_path("$KAIZEN/docs/notes.md", require_file=False),
                             self.tool / "docs" / "notes.md")
            for outside in ("$DEVSKILLS/../other/notes.md", "$DEVMODELS1/../other/notes.md", "$ELSEWHERE/notes.md"):
                with self.subTest(outside=outside):
                    self.refused("DENIED_PATH_OUTSIDE_ROOTS", paths.resolve_user_path, outside, require_file=False)

    def test_every_reader_of_a_stored_path_reads_a_code_folder_path_back(self):
        """The artifact reader of delegation reviews, the citation of LEARNED evidence, and the blocker subject check
        read $SOURCE_ROOT/<path> back to the file and its bytes."""
        notes = self.source / "docs" / "notes.md"
        notes.parent.mkdir()
        notes.write_text("# Notes\n", encoding="utf-8", newline="\n")
        stored, digest = "$SOURCE_ROOT/docs/notes.md", file_sha256(notes)
        # A citation reads its path limits from the tool root's configuration.toml.
        (self.tool / "configuration.toml").write_bytes(CONFIGURATION.read_bytes())
        conn = sqlite3.connect(":memory:")
        self.addCleanup(conn.close)
        conn.execute("CREATE TABLE artifacts (id TEXT PRIMARY KEY, created_at TEXT, task_id TEXT, kind TEXT, path TEXT, "
                     "sha256 TEXT, bytes INTEGER, summary TEXT, body TEXT, content_hash TEXT)")
        sealed = utc_text_hash({"id": "art_notes", "path": stored, "sha256": digest, "body": ""})
        conn.execute("INSERT INTO artifacts (id, kind, path, sha256, body, content_hash) VALUES (?, ?, ?, ?, ?, ?)",
                     ("art_notes", "evidence", stored, digest, "", sealed))
        with mock.patch.object(os.path, "relpath", other_volume(self.away)):
            self.assertEqual(delegation_review.artifact_findings(conn, [{"artifact_id": "art_notes"}]), [])
            self.assertEqual(glld_evidence.resolve_evidence(conn, glld_evidence.citations([stored]))[0],
                             [{"artifact_id": "art_notes", "sha256": digest}])
            self.assertEqual(blocker_evaluation_evidence.checked_subjects([{"path": stored, "sha256": digest}]),
                             [{"path": stored, "sha256": digest}])

    def test_a_refusal_outside_the_tool_root_shows_the_name_and_names_each_root_by_its_variable(self):
        target = str(self.away / "beside" / "notes.md")
        for devroot, roots in ((str(self.devroot), PROJECT_ROOTS), ("", ["KAIZEN", "SOURCE_ROOT", "DATA_ROOT"])):
            with self.subTest(devroot=bool(devroot)), mock.patch.dict(os.environ, {"DEVROOT": devroot}):
                with self.assertRaises(KaizenDenied) as denied:
                    paths.resolve_declared_path(target)
                fields = denied.exception.fields
                self.assertEqual((denied.exception.code, fields["path"], fields["roots"]),
                                 ("DENIED_PATH_OUTSIDE_ROOTS", "notes.md", roots))


class SourcePathChecks(unittest.TestCase):
    """A refused transcript source shows its path as every denial does: tool-root-relative inside the tool root, else
    by name. The provider homes are folders in the run's fixture root, which lies inside the tool root."""

    def setUp(self):
        base = fixture_base(self, "source-paths-")
        self.claude, codex = base / "claude", base / "codex"
        (self.claude / "projects").mkdir(parents=True)
        codex.mkdir()
        environment = mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": str(self.claude), "CODEX_HOME": str(codex)})
        environment.start()
        self.addCleanup(environment.stop)

    def shown(self, raw_path: str) -> str:
        with self.assertRaises(KaizenDenied) as denied:
            source_paths.resolve_source_path("claude", raw_path)
        self.assertEqual(denied.exception.code, "DENIED_PATH_OUTSIDE_ROOTS")
        return denied.exception.fields["path"]

    def test_a_refused_source_is_shown_below_the_tool_root_or_by_name(self):
        settings = self.claude / "settings.jsonl"
        self.assertEqual(
            (self.shown(""), self.shown("notes/session.jsonl"), self.shown(str(settings))),
            ("", "session.jsonl", settings.relative_to(paths.TOOL_ROOT).as_posix()))


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core",
    "subjects": [
        "kaizen_components.denials",
        "kaizen_components.paths",
        "kaizen_components.delegation_review",
        "kaizen_components.glld_evidence",
        "kaizen_components.blocker_evaluation_evidence",
        "kaizen_components.model_catalog",
        "kaizen_components.manage.skill_dispatch",
        "kaizen_components.skill_context_management.inventory",
        "kaizen_components.comfy_runtime",
        "kaizen_components.verify.code_audit.command",
        "kaizen_components.manage.vector_commands",
        "kaizen_components.orchestration.local_runtime_pointer",
        "kaizen_components.model_roots",
        "kaizen_components.session_import.source_paths",
    ],
    "effect": "subprocess",
}


if __name__ == "__main__":
    unittest.main()
