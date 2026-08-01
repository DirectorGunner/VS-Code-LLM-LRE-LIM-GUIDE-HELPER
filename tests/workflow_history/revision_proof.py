"""Static test mixins for workflow_history."""

from __future__ import annotations

from tests._workflow_history_support import (
    AI_WORK,
    EXTERNAL_WORKFLOW_PROJECTION_SCHEMA,
    KaizenDenied,
    PINNED_CLAUDE_SDK_VERSION,
    Path,
    WorkflowJournal,
    agent_event_add,
    discover_external_workflow_events,
    hashlib,
    json,
    scan_external_claude_transcripts,
    tempfile,
    uuid,
)
class WorkflowJournalTestPart3:

    def test_revision_route_proof_rereads_exact_revision_and_journal_hash_lineage(self):
        """Save/Edit proofs bind prior/result revision identities and reject injected or tampered events."""

        launched, original, callback, original_input = self._workflow_launch("return 1", "tool-proof-revision")
        save_input = {**original_input, "script": "return 2"}
        save_revision, save_digest = self._workflow_revision(original, callback, save_input, "proof-save-revision")
        save = self.journal.record_revision_lineage(
            session_id="session-1",
            agent_run_id="run-1",
            workflow_id=launched["workflow_id"],
            source_model_io_id=original,
            source_revision_id=save_revision,
            revision_input_sha256=save_digest,
            revision_route="save",
        )
        save_arguments = {
            "session_id": "session-1",
            "agent_run_id": "run-1",
            "workflow_id": launched["workflow_id"],
            "source_model_io_id": original,
            "source_revision_id": save_revision,
            "revision_input_sha256": save_digest,
            "revision_route": "save",
            "lineage_event_id": save["event_id"],
            "expected_source_revision_id": None,
        }
        proof = self.journal.build_revision_route_proof(**save_arguments)
        self.assertIsNotNone(proof)
        assert proof is not None
        revision_event = self.conn.execute(
            "SELECT created_event_id,payload_sha256 FROM model_io_entries WHERE id = ?",
            (save_revision,),
        ).fetchone()
        self.assertEqual(proof["probe_id"], save["event_id"])
        self.assertEqual(proof["lineage_event_id"], save["event_id"])
        self.assertEqual(proof["lineage_event_sequence_no"], save["sequence_no"])
        self.assertEqual(proof["source_revision_id"], save_revision)
        self.assertEqual(proof["source_revision_event_id"], revision_event[0])
        self.assertEqual(proof["source_revision_payload_sha256"], revision_event[1])
        self.assertEqual(proof["revision_input_sha256"], save_digest)
        self.assertNotIn("expected_source_revision_id", proof)
        self.assertIsNone(self.journal.build_revision_route_proof(
            **{**save_arguments, "lineage_event_id": launched["event_id"]},
        ))

        save_event_hash = self.conn.execute(
            "SELECT content_hash FROM agent_events WHERE id = ?",
            (save["event_id"],),
        ).fetchone()[0]
        self.conn.execute("UPDATE agent_events SET content_hash = ? WHERE id = ?", ("f" * 64, save["event_id"]))
        self.assertIsNone(self.journal.build_revision_route_proof(**save_arguments))
        self.conn.execute("UPDATE agent_events SET content_hash = ? WHERE id = ?", (save_event_hash, save["event_id"]))
        revision_event_hash = self.conn.execute(
            "SELECT content_hash FROM agent_events WHERE id = ?",
            (revision_event[0],),
        ).fetchone()[0]
        self.conn.execute("UPDATE agent_events SET content_hash = ? WHERE id = ?", ("e" * 64, revision_event[0]))
        self.assertIsNone(self.journal.build_revision_route_proof(**save_arguments))
        self.conn.execute("UPDATE agent_events SET content_hash = ? WHERE id = ?", (revision_event_hash, revision_event[0]))
        self.conn.commit()

        edit_input = {**save_input, "script": "return 3"}
        edit_revision, edit_digest = self._workflow_revision(original, callback, edit_input, "proof-edit-revision")
        edit = self.journal.record_revision_lineage(
            session_id="session-1",
            agent_run_id="run-1",
            workflow_id=launched["workflow_id"],
            source_model_io_id=original,
            source_revision_id=edit_revision,
            revision_input_sha256=edit_digest,
            revision_route="edit",
        )
        edit_arguments = {
            "session_id": "session-1",
            "agent_run_id": "run-1",
            "workflow_id": launched["workflow_id"],
            "source_model_io_id": original,
            "source_revision_id": edit_revision,
            "revision_input_sha256": edit_digest,
            "revision_route": "edit",
            "lineage_event_id": edit["event_id"],
            "expected_source_revision_id": save_revision,
        }
        edit_proof = self.journal.build_revision_route_proof(**edit_arguments)
        self.assertIsNotNone(edit_proof)
        assert edit_proof is not None
        self.assertEqual(edit_proof["expected_source_revision_id"], save_revision)
        self.assertEqual(edit_proof["source_revision_id"], edit_revision)
        self.assertIsNone(self.journal.build_revision_route_proof(
            **{**edit_arguments, "expected_source_revision_id": "wrong-prior-revision"},
        ))

    def test_revision_lineage_rejects_wrong_nonrecorded_malformed_digest_foreign_and_stale_sources(self):
        """Only one fresh exact same-run revision of the selected Workflow callback can append lineage."""

        launched, original, callback, workflow_input = self._workflow_launch("return 1", "tool-strict")
        other, other_original, other_callback, other_input = self._workflow_launch("return 2", "tool-other")
        revision, digest = self._workflow_revision(original, callback, workflow_input, "revision-strict")
        with self.assertRaises(KaizenDenied) as mismatch:
            self.journal.record_revision_lineage(
                session_id="session-1", agent_run_id="run-1", workflow_id=launched["workflow_id"],
                source_model_io_id=original, source_revision_id=revision,
                revision_input_sha256="0" * 64, revision_route="edit",
            )
        self.assertEqual(mismatch.exception.code, "DENIED_WORKFLOW_REVISION_LINEAGE")
        with self.assertRaises(KaizenDenied) as nonrecorded:
            self.journal.record_revision_lineage(
                session_id="session-1", agent_run_id="run-1", workflow_id=launched["workflow_id"],
                source_model_io_id=original, source_revision_id=original,
                revision_input_sha256=digest, revision_route="edit",
            )
        self.assertEqual(nonrecorded.exception.code, "DENIED_WORKFLOW_REVISION_LINEAGE")
        other_revision, other_digest = self._workflow_revision(
            other_original, other_callback, other_input, "revision-other",
        )
        with self.assertRaises(KaizenDenied) as wrong_original:
            self.journal.record_revision_lineage(
                session_id="session-1", agent_run_id="run-1", workflow_id=launched["workflow_id"],
                source_model_io_id=original, source_revision_id=other_revision,
                revision_input_sha256=other_digest, revision_route="edit",
            )
        self.assertEqual(wrong_original.exception.code, "DENIED_WORKFLOW_REVISION_LINEAGE")
        with self.assertRaises(KaizenDenied) as cross_workflow:
            self.journal.record_revision_lineage(
                session_id="session-1", agent_run_id="run-1", workflow_id=launched["workflow_id"],
                source_model_io_id=other_original, source_revision_id=other_revision,
                revision_input_sha256=other_digest, revision_route="edit",
            )
        self.assertEqual(cross_workflow.exception.code, "DENIED_WORKFLOW_REVISION_LINEAGE")

        malformed = self.store.record_revision(
            session_id="session-1", agent_run_id="run-1", source_event_id="revision-malformed",
            payload=b"{}", revises_model_io_id=original,
        )["model_io_id"]
        with self.assertRaises(KaizenDenied) as malformed_denial:
            self.journal.record_revision_lineage(
                session_id="session-1", agent_run_id="run-1", workflow_id=launched["workflow_id"],
                source_model_io_id=original, source_revision_id=malformed,
                revision_input_sha256=digest, revision_route="edit",
            )
        self.assertEqual(malformed_denial.exception.code, "DENIED_WORKFLOW_REVISION_LINEAGE")

        foreign_callback = {
            "callback": "canUseTool", "tool_name": "Workflow", "tool_input": workflow_input,
            "options": {"toolUseID": "tool-foreign"},
        }
        foreign_original = self.store.commit_inbound(
            session_id="session-2", agent_run_id="run-2", source_event_id="callback-foreign",
            boundary_kind="callback_input",
            payload=json.dumps(foreign_callback, sort_keys=True, separators=(",", ":")).encode(),
        )["model_io_id"]
        foreign_envelope = {
            "edited_payload": foreign_callback, "reason": "foreign", "revises_model_io_id": foreign_original,
        }
        foreign_revision = self.store.record_revision(
            session_id="session-2", agent_run_id="run-2", source_event_id="revision-foreign",
            payload=json.dumps(foreign_envelope, sort_keys=True, separators=(",", ":")).encode(),
            revises_model_io_id=foreign_original,
        )["model_io_id"]
        with self.assertRaises(KaizenDenied) as foreign:
            self.journal.record_revision_lineage(
                session_id="session-1", agent_run_id="run-1", workflow_id=launched["workflow_id"],
                source_model_io_id=original, source_revision_id=foreign_revision,
                revision_input_sha256=digest, revision_route="edit",
            )
        self.assertEqual(foreign.exception.code, "DENIED_WORKFLOW_REVISION_LINEAGE")

        stale_revision, stale_digest = self._workflow_revision(original, callback, workflow_input, "revision-stale")
        latest_input = {"script": "return 3", "args": {"cache": "preserve"}}
        latest_revision, latest_digest = self._workflow_revision(original, callback, latest_input, "revision-latest")
        self.journal.record_revision_lineage(
            session_id="session-1", agent_run_id="run-1", workflow_id=launched["workflow_id"],
            source_model_io_id=original, source_revision_id=latest_revision,
            revision_input_sha256=latest_digest, revision_route="save",
        )
        with self.assertRaises(KaizenDenied) as stale:
            self.journal.record_revision_lineage(
                session_id="session-1", agent_run_id="run-1", workflow_id=launched["workflow_id"],
                source_model_io_id=original, source_revision_id=stale_revision,
                revision_input_sha256=stale_digest, revision_route="save",
            )
        self.assertEqual(stale.exception.code, "DENIED_WORKFLOW_REVISION_LINEAGE")

    def test_fold_freezes_first_terminal_state_against_late_progress(self):
        """Later nonterminal provider evidence cannot regress a completed durable workflow."""

        created = self._launch("callback-terminal", "tool-terminal")
        workflow_id = created["workflow_id"]
        self._sdk_update(
            workflow_id,
            "output-terminal",
            "workflow_output",
            "launching",
            tool_use_id="tool-terminal",
            provider_task_id="task-terminal",
            provider_run_id="provider-run-terminal",
        )
        self._sdk_update(
            workflow_id,
            "started-terminal",
            "task_started",
            "running",
            provider_task_id="task-terminal",
            provider_run_id="provider-run-terminal",
        )
        terminal = self._sdk_update(
            workflow_id,
            "notification-terminal",
            "task_notification",
            "completed",
            provider_task_id="task-terminal",
            provider_run_id="provider-run-terminal",
        )
        self._sdk_update(
            workflow_id,
            "late-progress-terminal",
            "task_progress",
            "running",
            provider_task_id="task-terminal",
            provider_run_id="provider-run-terminal",
        )
        page = self.journal.page(session_id="session-1", agent_run_id="run-1")
        self.assertEqual(len(page["workflows"]), 1)
        row = page["workflows"][0]
        self.assertEqual(row["state"], "completed")
        self.assertEqual(row["source_kind"], "task_notification")
        self.assertEqual(row["sequence_no"], terminal["sequence_no"])
        self.assertEqual(row["controls"], {})
        self.assertEqual(row["control_confidence"], "lost")
        self.assertNotIn("last_authoritative_state", row)

    def test_nonterminal_history_is_control_lost_and_pages_by_folded_sequence(self):
        """Historical nonterminals retain last authoritative state as evidence but expose no callable controls."""

        created = [self._launch(f"callback-page-{index}", f"tool-page-{index}") for index in range(3)]
        first_page = self.journal.page(session_id="session-1", agent_run_id="run-1", limit=2)
        self.assertTrue(first_page["has_more"])
        self.assertEqual(len(first_page["workflows"]), 2)
        for row in first_page["workflows"]:
            self.assertEqual(row["state"], "control_lost")
            self.assertEqual(row["last_authoritative_state"], "launching")
            self.assertEqual(row["authority"], "owned")
            self.assertEqual(row["freshness"], "historical")
            self.assertEqual(row["controls"], {})
        second_page = self.journal.page(
            session_id="session-1",
            agent_run_id="run-1",
            after_sequence=first_page["next_after_sequence"],
            limit=2,
        )
        self.assertFalse(second_page["has_more"])
        self.assertEqual([row["workflow_id"] for row in first_page["workflows"] + second_page["workflows"]], [
            item["workflow_id"] for item in created
        ])

    def test_committed_stop_is_durable_but_historical_control_remains_false(self):
        """A committed control_result records Stop acceptance without granting a restarted reader control authority."""

        created = self._launch("callback-stop", "tool-stop")
        workflow_id = created["workflow_id"]
        self._sdk_update(
            workflow_id,
            "output-stop",
            "workflow_output",
            "launching",
            tool_use_id="tool-stop",
            provider_task_id="task-stop",
        )
        control_result = self._inbound("control-result-stop", "control_result")
        accepted = self.journal.record(
            session_id="session-1",
            agent_run_id="run-1",
            source_model_io_id=control_result,
            source_kind="stop_accepted",
            state="stopping",
            workflow_id=workflow_id,
            provider_task_id="task-stop",
            stop_state="accepted",
        )
        row = self.journal.page(session_id="session-1", agent_run_id="run-1")["workflows"][0]
        self.assertEqual(row["state"], "control_lost")
        self.assertEqual(row["last_authoritative_state"], "stopping")
        self.assertEqual(row["stop_state"], "accepted")
        self.assertEqual(row["source_model_io_id"], control_result)
        self.assertEqual(row["sequence_no"], accepted["sequence_no"])
        self.assertEqual(row["controls"], {})

    def test_fold_detects_provider_task_collision_and_scope_mismatch(self):
        """Durable corruption is denied rather than synthesized into ambiguous authority."""

        left = self._launch("callback-collision-left", "tool-collision-left")
        right = self._launch("callback-collision-right", "tool-collision-right")
        self._sdk_update(
            left["workflow_id"],
            "output-collision-left",
            "workflow_output",
            "launching",
            tool_use_id="tool-collision-left",
            provider_task_id="task-collision",
        )
        self._sdk_update(
            right["workflow_id"],
            "output-collision-right",
            "workflow_output",
            "launching",
            tool_use_id="tool-collision-right",
            provider_task_id="task-collision",
        )
        with self.assertRaises(KaizenDenied) as collision:
            self.journal.page(session_id="session-1", agent_run_id="run-1")
        self.assertEqual(collision.exception.code, "DENIED_WORKFLOW_HISTORY_CORRUPT")
        with self.assertRaises(KaizenDenied) as scope:
            self.journal.page(session_id="session-2", agent_run_id="run-1")
        self.assertEqual(scope.exception.code, "DENIED_WORKFLOW_SCOPE_MISMATCH")

    def test_external_rescan_restart_and_terminal_freeze_reuse_one_random_uuid(self):
        """Rescan, restart, and stale post-terminal snapshots retain one observational identity and no controls."""

        with tempfile.TemporaryDirectory(prefix="workflow-history-external-", dir=AI_WORK) as temporary:
            root = Path(temporary).resolve()
            transcript = root / "66666666-6666-4666-8666-666666666666.jsonl"
            events = [
                {"type": "system", "subtype": "task_started", "task_id": "external-history", "description": "private start"},
                {"type": "system", "subtype": "task_progress", "task_id": "external-history", "summary": "private progress"},
                {"type": "system", "subtype": "task_progress", "task_id": "external-history", "summary": "private progress"},
                {"type": "system", "subtype": "task_notification", "task_id": "external-history", "status": "completed", "summary": "private done"},
                {"type": "system", "subtype": "task_started", "task_id": "external-history", "description": "private late"},
            ]
            transcript.write_text("".join(json.dumps(item) + "\n" for item in events), encoding="utf-8")
            observed = discover_external_workflow_events(
                scan_external_claude_transcripts(root, sdk_version=PINNED_CLAUDE_SDK_VERSION)
            )[0]
            first = self.journal.record_external(session_id="session-1", agent_run_id="run-1", observation=observed)
            replay = self.journal.record_external(session_id="session-1", agent_run_id="run-1", observation=observed)
        self.assertEqual(replay["workflow_id"], first["workflow_id"])
        self.assertTrue(replay["deduplicated"])
        self.assertEqual(
            self.conn.execute(
                "SELECT COUNT(*) FROM agent_events WHERE source_event_id LIKE 'workflow_external_projection:v1:%'"
            ).fetchone()[0],
            2,
        )
        self.assertNotIn("private", " ".join(
            row[0] for row in self.conn.execute(
                "SELECT body FROM agent_events WHERE source_event_id LIKE 'workflow_external_projection:v1:%'"
            ).fetchall()
        ))

        stale = dict(observed)
        stale.update({"state": "running", "last_event_kind": "task_started", "event_count": observed["event_count"] + 1})
        stale["snapshot_sha256"] = hashlib.sha256(
            json.dumps(
                {key: value for key, value in stale.items() if key != "snapshot_sha256"},
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
            ).encode("utf-8")
        ).hexdigest()
        self.journal.record_external(session_id="session-1", agent_run_id="run-1", observation=stale)
        restarted = WorkflowJournal(
            event_writer=agent_event_add,
            read_retry=lambda operation: operation(self.conn),
            ensure_schema=lambda: None,
            uuid_factory=uuid.uuid4,
        )
        row = restarted.page(session_id="session-1", agent_run_id="run-1")["workflows"][0]
        self.assertEqual(row["schema"], EXTERNAL_WORKFLOW_PROJECTION_SCHEMA)
        self.assertEqual(row["workflow_id"], first["workflow_id"])
        self.assertEqual(row["state"], "completed")
        self.assertEqual(row["authority"], "observational")
        self.assertEqual(row["control_confidence"], "none")
        self.assertEqual(row["controls"], {})
        self.conn.execute(
            "UPDATE agent_events SET body = body || ' ' WHERE source_event_id GLOB 'workflow_external_projection:v1:snapshot:*'"
        )
        self.conn.commit()
        with self.assertRaises(KaizenDenied) as corrupt:
            restarted.page(session_id="session-1", agent_run_id="run-1")
        self.assertEqual(corrupt.exception.code, "DENIED_WORKFLOW_HISTORY_CORRUPT")
