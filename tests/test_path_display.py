"""Path-bearing denials keep their repair information without exposing absolute roots."""

from __future__ import annotations

import base64
import json
import os
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from kaizen_components import artifact_records, comfy_runtime, composer_profile_support, configuration_settings
from kaizen_components import db, intake_source_parser, model_roots, paths, test_data_store, workspace_allocation
from kaizen_components.comfyui_workflows import workflow_run
from kaizen_components.composer_profile_persistence import state_and_bundles
from kaizen_components.denials import KaizenDenied
from kaizen_components.doctrine import publication_archive
from kaizen_components.message_display import capture
from kaizen_components.graph.knowledge import build, project
from kaizen_components.manage import engine_service, vector_commands
from kaizen_components.orchestration.supervision.continuation_resume import SupervisorContinuationResumePart
from kaizen_components.orchestration.supervision.session_profile import SupervisorSessionProfilePart
from kaizen_components.reprose_engine.campaign import configuration
from kaizen_components.test_data_contract import AllocationReconciliationRequired


class PathDisplayTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(dir=os.environ["KAIZEN_TEST_FIXTURE_ROOT"], prefix="path-display-")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.source = self.root / "source"
        self.data = self.root / "PROJECTS" / "Kaizen_source"
        self.source.mkdir()
        self.data.mkdir(parents=True)

    def clean(self, payload):
        rendered = json.dumps(payload)
        self.assertNotIn(str(self.root).replace(chr(92), chr(92) * 2), rendered)
        self.assertNotIn(self.root.as_posix(), rendered)
        return payload

    def denied(self, call, *args, **kwargs):
        with self.assertRaises(KaizenDenied) as caught:
            call(*args, **kwargs)
        return self.clean(caught.exception.fields)

    def test_file_denials_cover_missing_and_invalid_encoding(self):
        missing = self.source / "missing.txt"
        for call in (paths.read_text_file, paths.resolve_user_path):
            with self.subTest(call=call.__name__):
                self.assertEqual(self.denied(call, str(missing))["path"], paths.shown_path(missing))
        binary = self.source / "invalid.txt"
        binary.write_bytes(bytes([255]))
        self.assertEqual(self.denied(paths.read_text_file, str(binary))["path"], paths.shown_path(binary))

    def test_model_root_denials_keep_the_variable_and_relative_location(self):
        for target in (self.root / "missing-models", self.root / "file-models"):
            if target.name == "file-models":
                target.write_bytes(b"file")
            with self.subTest(target=target.name):
                value = self.denied(model_roots._validated, "DEVMODELS9", 9, str(target))
                self.assertEqual((value["variable"], value["path"]), ("DEVMODELS9", paths.shown_path(target)))

    def test_publication_checksum_denial_identifies_the_target_before_staging(self):
        target = self.root / "rule.md"
        output = {"path": target.name, "content": base64.b64encode(b"text").decode(), "after_sha256": "0" * 64}
        value = self.denied(publication_archive.staged_file, self.root, "fixture", 0, output)
        self.assertEqual(value["path"], paths.shown_path(target))
        self.assertFalse(target.exists())

    def test_intake_io_denial_identifies_the_failed_asset(self):
        target = self.source / "frames.json"
        failure = FileNotFoundError(2, "missing", str(target))
        with patch.object(intake_source_parser, "_load", side_effect=failure):
            value = self.denied(intake_source_parser.load_package, str(self.source / "transcript.txt"))
        self.assertEqual(value["path"], paths.shown_path(target))
        self.assertEqual(value["error_type"], "FileNotFoundError")

    def test_session_workspace_denials_preserve_attestation(self):
        supervisor = SimpleNamespace(workspace_root=self.source, repo_root=self.data)
        validate = SupervisorSessionProfilePart._validate_session_workspace_root
        for raw, code in ((None, "REQUIRED"), ("relative", "INVALID"), (str(self.data), "MISMATCH")):
            with self.subTest(raw=raw):
                value = validate(supervisor, raw)
                self.assertEqual(value["code"], "DENIED_WORKSPACE_ROOT_" + code)
                self.assertEqual(value["workspace_root"], paths.shown_path(self.source))
                self.assertNotIn(str(self.root), str(value))
        self.assertIsNone(validate(supervisor, str(self.source)))

    def test_pre_snapshot_resume_denial_does_not_launch_a_provider(self):
        supervisor = SimpleNamespace(workspace_root=self.source, repo_root=self.data,
                                     _driven_lock=threading.RLock(), _driven={})
        row = ("kaizen_controlled", "ended", None, None, "none", "plan", "", "", "", "codex")
        with patch.object(db, "fetch_one", return_value=row):
            value = SupervisorContinuationResumePart._resume_driven_conversation(supervisor, "fixture", "continue")
        self.assertEqual(value["code"], "DENIED_WORKSPACE_ROOT_UNATTESTED")
        self.assertEqual(value["workspace_root"], paths.shown_path(self.source))

    def test_graph_lock_denial_retains_a_resolvable_shown_location(self):
        staging = self.data / "staging"
        staging.mkdir()
        authority, lock = build.acquire_lock(staging)
        try:
            value = self.denied(build.acquire_lock, staging)
        finally:
            build.release_lock(authority, lock)
        self.assertEqual(value["staging"], project.named(staging))

    def test_engine_creation_denies_missing_or_file_input_before_writing(self):
        leaf = SimpleNamespace(family="manage", area="engines", verb="reprose")
        for target in (self.source / "missing", self.source / "file"):
            if target.name == "file":
                target.write_bytes(b"file")
            value = self.denied(engine_service._engine_create, leaf,
                                {"--create_campaign": "path_display_fixture", "--input_dir": str(target)})
            self.assertIn(paths.shown_path(target), value["message"])
        self.assertEqual(list(self.data.iterdir()), [])

    def test_campaign_missing_directory_has_no_absolute_error_filename(self):
        target = self.source / "missing"
        with self.assertRaises(configuration.PipelineError) as caught:
            configuration._existing_directory(target, label="source")
        self.assertIn(configuration.shown_location(target), str(caught.exception))
        self.assertNotIn(str(self.root), str(caught.exception))

    def test_cited_file_names_a_missing_file_by_its_shown_path(self):
        target = self.source / "artifact.txt"
        value = self.denied(artifact_records.cited_file, str(target), field="evidence_paths")
        self.assertEqual(value["path"], paths.shown_path(target))

    def test_runtime_answers_and_denial_show_the_runtime_folders(self):
        home = self.root / "ComfyUI"
        missing = self.clean(comfy_runtime._missing_denial(home).fields)
        self.assertEqual(missing["runtime_home"], paths.shown_path(home))
        with patch.dict(os.environ, {"COMFYUI_VENV": ""}), patch.object(comfy_runtime, "_runtime_home", return_value=home), \
                patch.object(comfy_runtime, "_read_pidfile", return_value=None), \
                patch.object(comfy_runtime, "_probe_if_reachable", return_value=None):
            status = self.clean(comfy_runtime.runtime_status({}))
        self.assertEqual((status["runtime_home"], status["venv_dir"]),
                         (paths.shown_path(home), paths.shown_path(home / ".venv")))

    def test_configuration_denials_name_the_source_by_its_shown_path(self):
        source = self.source / "configuration.toml"
        unreadable = self.clean(configuration_settings._unreadable(source, "reason", "action").fields)
        self.assertEqual(unreadable["source"], paths.shown_path(source))
        with patch.object(configuration_settings, "source_of", return_value=source):
            refused = self.clean(configuration_settings._refuse("cli.language_pack", 1, "a string", None).fields)
        self.assertEqual(refused["source"], paths.shown_path(source))

    def test_workflow_json_denial_names_the_file_by_its_shown_path(self):
        target = self.source / "workflow.json"
        target.write_text("{", encoding="utf-8")
        value = self.denied(workflow_run._load_workflow, {"path": str(target)})
        self.assertEqual(value["path"], paths.shown_path(target))

    def test_profile_bundle_denials_name_the_file_by_its_shown_path(self):
        destination = self.source / "absent" / "profiles.bundle"
        value = self.denied(composer_profile_support._atomic_write, destination, b"{}", allow_overwrite=False)
        self.assertEqual(value["path"], paths.shown_path(destination))
        existing = self.source / "profiles.bundle"
        existing.write_bytes(b"{}")
        value = self.denied(composer_profile_support._atomic_write, existing, b"{}", allow_overwrite=False)
        self.assertEqual(value["path"], paths.shown_path(existing))
        value = self.denied(state_and_bundles._decrypt_bundle, destination, b"passphrase")
        self.assertEqual(value["path"], paths.shown_path(destination))

    def test_vector_workspace_denials_keep_the_source_root_location_out(self):
        with patch.object(vector_commands, "SOURCE_ROOT", self.source / "missing"):
            self.assertTrue(self.denied(vector_commands._workspace)["message"])
        file = self.source / "file"
        file.write_bytes(b"file")
        with patch.object(vector_commands, "SOURCE_ROOT", file):
            value = self.denied(vector_commands._workspace)
        self.assertEqual(value["path"], paths.shown_path(file))

    def test_shown_paths_carry_the_variable_of_the_folder_that_holds_them_or_the_bare_name(self):
        tool = self.root / "tool"
        with patch.dict(os.environ, {"DEVROOT": str(self.root)}), \
                patch.multiple(paths, TOOL_ROOT=tool, SOURCE_ROOT=tool, DATA_ROOT=tool):
            shown = [paths.shown_path(path) for path in (tool / "docs" / "a.md", self.root / "sibling" / "b.md",
                                                         self.root.parent / "elsewhere" / "c.md", Path("d") / "e.md")]
        self.assertEqual(shown, ["docs/a.md", "$DEVROOT/sibling/b.md", "c.md", "e.md"])

    def test_a_captured_path_and_exception_show_their_paths_by_the_folder_that_holds_them(self):
        tool = self.root / "tool"
        missing = self.root / "sibling" / "missing.txt"
        with patch.dict(os.environ, {"DEVROOT": str(self.root)}), \
                patch.multiple(paths, TOOL_ROOT=tool, SOURCE_ROOT=tool, DATA_ROOT=tool):
            captured = capture(missing).canonical
            try:
                missing.read_bytes()
            except FileNotFoundError as error:
                shown = capture(error).canonical
                strerror = error.strerror
            text = capture(RuntimeError(f"cannot read {missing} or {self.root.parent / 'elsewhere' / 'c.md'}")).canonical
            relative = capture(ValueError("invalid relocation path: '../opaque' or './file'")).canonical
        self.assertEqual(captured, "$DEVROOT/sibling/missing.txt")
        self.assertEqual(shown, f"{strerror}: $DEVROOT/sibling/missing.txt")
        self.assertEqual(text, "cannot read $DEVROOT/sibling/missing.txt or c.md")
        self.assertEqual(relative, "invalid relocation path: '../opaque' or './file'")
        with patch.object(Path, "resolve", side_effect=OSError("unreachable")):
            self.assertEqual(paths.shown_path(paths.TOOL_ROOT / "work" / "unreachable"), "work/unreachable")

    def test_allocations_keep_the_real_folder_for_callers_and_show_it_in_reconciliation_details(self):
        run_id, subject = "202610020715_owner_test_work", "owner_test_work"
        folder, candidate = self.source / run_id, self.source / "candidate"
        conn = Mock()
        conn.execute.return_value.fetchall.return_value = []
        with patch.object(test_data_store, "_validate_work_root", return_value=self.source), \
                patch.object(test_data_store, "_work_relative", return_value="work/" + run_id):
            inspected = test_data_store._inspect_work_allocation(conn, work_root=self.source, run_id=run_id,
                                                                 subject=subject)
        self.assertEqual(inspected["path"], os.fspath(folder))
        allocated = SimpleNamespace(run_id=run_id, subject=subject, path=candidate)
        failed, committed = RuntimeError("write"), {"allocation_id": "allocation"}
        cases = (("write fails, inspection reads", failed, {"return_value": dict(inspected, state="absent")}, folder),
                 ("write fails, inspection fails", failed, {"side_effect": RuntimeError("read")}, candidate),
                 ("write commits, inspection differs", committed,
                  {"return_value": dict(inspected, state="committed_unmaterialized")}, folder),
                 ("write commits, inspection agrees", committed, {"return_value": dict(inspected, state="consistent")},
                  None))
        for name, written, read, shown in cases:
            with self.subTest(name), patch.object(test_data_store, "_validate_work_root"), \
                    patch.object(test_data_store, "_work_relative", return_value="work/candidate"), \
                    patch.object(workspace_allocation, "allocate_work_directory", return_value=allocated), \
                    patch.object(db, "write_tx", side_effect=[None, written]), \
                    patch.object(test_data_store, "inspect_work_allocation", **read):
                if shown is None:
                    answer = test_data_store.allocate_tracked_work_directory(work_root=self.source, subject=subject)
                    self.assertEqual(answer["path"], os.fspath(folder))
                    continue
                with self.assertRaises(AllocationReconciliationRequired) as caught:
                    test_data_store.allocate_tracked_work_directory(work_root=self.source, subject=subject)
                self.assertEqual(self.clean(caught.exception.details)["path"], paths.shown_path(shown))

KAIZEN_TEST_DECLARATIONS = {
    "lane": "core",
    "subjects": [
        'kaizen_components.artifact_records',
        'kaizen_components.comfy_runtime',
        'kaizen_components.comfyui_workflows.workflow_run',
        'kaizen_components.composer_profile_persistence.state_and_bundles',
        'kaizen_components.composer_profile_support',
        'kaizen_components.configuration_settings',
        'kaizen_components.manage.engine_service',
        'kaizen_components.manage.vector_commands',
        'kaizen_components.paths',
        'kaizen_components.test_data_store',
    ],
    "effect": "filesystem",
}
