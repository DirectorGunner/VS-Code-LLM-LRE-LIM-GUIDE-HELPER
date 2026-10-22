"""The meaning words come from the content templates and every meaning difference is a review finding: the words and
recasts read through the catalog, the owner's pair and burst 2's pairs, a note and never a warning from the span lint,
the whole-file verifier's review findings, the gate and the runner no longer refusing, the completion and the result
carrying the review findings, and the supervisor's review facts."""

import json
from pathlib import Path
import tempfile
import threading
from types import SimpleNamespace
from typing import Any, cast
import unittest
from unittest.mock import Mock, patch

from tests.reprose import campaign_fixture
from tests.reprose.test_settings import WORK_ROOT
from kaizen_components.reprose_engine.campaign import completion_catalog, configuration, submission
from kaizen_components.reprose_engine.campaign.configuration import PreparedSource
from kaizen_components.reprose_engine.campaign.span_selection import _required_narrative_spans
from kaizen_components.reprose_engine.classification.bounded_regex import ClassificationError
from kaizen_components.reprose_engine.coordination import task_execution
from kaizen_components.reprose_engine.coordination.claim_allocation import _prelint_evidence
from kaizen_components.reprose_engine.coordination.scheduler_settings import ClaimedTask
from kaizen_components.reprose_engine.database import tasks
from kaizen_components.reprose_engine.markdown.document_api import parse_document
from kaizen_components.reprose_engine.monitor import controller_supervision, supervision_policy
from kaizen_components.reprose_engine.runners.authoring_contract import defects
from kaizen_components.reprose_engine.verification import meaning_checks, meaning_words
from kaizen_components.reprose_engine.verification.candidate_verification import verify_candidate
from kaizen_components.reprose_engine.verification.prelint import lint_span

REVIEW = "span-000002-abc:NEGATION_CHANGED:negation count differs: 1 -> 0"
OWNER_PAIR = ("It might not be needed any more.", "It might no longer be needed.")
MEANING_CODES = ("NEGATION_", "MODALITY_")


def meaning_notes(source, candidate):
    found = lint_span(source, candidate)
    for row in found["warnings"]:
        assert not row["code"].startswith(MEANING_CODES), row
    return [row["code"] for row in found["notes"] if row["code"].startswith(MEANING_CODES)]


def prepared_for(text, rel="fixture/example.md"):
    document = parse_document(text.encode(), rel)
    required = _required_narrative_spans(document)
    return PreparedSource(rel, document.raw, document.source_sha256, document, required)


def verified(prepared, replacement):
    [span] = prepared.required_spans
    patches = [{"span_id": span.span_id, "replacement_text": replacement}]
    result = verify_candidate(prepared.source_raw, prepared.rel, patches, source_sha256=prepared.source_sha256,
                              document=prepared.document, required_span_ids=[span.span_id])
    return patches, result


class TemplateWordTests(unittest.TestCase):
    def test_the_words_come_from_the_catalog_and_are_built_once_per_digest(self):
        words = meaning_words.words()
        self.assertIs(words, meaning_words.words())
        self.assertTrue({"no", "not", "never", "unless", "without", "except"} <= words.negations)
        self.assertEqual(words.canonical_negation("no"), "not")
        self.assertEqual(words.canonical_negation("never"), "never")
        self.assertEqual((words.modal_strength["must"], words.modal_strength["should"], words.modal_strength["may"]),
                         (3, 2, 1))
        self.assertTrue({"only", "typically", "deprecated"} <= words.modals)
        self.assertNotIn("only", words.modal_strength)
        self.assertEqual(words.modal_synonyms, {"can", "may", "might", "could", "potentially", "possibly"})
        self.assertIn("anymore", words.scope_skip)

    def test_a_catalog_without_the_definitions_is_refused_by_name(self):
        empty = SimpleNamespace(digest="x", words={}, maps={}, numbers={}, patterns={})
        with self.assertRaises(ClassificationError):
            meaning_words._build(empty)

    def test_equivalent_phrases_and_forms_read_as_their_canonical_words(self):
        for text, canonical in (
            ("no longer valid", "not anymore valid"),
            ("not any more", "not anymore"),
            ("It is NOT needed any more", "It is not needed anymore"),
            ("isn't allowed to run", "may not run"),
            ("the caller cannot and must not", "the caller not and must not"),
            ("whether or not it is set", "whether it is set"),
            ("non-leaf, unchanged, nonmanifold", "not leaf, not changed, not manifold"),
            ("other than the root, by default", "except the root, default"),
            ("aside from the root", "except the root"),
            ("tell the tracks apart from each other", "tell the tracks apart from each other"),
            ("optionally requires, necessary at present", "optional required, required currently"),
            ("on failure, disable it", "on fails, disabled it"),
        ):
            with self.subTest(text=text):
                self.assertEqual(meaning_checks._prose_only(text), canonical)


class ReviewNoteTests(unittest.TestCase):
    def test_the_owners_pair_is_the_same_negation(self):
        source, candidate = OWNER_PAIR
        self.assertEqual(meaning_notes(source, candidate), [])
        self.assertEqual(meaning_notes(candidate, source), [])

    def test_burst_pairs_without_a_declared_equivalence_are_notes_and_never_warnings(self):
        for source, candidate, code in (
            ("Returns NULL if the array is empty.", "Returns NULL when the array has no elements.",
             "NEGATION_CHANGED"),
            ("The copy is not valid.", "The copy is valid.", "NEGATION_CHANGED"),
            ("Do not read the buffer; write the result.", "Read the buffer; do not write the result.",
             "NEGATION_CHANGED"),
            ("You must read the buffer.", "Try the buffer.", "MODALITY_DROPPED"),
            ("Values can be cached.", "Values must be cached.", "MODALITY_SWAPPED"),
            ("The handle must not be used after Release returns.",
             "Once Release returns, using the handle is forbidden.", "NEGATION_REVIEW"),
        ):
            with self.subTest(candidate=candidate):
                self.assertIn(code, meaning_notes(source, candidate))

    def test_word_forms_declared_in_the_template_are_the_same_word(self):
        for source, candidate in (
            ("Requires the PoseSearch plugin.", "The PoseSearch plugin is required."),
            ("Copies the log, optionally to the clipboard.",
             "Copies the log, with the clipboard as an optional target."),
            ("Returns true if a primitive should currently be hidden.",
             "Gives true when a primitive should be hidden at present."),
        ):
            with self.subTest(candidate=candidate):
                self.assertEqual(meaning_notes(source, candidate), [])

    def test_the_unit_findings_hold_the_modality_then_the_negation_notes(self):
        found = meaning_checks.meaning_findings("You must not read the buffer.", "Read the buffer.")
        self.assertEqual([row["code"] for row in found], ["MODALITY_DROPPED", "NEGATION_CHANGED"])
        self.assertEqual(found[1]["source"], ["not"])
        self.assertEqual(meaning_checks.meaning_findings(*OWNER_PAIR), [])


class VerifierTests(unittest.TestCase):
    def test_a_meaning_difference_is_a_review_finding_of_the_unit_and_never_a_blocker(self):
        prepared = prepared_for("Do not read the buffer.\n")
        patches, result = verified(prepared, "Read the buffer.")
        self.assertTrue(result.deterministic_ok)
        self.assertTrue(result.requires_semantic_review)
        self.assertNotIn("NEGATION_CHANGED", result.blocking_codes)
        [finding] = [item for item in result.review if item.code == "NEGATION_CHANGED"]
        self.assertEqual((finding.category, finding.blocking, finding.span_id),
                         ("SEM", False, prepared.required_spans[0].span_id))
        self.assertEqual((finding.details["source_raw"], finding.details["candidate_raw"]),
                         ("Do not read the buffer.", "Read the buffer."))
        self.assertEqual(finding.details["span_ids"], [patches[0]["span_id"]])
        self.assertEqual(finding.message, "negation count differs: 1 -> 0")
        shown = json.loads(json.dumps(result.to_dict(include_rendered_bytes=False)))
        self.assertEqual([item["code"] for item in shown["review"]], ["NEGATION_CHANGED", "SEM_REVIEW_REQUIRED"])

    def test_a_declared_equivalence_leaves_only_the_independent_review_requirement(self):
        source, candidate = OWNER_PAIR
        _, result = verified(prepared_for(source + "\n"), candidate)
        self.assertEqual([item.code for item in result.review], ["SEM_REVIEW_REQUIRED"])

    def test_the_gate_and_the_runner_no_longer_refuse_a_meaning_difference(self):
        prepared = prepared_for("You must not read the buffer.\n")
        [span] = prepared.required_spans
        patches = [{"span_id": span.span_id, "replacement_text": "Read the buffer."}]
        self.assertEqual(_prelint_evidence(prepared, patches), ([], []))
        local = [{"span_id": "x", "text": "You must not read the buffer."}]
        self.assertEqual(defects(local, [{"span_id": "x", "replacement_text": "Read the buffer."}]), [])


class CompletionTests(unittest.TestCase):
    def setUp(self):
        WORK_ROOT.mkdir(parents=True, exist_ok=True)
        temporary = tempfile.TemporaryDirectory(prefix="meaning-", dir=WORK_ROOT)
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        source = self.root / "source"
        source.mkdir()
        (source / "example.md").write_text("The handle must not be used after the call returns.\n", encoding="utf-8")
        pair, _ = campaign_fixture.initialize(self, self.root, source)
        self.campaign = configuration.load_campaign(pair.campaign_folder / "campaign.json")
        self.rel = "fixture/example.md"
        [self.span] = submission.prepare_packet(self.campaign, self.rel)["spans"]

    def test_the_completion_and_the_finished_task_carry_the_rendered_review_findings(self):
        patches = [{"span_id": self.span["span_id"],
                    "replacement_text": "Once the call returns the handle is free to use."}]
        completion = submission.complete_submission(self.campaign, self.rel, patches)
        codes = [item["code"] for item in completion.review]
        self.assertEqual(sorted(codes), ["MODALITY_DROPPED", "NEGATION_CHANGED"])
        self.assertEqual([item.split(":")[1] for item in completion.record["review"]], codes)
        self.assertTrue(all(item.startswith(self.span["span_id"] + ":") for item in completion.record["review"]))
        patch_path = self.campaign.root / "patch.json"
        patch_path.write_text(json.dumps({"patches": patches}), encoding="utf-8")
        finished = submission.integrate_submission(self.campaign, self.rel, patch_path, None)
        valid, invalid = completion_catalog.audit_completions(self.campaign)
        self.assertEqual(valid, {})
        self.assertEqual(list(invalid), [self.rel])
        self.assertIn("fidelity", invalid[self.rel])
        evidence, digest = completion_catalog.load_completion_catalog_snapshot(self.campaign)
        self.assertEqual(evidence[self.rel]["fidelity_status"], "unreviewed")
        completion_catalog.validate_completion_catalog_snapshot(self.campaign, digest)
        with self.assertRaises(configuration.PipelineError):
            completion_catalog.load_completion_catalog(self.campaign)
        task = tasks.get(finished["task_id"])
        assert task is not None and isinstance(task.result, dict)
        self.assertEqual(task.result["review"], completion.record["review"])

    def test_a_completion_without_review_findings_carries_no_review_key(self):
        patches = [{"span_id": self.span["span_id"],
                    "replacement_text": "After the call returns, the handle must not be used."}]
        completion = submission.complete_submission(self.campaign, self.rel, patches)
        self.assertEqual(completion.review, ())
        self.assertNotIn("review", completion.record)


class ResultTests(unittest.TestCase):
    def executor(self, **fields):
        executor = task_execution.TaskExecution()
        executor.__dict__.update(_stop=threading.Event(), max_attempts=3, **fields)
        return executor

    def test_an_accepted_answer_records_its_review_findings_with_the_completed_result(self):
        # The stand-in carries what the runner facts read from a claimed task: its usage and inner codes.
        task: Any = SimpleNamespace(attempt_count=1, rel="a.md", usage={}, inner_codes={})
        runner = {"calls": 0, "repair_rounds": 0, "inner_codes": {}}
        for review, expected in (([REVIEW], {"review": [REVIEW]}), ([], {})):
            with self.subTest(review=review):
                recorded = Mock()
                executor = self.executor(_record_result=recorded, _commit_candidate=Mock(return_value=(True, review)))
                executor._resolve_task(Mock(), task, {"type": "task/completed", "patches": []})
                recorded.assert_called_once_with(task, "completed", attempt_count=1, runner=runner, **expected)

    def test_the_commit_returns_the_records_review_findings_for_an_accepted_answer(self):
        packet = {"rel": "fixture/a.md", "source_sha256": "0" * 64, "action": "author",
                  "spans": [{"span_id": "s", "text": "Source sentence.", "heading": "", "context": ""}]}
        task = ClaimedTask(rel="fixture/a.md", record=cast(Any, SimpleNamespace(task_id=1, detail=None)), holder="c/0",
                           worker_id="0", packet=packet, packet_sha256="p", generation="g")
        task.attempt_count = 1
        completion = submission.Completion(record={"rel": "fixture/a.md", "review": [REVIEW]}, rendered=b"x\n",
                                           target=Path("unused"), review=({"code": "NEGATION_CHANGED"},))
        executor = self.executor(
            _reauthenticate_campaign=Mock(return_value=SimpleNamespace(content_catalog=None)),
            database=None, _callers={},
        )
        with patch.object(task_execution.submission, "_prepare_source",
                          return_value=SimpleNamespace(source_sha256="0" * 64, document=object())), \
                patch.object(task_execution, "_prelint_evidence", return_value=([], [])), \
                patch.object(task_execution.submission, "complete_submission", return_value=completion), \
                patch.object(task_execution.fidelity_review, "review", return_value=({"fixture": True}, [])), \
                patch.object(task_execution.tasks, "finish") as finish:
            accepted, findings = executor._commit_candidate(
                task, {"patches": [{"span_id": "s", "replacement_text": "Changed sentence."}]})
        self.assertEqual((accepted, findings, task.state), (True, [REVIEW], "completed"))
        self.assertEqual(finish.call_args.args[2], {**completion.record, "fidelity": {"fixture": True}})


class SupervisorFactTests(unittest.TestCase):
    def test_the_result_facts_show_the_first_three_review_findings_and_their_total(self):
        facts = controller_supervision._result_facts({"rel": "a.md", "outcome": "completed", "review": [REVIEW] * 4})
        self.assertEqual((facts["review"], facts["review_total"]), ([REVIEW] * 3, 4))
        self.assertNotIn("review", controller_supervision._result_facts({"rel": "a.md", "outcome": "completed"}))

    def test_review_codes_are_counted_and_keep_a_completed_batch_from_being_quiet(self):
        batch = [{"rel": "a.md", "outcome": "completed", "review": [REVIEW]}, {"rel": "b.md", "outcome": "completed"}]
        self.assertEqual(supervision_policy.review_codes_of(batch[0]), ["NEGATION_CHANGED"])
        self.assertEqual(supervision_policy.review_codes_of(batch[1]), [])
        self.assertFalse(supervision_policy.quiet(batch))
        self.assertTrue(supervision_policy.quiet(batch[1:]))
        facts = supervision_policy.statistics(batch, [], {})
        self.assertEqual((facts["batch_review_codes"], facts["batch_codes"]), ({"NEGATION_CHANGED": 1}, {}))
        self.assertEqual([row["review"] for row in facts["files"]], [["NEGATION_CHANGED"], []])


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "filesystem",
    "subjects": [
        "kaizen_components.reprose_engine.campaign.completion_catalog",
        "kaizen_components.reprose_engine.campaign.submission",
        "kaizen_components.reprose_engine.coordination.claim_allocation",
        "kaizen_components.reprose_engine.coordination.task_execution",
        "kaizen_components.reprose_engine.monitor.controller_supervision",
        "kaizen_components.reprose_engine.monitor.supervision_policy",
        "kaizen_components.reprose_engine.runners.authoring_contract",
        "kaizen_components.reprose_engine.verification.candidate_verification",
        "kaizen_components.reprose_engine.verification.meaning_checks",
        "kaizen_components.reprose_engine.verification.meaning_words",
        "kaizen_components.reprose_engine.verification.prelint",
        "kaizen_components.reprose_engine.verification.prose_findings",
    ],
}


if __name__ == "__main__":
    unittest.main()
