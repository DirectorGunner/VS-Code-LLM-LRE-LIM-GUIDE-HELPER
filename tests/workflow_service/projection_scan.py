"""Static test mixins for workflow_service."""

from __future__ import annotations

from tests._fixture_isolation import make_link
from tests.workflow_service.support import (
    AI_WORK,
    PINNED_CLAUDE_SDK_VERSION,
    Path,
    WorkflowProjection,
    WorkflowServiceError,
    discover_external_workflow_events,
    json,
    mock,
    scan_external_claude_transcripts,
    tempfile,
    workflow_module,
)
class WorkflowProjectionTestPart1:
    def setUp(self) -> None:
        self.projection = WorkflowProjection()
        self.launch = self.projection.apply(
            {"kind": "launching", "tool_use_id": "tool-1", "source_model_io_id": "mi-source-1",
             "input_sha256": "a" * 64, "input_bytes": 16, "source_kind": "named",
             "workflow_name": "Build"},
            session_id="as-owned", agent_run_id="ar-owned", turn_id="ct-owned",
        )

    def bind_task(self) -> dict:
        return self.projection.apply(
            {"kind": "workflow_output", "tool_use_id": "tool-1", "task_id": "task-1",
             "run_id": "provider-run-1", "workflow_name": "Build",
             "source_model_io_id": "mi-output-1"},
            session_id="ignored", agent_run_id="ignored",
        )

    def test_occurrence_identity_and_source_lineage_are_stable_on_replay(self) -> None:
        replay = self.projection.apply(
            {"kind": "launching", "tool_use_id": "tool-1", "source_model_io_id": "mi-other",
             "input_sha256": "b" * 64, "input_bytes": 22, "source_kind": "named"},
            session_id="as-other", agent_run_id="ar-other", turn_id="ct-other",
        )
        self.assertEqual(replay["workflow_id"], self.launch["workflow_id"])
        self.assertEqual(replay["source_model_io_id"], "mi-source-1")
        self.assertEqual(replay["agent_run_id"], "ar-owned")
        self.assertNotIn("input", replay)

    def test_durable_launch_uuid_remap_updates_all_provider_indexes(self) -> None:
        persisted = "6a2eec65-79a4-4abf-9e32-5cba5a0b8fe5"
        remapped = self.projection.remap_workflow(self.launch["workflow_id"], persisted)
        self.assertEqual(remapped["workflow_id"], persisted)
        bound = self.bind_task()
        self.assertEqual(bound["workflow_id"], persisted)
        self.assertEqual(self.projection.snapshot()[0]["workflow_id"], persisted)

    def test_stop_is_idempotent_and_terminal_race_wins(self) -> None:
        self.bind_task()
        first = self.projection.request_stop(self.launch["workflow_id"], session_id="as-owned")
        self.assertTrue(first["invoke"])
        progress = self.projection.apply(
            {"kind": "task_updated", "task_id": "task-1", "patch": {"status": "running"},
             "source_model_io_id": "mi-update-1"},
            session_id="ignored", agent_run_id="ignored",
        )
        self.assertEqual(progress["state"], "stopping")
        repeat = self.projection.request_stop(self.launch["workflow_id"], session_id="as-owned")
        self.assertFalse(repeat["invoke"])
        self.assertTrue(repeat["idempotent"])
        terminal = self.projection.apply(
            {"kind": "task_notification", "task_id": "task-1", "status": "completed",
             "summary_sha256": "c" * 64, "summary_bytes": 4,
             "source_model_io_id": "mi-terminal-1"},
            session_id="ignored", agent_run_id="ignored",
        )
        self.assertEqual(terminal["state"], "completed")
        after = self.projection.request_stop(self.launch["workflow_id"], session_id="as-owned")
        self.assertFalse(after["invoke"])
        self.assertTrue(after["terminal"])

    def test_stop_failure_marks_control_lost_before_idempotence_and_retains_result_lineage(self) -> None:
        self.bind_task()
        self.projection.request_stop(self.launch["workflow_id"], session_id="as-owned")
        committed = self.projection.record_stop_result(
            self.launch["workflow_id"], session_id="as-owned", source_model_io_id="mi-stop-result-1",
        )
        self.assertEqual(committed["stop_control_model_io_id"], "mi-stop-result-1")
        uncertain = self.projection.stop_failed(self.launch["workflow_id"], session_id="as-owned")
        self.assertEqual(uncertain["state"], "control_lost")
        self.assertTrue(uncertain["stop_uncertain"])
        with self.assertRaises(WorkflowServiceError) as raised:
            self.projection.request_stop(self.launch["workflow_id"], session_id="as-owned")
        self.assertEqual(raised.exception.code, "DENIED_WORKFLOW_CONTROL_LOST")

    def test_launch_rejects_full_input_projection(self) -> None:
        with self.assertRaises(WorkflowServiceError) as raised:
            WorkflowProjection().apply(
                {"kind": "launching", "tool_use_id": "tool-private", "source_model_io_id": "mi-private",
                 "input_sha256": "d" * 64, "input_bytes": 10, "source_kind": "inline_script",
                 "input": {"script": "private"}},
                session_id="as-private", agent_run_id="ar-private",
            )
        self.assertEqual(raised.exception.field, "input")

    def test_disconnect_marks_control_lost_once(self) -> None:
        self.bind_task()
        changed = self.projection.disconnect()
        self.assertEqual(len(changed), 1)
        self.assertEqual(changed[0]["state"], "control_lost")
        self.assertEqual(self.projection.disconnect(), [])
        with self.assertRaises(WorkflowServiceError) as raised:
            self.projection.request_stop(self.launch["workflow_id"], session_id="as-owned")
        self.assertEqual(raised.exception.code, "DENIED_WORKFLOW_CONTROL_LOST")

    def test_late_event_after_terminal_is_ignored_without_rewriting_terminal_lineage(self) -> None:
        self.bind_task()
        terminal = self.projection.apply(
            {"kind": "task_notification", "task_id": "task-1", "status": "completed", "source_model_io_id": "mi-terminal"},
            session_id="ignored", agent_run_id="ignored",
        )
        late = self.projection.apply(
            {"kind": "task_progress", "task_id": "task-1", "summary_sha256": "e" * 64, "summary_bytes": 4,
             "source_model_io_id": "mi-late"},
            session_id="ignored", agent_run_id="ignored",
        )
        self.assertTrue(late["_projection_ignored"])
        self.assertEqual(late["last_event_model_io_id"], terminal["last_event_model_io_id"])
        self.assertNotIn("_projection_ignored", self.projection.snapshot()[0])

class ExternalWorkflowScanTestPart1:
    def test_redirected_root_is_rejected_before_enumeration(self) -> None:
        with tempfile.TemporaryDirectory(prefix="workflow-root-link-", dir=AI_WORK) as temporary:
            parent = Path(temporary).resolve()
            target = parent / "target"
            target.mkdir()
            redirected = parent / "redirected"
            if not make_link(redirected, target):
                self.skipTest("this platform cannot create a directory link without privilege")
            with self.assertRaises(WorkflowServiceError) as raised:
                scan_external_claude_transcripts(redirected, sdk_version=PINNED_CLAUDE_SDK_VERSION)
        self.assertEqual(raised.exception.code, "DENIED_EXTERNAL_SCAN_ROOT")

    def test_scan_is_version_bounded_read_only_and_reports_partial_files(self) -> None:
        with tempfile.TemporaryDirectory(prefix="workflow-scan-", dir=AI_WORK) as temporary:
            root = Path(temporary).resolve()
            valid = root / "11111111-1111-4111-8111-111111111111.jsonl"
            valid.write_text(json.dumps({
                "type": "system", "subtype": "task_started", "task_id": "external-task",
                "description": "private external description",
            }) + "\n", encoding="utf-8")
            (root / "22222222-2222-4222-8222-222222222222.jsonl").write_text(json.dumps({"type": "assistant"}), encoding="utf-8")
            blocked = root / "credentials"
            blocked.mkdir()
            (blocked / "secret.jsonl").write_text(json.dumps({"type": "system"}) + "\n", encoding="utf-8")
            scan = scan_external_claude_transcripts(root, sdk_version=PINNED_CLAUDE_SDK_VERSION)
        self.assertEqual([item["relative_path"] for item in scan["observations"]], ["11111111-1111-4111-8111-111111111111.jsonl"])
        self.assertEqual(scan["errors"], [{
            "relative_path": "22222222-2222-4222-8222-222222222222.jsonl", "code": "DENIED_EXTERNAL_SCAN_PARTIAL",
        }])
        discovered = discover_external_workflow_events(scan)
        self.assertEqual(discovered[0]["authority"], "observational")
        self.assertEqual(discovered[0]["control_confidence"], "none")
        self.assertEqual(discovered[0]["provider_task_id"], "external-task")
        self.assertEqual(discovered[0]["controls"], {})
        self.assertNotIn("event", discovered[0])
        encoded = json.dumps(scan, ensure_ascii=False)
        self.assertNotIn("private external description", encoded)
        self.assertNotIn(str(root), encoded)
        self.assertNotIn("entries", scan["observations"][0])
        self.assertLess(len(encoded.encode("utf-8")), 1_048_576)

    def test_scan_caps_aggregate_bytes_even_when_an_earlier_file_is_corrupt(self) -> None:
        with tempfile.TemporaryDirectory(prefix="workflow-aggregate-", dir=AI_WORK) as temporary:
            root = Path(temporary).resolve()
            (root / "11111111-1111-4111-8111-111111111111.jsonl").write_text("not json", encoding="utf-8")
            (root / "22222222-2222-4222-8222-222222222222.jsonl").write_text(json.dumps({
                "type": "system", "subtype": "task_started", "task_id": "task-b",
            }) + "\n", encoding="utf-8")
            with mock.patch.object(workflow_module, "MAX_EXTERNAL_TOTAL_BYTES", 32):
                scan = scan_external_claude_transcripts(root, sdk_version=PINNED_CLAUDE_SDK_VERSION)
        self.assertEqual(scan["errors"][-1]["code"], "DENIED_EXTERNAL_SCAN_LIMIT")
        self.assertLessEqual(scan["scanned_bytes"], 32)

    def test_corrupt_and_per_file_oversize_transcripts_fail_closed(self) -> None:
        with tempfile.TemporaryDirectory(prefix="workflow-corrupt-", dir=AI_WORK) as temporary:
            root = Path(temporary).resolve()
            corrupt = root / "99999999-9999-4999-8999-999999999999.jsonl"
            corrupt.write_text("not-json\n", encoding="utf-8")
            scan = scan_external_claude_transcripts(root, sdk_version=PINNED_CLAUDE_SDK_VERSION)
        self.assertEqual(scan["errors"], [{
            "relative_path": corrupt.name,
            "code": "DENIED_EXTERNAL_SCAN_CORRUPT",
        }])

        with tempfile.TemporaryDirectory(prefix="workflow-oversize-", dir=AI_WORK) as temporary:
            root = Path(temporary).resolve()
            oversized = root / "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa.jsonl"
            oversized.write_text(json.dumps({"type": "system", "subtype": "task_started", "task_id": "large"}) + "\n", encoding="utf-8")
            with mock.patch.object(workflow_module, "_open_external_file") as opened:
                scan = scan_external_claude_transcripts(
                    root,
                    sdk_version=PINNED_CLAUDE_SDK_VERSION,
                    max_file_bytes=16,
                )
        opened.assert_not_called()
        self.assertEqual(scan["errors"][0]["code"], "DENIED_EXTERNAL_SCAN_LIMIT")

    def test_discovery_folds_duplicates_and_freezes_first_terminal(self) -> None:
        with tempfile.TemporaryDirectory(prefix="workflow-fold-", dir=AI_WORK) as temporary:
            root = Path(temporary).resolve()
            events = [
                {"type": "system", "subtype": "task_started", "task_id": "task-fold", "description": "start"},
                {"type": "system", "subtype": "task_progress", "task_id": "task-fold", "summary": "working"},
                {"type": "system", "subtype": "task_progress", "task_id": "task-fold", "summary": "working"},
                {"type": "system", "subtype": "task_notification", "task_id": "task-fold", "status": "completed", "summary": "done"},
                {"type": "system", "subtype": "task_started", "task_id": "task-fold", "description": "late"},
            ]
            transcript = root / "33333333-3333-4333-8333-333333333333.jsonl"
            transcript.write_text("".join(json.dumps(item) + "\n" for item in events), encoding="utf-8")
            first = discover_external_workflow_events(
                scan_external_claude_transcripts(root, sdk_version=PINNED_CLAUDE_SDK_VERSION)
            )
            second = discover_external_workflow_events(
                scan_external_claude_transcripts(root, sdk_version=PINNED_CLAUDE_SDK_VERSION)
            )
        self.assertEqual(first, second)
        self.assertEqual(len(first), 1)
        self.assertEqual(first[0]["state"], "completed")
        self.assertEqual(first[0]["last_event_kind"], "task_notification")
        self.assertEqual(first[0]["event_count"], 4)
        self.assertNotIn("start", json.dumps(first))
        self.assertNotIn("working", json.dumps(first))
        self.assertNotIn("done", json.dumps(first))

    def test_non_transcript_credential_filenames_are_never_opened(self) -> None:
        with tempfile.TemporaryDirectory(prefix="workflow-private-", dir=AI_WORK) as temporary:
            root = Path(temporary).resolve()
            payload = json.dumps({"type": "system", "subtype": "task_started", "task_id": "credential-task"}) + "\n"
            (root / "credentials.json").write_text(payload, encoding="utf-8")
            (root / ".credentials.jsonl").write_text(payload, encoding="utf-8")
            (root / "settings.json").write_text(payload, encoding="utf-8")
            blocked = root / ".credentials"
            blocked.mkdir()
            (blocked / "88888888-8888-4888-8888-888888888888.jsonl").write_text(payload, encoding="utf-8")
            with mock.patch.object(workflow_module, "_open_external_file") as opened:
                scan = scan_external_claude_transcripts(root, sdk_version=PINNED_CLAUDE_SDK_VERSION)
        opened.assert_not_called()
        self.assertEqual(scan["observations"], [])

    def test_growth_and_path_swap_fail_before_unbounded_read(self) -> None:
        payload = json.dumps({"type": "system", "subtype": "task_started", "task_id": "race-task"}) + "\n"
        real_open = workflow_module._open_external_file
        with tempfile.TemporaryDirectory(prefix="workflow-growth-", dir=AI_WORK) as temporary:
            root = Path(temporary).resolve()
            transcript = root / "44444444-4444-4444-8444-444444444444.jsonl"
            transcript.write_text(payload, encoding="utf-8")

            def grow(path, expected):
                path.write_text(payload + payload, encoding="utf-8")
                return real_open(path, expected)

            with mock.patch.object(workflow_module, "_open_external_file", side_effect=grow):
                growth = scan_external_claude_transcripts(root, sdk_version=PINNED_CLAUDE_SDK_VERSION)
        self.assertEqual(growth["errors"][0]["code"], "DENIED_EXTERNAL_SCAN_CONCURRENT_WRITE")

        with tempfile.TemporaryDirectory(prefix="workflow-swap-", dir=AI_WORK) as temporary:
            root = Path(temporary).resolve()
            transcript = root / "55555555-5555-4555-8555-555555555555.jsonl"
            replacement = root / "replacement.tmp"
            transcript.write_text(payload, encoding="utf-8")
            replacement.write_text(payload.replace("race-task", "replacement-task"), encoding="utf-8")

            def swap(path, expected):
                replacement.replace(path)
                return real_open(path, expected)

            with mock.patch.object(workflow_module, "_open_external_file", side_effect=swap):
                try:
                    swapped = scan_external_claude_transcripts(root, sdk_version=PINNED_CLAUDE_SDK_VERSION)
                    swap_code = swapped["errors"][0]["code"]
                except WorkflowServiceError as error:
                    swap_code = error.code
        self.assertEqual(swap_code, "DENIED_EXTERNAL_SCAN_CONCURRENT_WRITE")

    def test_wrong_sdk_version_fails_before_scan(self) -> None:
        with tempfile.TemporaryDirectory(prefix="workflow-version-", dir=AI_WORK) as temporary:
            with self.assertRaises(WorkflowServiceError) as raised:
                scan_external_claude_transcripts(Path(temporary).resolve(), sdk_version="0.3.208")
        self.assertEqual(raised.exception.code, "DENIED_WORKFLOW_VERSION_UNSUPPORTED")
