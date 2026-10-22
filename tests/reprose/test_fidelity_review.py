"""Independent review coverage, evidence identity and repair/stop contracts."""

from copy import deepcopy
from dataclasses import replace
from types import SimpleNamespace
from typing import Any
import threading
import unittest
from unittest.mock import Mock, patch

from kaizen_components.reprose_engine.classification.catalog import active_catalog
from kaizen_components.reprose_engine.coordination import task_execution, unit_passes
from kaizen_components.reprose_engine.coordination.scheduler_run import SchedulerRunPart
from kaizen_components.reprose_engine.markdown.document_api import parse_document, render_document
from kaizen_components.reprose_engine.verification import fidelity_contract as contract, fidelity_review as review


class Reviewer:
    def __init__(self, status="faithful", readable=True):
        self.status, self.readable = status, readable
        self.selected = SimpleNamespace(controller_model="fixture-reviewer", controller_effort="low")
        self.provider, self.last_call_id = "fixture", "fixture-call"
        self.fidelity_cache, self.requests = {}, []
        self.cleanup_proven = True

    def cancel(self):
        """The offline fixture owns no process."""

    def call(self, role, request, *, task_id):
        assert role == "fidelity"
        self.requests.append(deepcopy(request))
        return {"verdicts": [
            {"unit_id": item["unit_id"], "status": self.status, "readable": self.readable,
             "reason": "Fixture judgment for contract testing.",
             "source_quote": item["source"], "candidate_quote": item["candidate"]}
            for item in request["items"]
        ]}


class FidelityReviewTests(unittest.TestCase):
    def setUp(self):
        self.catalog = active_catalog()
        self.document = parse_document(b"# Queue\n\nThe worker reads each queued item.\n", "fixture/queue.md")
        span, = self.document.editable_spans
        self.patches = [{"span_id": span.span_id, "replacement_text": "Each queued item is read by the worker."}]
        self.rendered = render_document(self.document, {span.span_id: self.patches[0]["replacement_text"]})
        self.caller = Reviewer()

    def run_review(self, caller=None, catalog=None):
        return review.review(self.document, self.patches, self.rendered, catalog or self.catalog,
                             caller or self.caller, task_id="fixture")

    def test_full_unit_context_and_exact_evidence_are_bound_and_revalidated(self):
        receipt, findings = self.run_review()
        self.assertEqual(findings, [])
        self.assertEqual(receipt["status"], "approved")
        self.assertEqual(self.caller.requests[0]["items"][0]["heading"], "Queue")
        review.validate_receipt(receipt, self.document, self.patches, self.rendered, self.catalog)
        for mutate in (
            lambda value: value["units"].clear(),
            lambda value: value["units"][0]["item"].update(candidate="Another claim."),
            lambda value: value["units"][0]["verdict"].update(source_quote="invented evidence"),
            lambda value: value["identity"].update(instructions_sha256="stale"),
            lambda value: value["identity"].update(model=None),
            lambda value: value["units"][0].update(call_id=None),
        ):
            changed = deepcopy(receipt)
            mutate(changed)
            changed["sha256"] = contract.digest({k: v for k, v in changed.items() if k != "sha256"})
            with self.assertRaises(contract.FidelityUnavailable):
                review.validate_receipt(changed, self.document, self.patches, self.rendered, self.catalog)

    def test_missing_duplicate_unexpected_reordered_and_unquoted_answers_fail_closed(self):
        item = review.review_items(self.document, self.patches, self.catalog)[0]
        request = {"items": [item, {**item, "unit_id": "second"}]}
        correct = self.caller.call("fidelity", request, task_id="fixture")
        for mutate in (
            lambda value: value["verdicts"].pop(),
            lambda value: value["verdicts"].reverse(),
            lambda value: value["verdicts"][1].update(unit_id=item["unit_id"]),
            lambda value: value["verdicts"][0].update(unit_id="unrequested"),
            lambda value: value["verdicts"][0].update(candidate_quote="not present"),
            lambda value: value["verdicts"][0].update(readable="true"),
        ):
            changed = deepcopy(correct)
            mutate(changed)
            with self.assertRaises(contract.FidelityUnavailable):
                contract.answer(changed, request)

    def test_changed_uncertain_and_unreadable_judgments_flag_the_owning_unit(self):
        for status, readable in (("changed", True), ("uncertain", True), ("faithful", False)):
            caller = Reviewer(status, readable)
            receipt, findings = self.run_review(caller)
            self.assertEqual(receipt["status"], "needs-repair")
            self.assertEqual(findings[0]["span_id"], self.patches[0]["span_id"])
            self.assertEqual(caller.fidelity_cache, {})
            from kaizen_components.reprose_engine.classification.authoring_units import authoring_units
            packet = {"authoring_units": authoring_units(self.document)}
            rows, remainder = unit_passes.unit_verdicts(packet, self.patches, findings)
            self.assertEqual(remainder, [])
            self.assertEqual(rows[0]["state"], "flagged")
            settled = unit_passes.settle(rows, {rows[0]["unit_id"]: rows[0]},
                                        pass_number=2, answered=None, final=False)
            self.assertEqual(settled[0]["state"], "set_aside")

    def test_cache_reuses_only_exact_context_catalog_and_reviewer_identity(self):
        self.run_review()
        receipt, _ = self.run_review()
        self.assertTrue(receipt["units"][0]["reused"])
        self.assertEqual(len(self.caller.requests), 1)
        self.caller.selected.controller_effort = "medium"
        self.run_review()
        self.run_review(catalog=replace(self.catalog, digest="different-catalog"))
        self.assertEqual(len(self.caller.requests), 3)
        self.document = parse_document(b"# Other context\n\nThe worker reads each queued item.\n", "fixture/queue.md")
        span, = self.document.editable_spans
        self.patches = [{"span_id": span.span_id, "replacement_text": "Each queued item is read by the worker."}]
        self.rendered = render_document(self.document, {span.span_id: self.patches[0]["replacement_text"]})
        self.run_review()
        self.assertEqual(len(self.caller.requests), 4)

    def test_missing_or_failed_reviewer_never_supplies_a_content_verdict(self):
        with self.assertRaises(contract.FidelityUnavailable):
            review.review(self.document, self.patches, self.rendered, self.catalog, None, task_id="fixture")
        self.caller.call = Mock(side_effect=RuntimeError("429 usage limit"))
        with self.assertRaisesRegex(contract.FidelityUnavailable, "429"):
            self.run_review()
        self.assertEqual(self.caller.fidelity_cache, {})
        self.assertEqual(self.caller.call.call_count, 1)

    def test_missing_reviewer_settings_and_call_identity_never_enter_the_faithful_cache(self):
        self.caller.selected.controller_model = ""
        with self.assertRaisesRegex(contract.FidelityUnavailable, "identity or settings"):
            self.run_review()
        self.assertEqual(self.caller.requests, [])
        self.caller.selected.controller_model = "fixture-reviewer"
        self.caller.last_call_id = ""
        with self.assertRaisesRegex(contract.FidelityUnavailable, "call identity"):
            self.run_review()
        self.assertEqual(self.caller.fidelity_cache, {})
        self.caller.last_call_id = "fixture-call"
        self.run_review()
        next(iter(self.caller.fidelity_cache.values()))["call_id"] = ""
        with self.assertRaisesRegex(contract.FidelityUnavailable, "call identity"):
            self.run_review()

    def test_batches_cover_every_unit_including_units_without_warnings(self):
        source = "\n\n".join("The worker reads each queued item." for _ in range(25)) + "\n"
        document = parse_document(source.encode(), "fixture/many.md")
        patches = [{"span_id": span.span_id, "replacement_text": "Each queued item is read by the worker."}
                   for span in document.editable_spans]
        rendered = render_document(document, {row["span_id"]: row["replacement_text"] for row in patches})
        receipt, findings = review.review(document, patches, rendered, self.catalog, self.caller, task_id="fixture")
        self.assertEqual(findings, [])
        self.assertEqual([len(row["items"]) for row in self.caller.requests], [12, 12, 1])
        self.assertEqual(len(receipt["units"]), 25)
        with patch.object(contract, "MAX_REQUEST_BYTES", 20):
            with self.assertRaises(contract.FidelityUnavailable):
                review.review(document, patches, rendered, self.catalog, Reviewer(), task_id="fixture")

    def test_scheduler_drains_before_releasing_a_failed_review(self):
        events = []
        drain = threading.Event()
        executor: Any = SimpleNamespace(
            _stop=threading.Event(), _lock=threading.Lock(), _drain=drain,
            _exchange=Mock(return_value={"type": "task/completed"}),
            _resolve_task=Mock(side_effect=contract.FidelityUnavailable("review missing")),
            _emit=Mock(), _release=lambda *args, **kwargs: events.append(drain.is_set()), _record_result=Mock(),
        )
        task: Any = SimpleNamespace(
            record=SimpleNamespace(kind="author"), packet={"spans": [1]}, rel="fixture/queue.md",
        )
        SchedulerRunPart._run_task(executor, Mock(), task)
        self.assertEqual(events, [True])
        self.assertEqual(executor.stop_reason, "blocked")
        executor._exchange.assert_called_once()
        executor._record_result.assert_called_once()

    def test_coordinator_routes_changed_units_to_repair_before_finishing(self):
        executor = task_execution.TaskExecution()
        campaign = SimpleNamespace(content_catalog=self.catalog)
        prepared = SimpleNamespace(document=self.document, source_sha256=self.document.source_sha256)
        task: Any = SimpleNamespace(worker_id="worker", record=SimpleNamespace(task_id=7), rel="fixture/queue.md",
                                    packet={"spans": [], "source_sha256": prepared.source_sha256}, attempt_count=1)
        completion = SimpleNamespace(record={}, rendered=self.rendered)
        caller = Reviewer("changed")
        executor.__dict__.update(
            _callers={"worker": caller}, _reauthenticate_campaign=Mock(return_value=campaign),
            _remember_rejection=Mock(), _retain_rejection=Mock(), _judge=Mock(return_value=(False, ["changed"])),
        )
        with patch.object(task_execution, "assess_patch_content", return_value=(self.patches, [])), \
                patch.object(task_execution.submission, "_prepare_source", return_value=prepared), \
                patch.object(task_execution, "_prelint_evidence", return_value=([], [])), \
                patch.object(task_execution.submission, "complete_submission", return_value=completion), \
                patch.object(task_execution.tasks, "finish") as finish:
            self.assertEqual(executor._commit_candidate(task, {"patches": self.patches}), (False, ["changed"]))
            finish.assert_not_called()
        judge = executor.__dict__["_judge"]
        self.assertEqual(judge.call_args.kwargs["stage"], "fidelity")
        self.assertEqual(judge.call_args.kwargs["findings"][0]["code"], "FIDELITY_CHANGED")


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "pure", "subjects": ["kaizen_components.reprose_engine"],
}


if __name__ == "__main__":
    unittest.main()
