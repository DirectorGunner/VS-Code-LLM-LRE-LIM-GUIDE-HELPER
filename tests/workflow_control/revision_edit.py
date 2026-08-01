"""Static test mixins for workflow_control."""

from __future__ import annotations

from tests._workflow_control_support import (
    PINNED_CLAUDE_SDK_VERSION,
    _bind_durable_revision_route_proof,
    _revision_route_proof,
    hashlib,
    json,
    mock,
    threading,
    workflow_input_sha256,
)
class WorkflowControlTestPart3:

    def test_revision_edits_exact_committed_can_use_tool_envelope(self) -> None:
        callback = {
            "callback": "canUseTool",
            "tool_name": "Workflow",
            "tool_input": {"script": "old", "scriptPath": "private", "args": {"cache": "keep"}},
            "options": {"toolUseID": "tool-1", "opaque": "keep"},
            "opaque": {"keep": True},
        }
        self.session.update_workflow({
            "workflow_id": "workflow-revise",
            "session_id": "session-1",
            "agent_run_id": "run-1",
            "tool_use_id": "tool-1",
            "source_model_io_id": "mio-1",
            "state": "running",
            "source": "kaizen",
        })

        class Store:
            def __init__(inner_self) -> None:
                inner_self.entries: dict[str, dict[str, object]] = {"mio-1": {
                    "id": "mio-1",
                    "session_id": "session-1",
                    "agent_run_id": "run-1",
                    "direction": "inbound",
                    "boundary_kind": "callback_input",
                    "delivery_state": "committed",
                    "payload": json.dumps(callback, separators=(",", ":")).encode(),
                }}

            def get(inner_self, model_io_id: str) -> dict[str, object] | None:
                return inner_self.entries.get(model_io_id)

        class History:
            captured: list[dict[str, object]] = []

            def __init__(inner_self, store: Store) -> None:
                inner_self.store = store

            def revise(inner_self, args: dict[str, object]) -> dict[str, object]:
                inner_self.captured.append(args)
                revision_id = f"revision-{len(inner_self.captured)}"
                payload = json.dumps({
                    "edited_payload": args["edited_payload"],
                    "reason": args["reason"],
                    "revises_model_io_id": args["revises_model_io_id"],
                }, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
                inner_self.store.entries[revision_id] = {
                    "id": revision_id,
                    "session_id": "session-1",
                    "agent_run_id": "run-1",
                    "source_event_id": args["correlation_id"],
                    "direction": "internal",
                    "boundary_kind": "revision",
                    "delivery_state": "recorded",
                    "payload": payload,
                    "payload_bytes": len(payload),
                    "payload_sha256": hashlib.sha256(payload).hexdigest(),
                }
                return {"status": "OK", "revision_id": revision_id}

        class Journal:
            captured: list[dict[str, object]] = []
            landed: dict[tuple[object, object], dict[str, object]] = {}
            proof_calls: list[dict[str, object]] = []

            def record_revision_lineage(self, **kwargs: object) -> dict[str, object]:
                self.captured.append(dict(kwargs))
                key = (kwargs["source_revision_id"], kwargs["revision_route"])
                if key not in self.landed:
                    self.landed[key] = {"status": "OK", "event_id": f"event-{len(self.landed) + 1}", "sequence_no": 41 + len(self.landed)}
                return dict(self.landed[key])

            def build_revision_route_proof(self, **kwargs: object) -> dict[str, object] | None:
                self.proof_calls.append(dict(kwargs))
                landed = next(
                    (item for item in self.landed.values() if item["event_id"] == kwargs["lineage_event_id"]),
                    None,
                )
                return _bind_durable_revision_route_proof(
                    _revision_route_proof(dict(kwargs), lineage_sequence_no=int(landed["sequence_no"])),
                ) if landed is not None else None

        store = Store()
        history = History(store)
        journal = Journal()
        self.supervisor._model_io_store = store
        self.supervisor._history_service = history
        self.supervisor._workflow_journal = journal
        proof_attempts = 0
        record_proof = self.adapter.record_workflow_route_probe

        def flaky_record_proof(route: str, proof: dict[str, object]) -> dict[str, object]:
            nonlocal proof_attempts
            proof_attempts += 1
            if proof_attempts == 1:
                raise RuntimeError("first proof recorder attempt failed")
            return record_proof(route, proof)

        self.adapter.record_workflow_route_probe = flaky_record_proof  # type: ignore[method-assign]
        revised = self.supervisor._handle_workflow_revise({
            "agent_run_id": "run-1",
            "workflow_id": "workflow-revise",
            "source": "new source",
            "reason": "reviewed",
            "revision_route": "save",
            "expected_source_revision_id": None,
        })
        self.assertEqual(revised["status"], "OK")
        self.assertEqual(len(history.captured), 1)
        edited = history.captured[0]["edited_payload"]
        self.assertEqual(edited["tool_input"], {"script": "new source", "args": {"cache": "keep"}})
        self.assertEqual(edited["options"], callback["options"])
        self.assertEqual(edited["opaque"], callback["opaque"])
        self.assertEqual(revised["workflow"]["source"], "kaizen")
        self.assertNotIn("input", revised["workflow"])
        self.assertEqual(revised["workflow"]["source_bytes"], len(b"new source"))
        self.assertEqual(revised["workflow"]["source_sha256"], hashlib.sha256(b"new source").hexdigest())
        self.assertEqual(
            revised["workflow"]["revision_input_sha256"],
            workflow_input_sha256({"script": "new source", "args": {"cache": "keep"}}),
        )
        self.assertEqual(journal.captured[0]["revision_route"], "save")
        self.assertEqual(revised["route_proof"], {"status": "DENIED", "code": "DENIED_WORKFLOW_ROUTE_UNPROVEN"})
        self.assertEqual(self.adapter.route_probes, {})
        retried = self.supervisor._handle_workflow_revise({
            "agent_run_id": "run-1",
            "workflow_id": "workflow-revise",
            "source": "new source",
            "reason": "reviewed",
            "revision_route": "save",
            "expected_source_revision_id": None,
        })
        self.assertTrue(retried["idempotent"])
        self.assertEqual(retried["revision_id"], "revision-1")
        self.assertEqual(len(history.captured), 1)
        self.assertEqual(len(journal.landed), 1)
        self.assertEqual(retried["route_proof"], {"status": "OK", "route": "save"})
        self.assertEqual(proof_attempts, 2)
        self.assertEqual(set(self.adapter.route_probes), {"save"})
        self.assertEqual(journal.proof_calls[-1]["source_revision_id"], "revision-1")
        self.assertEqual(journal.proof_calls[-1]["expected_source_revision_id"], None)
        self.assertEqual(self.adapter.route_probes["save"]["lineage_event_id"], "event-1")
        stale_save = self.supervisor._handle_workflow_revise({
            "agent_run_id": "run-1",
            "workflow_id": "workflow-revise",
            "source": "stale save",
            "reason": "stale",
            "revision_route": "save",
            "expected_source_revision_id": None,
        })
        self.assertEqual(stale_save["code"], "DENIED_WORKFLOW_REVISION_STALE")
        self.assertEqual(len(history.captured), 1)
        self.assertEqual(len(journal.captured), 2)
        edited_again = self.supervisor._handle_workflow_revise({
            "agent_run_id": "run-1",
            "workflow_id": "workflow-revise",
            "source": "newer source",
            "reason": "edited",
            "revision_route": "edit",
            "expected_source_revision_id": "revision-1",
        })
        self.assertEqual(edited_again["status"], "OK")
        self.assertEqual(journal.captured[2]["revision_route"], "edit")
        self.assertEqual(edited_again["route_proof"], {"status": "OK", "route": "edit"})
        self.assertEqual(set(self.adapter.route_probes), {"save", "edit"})
        stale_edit = self.supervisor._handle_workflow_revise({
            "agent_run_id": "run-1",
            "workflow_id": "workflow-revise",
            "source": "newer source",
            "reason": "edited",
            "revision_route": "edit",
            "expected_source_revision_id": "revision-other",
        })
        self.assertEqual(stale_edit["code"], "DENIED_WORKFLOW_REVISION_STALE")
        self.assertEqual(len(history.captured), 2)
        self.assertEqual(len(journal.captured), 3)
        first_digest = workflow_input_sha256({"script": "new source", "args": {"cache": "keep"}})
        request_digest = hashlib.sha256(f"save\x00mio-1\x00{first_digest}\x00reviewed".encode()).hexdigest()
        self.assertEqual(history.captured[0]["correlation_id"], f"workflow-revision:workflow-revise:{request_digest}")

    def test_revision_proof_never_records_missing_boolean_only_or_injected_evidence(self) -> None:
        arguments: dict[str, object] = {
            "session_id": "session-1",
            "agent_run_id": "run-1",
            "workflow_id": "workflow-proof",
            "source_model_io_id": "source-proof",
            "source_revision_id": "revision-proof",
            "revision_input_sha256": "a" * 64,
            "revision_route": "save",
            "lineage_event_id": "lineage-proof",
            "expected_source_revision_id": None,
        }
        boolean_only = {
            "status": "proven",
            "sdk_version": PINNED_CLAUDE_SDK_VERSION,
            "route": "save",
            "probe_id": "synthetic-proof",
            "exact_input_replayed": True,
            "no_unauthorized_effects": True,
            "immutable_revision_recorded": True,
            "revalidation_passed": True,
        }
        injected = _revision_route_proof(arguments, lineage_sequence_no=42)
        injected["probe_id"] = "different-event"
        for evidence in (None, boolean_only, injected):
            with self.subTest(evidence=evidence is None and "missing" or evidence.get("probe_id")):
                self.supervisor._workflow_journal = mock.Mock(build_revision_route_proof=mock.Mock(return_value=evidence))
                result = self.supervisor._record_workflow_revision_proof(
                    self.session,
                    "save",
                    workflow_id="workflow-proof",
                    source_model_io_id="source-proof",
                    source_revision_id="revision-proof",
                    revision_input_sha256="a" * 64,
                    lineage_event_id="lineage-proof",
                    expected_source_revision_id=None,
                )
                self.assertEqual(result, {"status": "DENIED", "code": "DENIED_WORKFLOW_ROUTE_UNPROVEN"})
                self.assertEqual(self.adapter.route_probes, {})

    def test_concurrent_first_saves_commit_one_revision_without_orphan_evidence(self) -> None:
        """The session lock makes Save a compare-and-commit operation across all durable side effects."""

        callback = {
            "callback": "canUseTool",
            "tool_name": "Workflow",
            "tool_input": {"script": "old", "args": {"cache": "keep"}},
            "options": {"toolUseID": "tool-concurrent"},
        }
        self.session.update_workflow({
            "workflow_id": "workflow-concurrent",
            "session_id": "session-1",
            "agent_run_id": "run-1",
            "tool_use_id": "tool-concurrent",
            "source_model_io_id": "mio-concurrent",
            "state": "running",
            "source": "kaizen",
        })
        original = {
            "id": "mio-concurrent",
            "session_id": "session-1",
            "agent_run_id": "run-1",
            "direction": "inbound",
            "boundary_kind": "callback_input",
            "delivery_state": "committed",
            "payload": json.dumps(callback, separators=(",", ":")).encode(),
        }
        self.supervisor._model_io_store = mock.Mock(get=lambda model_io_id: original if model_io_id == "mio-concurrent" else None)
        history_calls: list[dict[str, object]] = []
        journal_calls: list[dict[str, object]] = []

        class History:
            @staticmethod
            def revise(args: dict[str, object]) -> dict[str, object]:
                history_calls.append(dict(args))
                return {
                    "status": "OK",
                    "revision_id": "revision-concurrent",
                    "payload_sha256": "a" * 64,
                    "payload_bytes": 1,
                    "delivery_state": "recorded",
                }

        class Journal:
            @staticmethod
            def record_revision_lineage(**kwargs: object) -> dict[str, object]:
                journal_calls.append(dict(kwargs))
                return {"status": "OK", "event_id": "event-concurrent", "sequence_no": 42}

            @staticmethod
            def build_revision_route_proof(**kwargs: object) -> dict[str, object]:
                return _bind_durable_revision_route_proof(
                    _revision_route_proof(dict(kwargs), lineage_sequence_no=42),
                )

        self.supervisor._history_service = History()
        self.supervisor._workflow_journal = Journal()
        start = threading.Barrier(3)
        results: list[dict[str, object]] = []

        def save(source: str) -> None:
            start.wait()
            results.append(self.supervisor._handle_workflow_revise({
                "agent_run_id": "run-1",
                "workflow_id": "workflow-concurrent",
                "source": source,
                "reason": "concurrent save",
                "revision_route": "save",
                "expected_source_revision_id": None,
            }))

        workers = [threading.Thread(target=save, args=(source,)) for source in ("source-a", "source-b")]
        for worker in workers:
            worker.start()
        start.wait()
        for worker in workers:
            worker.join(timeout=5)
            self.assertFalse(worker.is_alive())
        self.assertEqual(sorted(result["status"] for result in results), ["DENIED", "OK"])
        self.assertEqual(next(result for result in results if result["status"] == "DENIED")["code"], "DENIED_WORKFLOW_REVISION_STALE")
        self.assertEqual(len(history_calls), 1)
        self.assertEqual(len(journal_calls), 1)
        self.assertEqual(set(self.adapter.route_probes), {"save"})

    def test_projection_journal_commits_before_live_publication_and_remaps_launch_id(self) -> None:
        calls: list[dict[str, object]] = []

        class Journal:
            @staticmethod
            def record(**kwargs: object) -> dict[str, object]:
                calls.append(dict(kwargs))
                return {
                    "workflow_id": "6a2eec65-79a4-4abf-9e32-5cba5a0b8fe5",
                    "event_id": "event-1",
                    "sequence_no": 12,
                    "projection": {"schema": "workflow_projection_v1"},
                }

        self.supervisor._workflow_journal = Journal()
        projected = self.supervisor._record_workflow_projection(self.session, {
            "workflow_id": "b118b1f2-d255-4dba-9be1-58a986276ea9",
            "session_id": "session-1",
            "agent_run_id": "run-1",
            "tool_use_id": "tool-1",
            "source_model_io_id": "mio-1",
            "last_event_model_io_id": "mio-1",
            "source": "kaizen",
            "authority": "owned",
            "state": "launching",
            "control_confidence": "owning_query",
            "projection_kind": "launching",
        })
        self.assertEqual(calls[0]["workflow_id"], None)
        self.assertEqual(calls[0]["source_model_io_id"], "mio-1")
        self.assertEqual(projected["workflow_id"], "6a2eec65-79a4-4abf-9e32-5cba5a0b8fe5")
        landed = next(item for item in self.session.workflow_snapshot() if item.get("workflow_id") == projected["workflow_id"])
        self.assertEqual(landed["schema"], "workflow_projection_v1")
        self.assertNotIn("projection_kind", landed)
        self.supervisor._record_workflow_projection(self.session, {
            **projected,
            "last_event_model_io_id": "mio-stop-result",
            "state": "stopping",
            "projection_kind": "probe_stop_accepted",
        })
        self.assertEqual(calls[-1]["source_kind"], "probe_stop_accepted")
        self.assertEqual(calls[-1]["stop_state"], "accepted")
