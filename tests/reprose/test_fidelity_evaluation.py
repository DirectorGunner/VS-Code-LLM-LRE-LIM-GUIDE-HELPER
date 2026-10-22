"""Gold partition integrity, hidden labels and complete failure accounting."""

from contextlib import redirect_stdout
from io import StringIO
from hashlib import sha256
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock

from tests.reprose import fidelity_evaluation_support
from tests.reprose.test_fidelity_review import Reviewer
from kaizen_components.reprose_engine.classification.catalog import active_catalog


class FidelityEvaluationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.evaluation = fidelity_evaluation_support

    def setUp(self):
        self.cases = self.evaluation.load_cases()
        self.calibration = [row for row in self.cases if row["partition"] == "calibration"]
        temporary = tempfile.TemporaryDirectory(prefix="fidelity-eval-", dir=os.environ["KAIZEN_TEST_FIXTURE_ROOT"])
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)

    def test_partitions_cover_all_content_families_with_positive_and_negative_controls(self):
        self.assertEqual(len(self.cases), 44)
        self.assertEqual(len(self.calibration), 20)
        self.assertEqual(len({row["id"] for row in self.cases}), 44)
        families = {"api-reference", "procedure", "tutorial", "configuration", "mixed-table"}
        for partition in ("calibration", "held-out"):
            selected = [row for row in self.cases if row["partition"] == partition]
            self.assertEqual({row["family"] for row in selected}, families)
            for family in families:
                self.assertEqual({row["expected_accept"] for row in selected if row["family"] == family}, {True, False})
        sources = {row["source"] for row in self.calibration}
        self.assertFalse(sources & {row["source"] for row in self.cases if row["partition"] == "held-out"})

    def test_model_input_excludes_gold_labels_reasons_defects_and_partition_names(self):
        requests = self.evaluation.batches(self.calibration)
        self.assertEqual([len(row["items"]) for row in requests], [12, 8])
        items = [item for request in requests for item in request["items"]]
        self.assertEqual(len({row["unit_id"] for row in items}), 20)
        for item in items:
            self.assertFalse({"expected_accept", "reason", "defect", "partition", "id"} & item.keys())
            self.assertTrue(item["unit_id"].startswith("case-"))
        self.assertEqual(requests, self.evaluation.batches(self.calibration))

    def test_binary_quality_metrics_do_not_count_uncertainty_or_missing_as_approval(self):
        good = next(row for row in self.calibration if row["expected_accept"])
        bad = next(row for row in self.calibration if not row["expected_accept"])
        rows = []
        for case, status in ((good, "uncertain"), (bad, "faithful")):
            item = self.evaluation.item_for(case)
            verdict = Reviewer(status).call("fidelity", {"items": [item]}, task_id="fixture")["verdicts"][0]
            rows.append(verdict)
        measured = self.evaluation.metrics(self.calibration, rows)
        self.assertEqual([measured[key] for key in ("selected", "observed", "unobserved", "false_accept",
                                                   "false_reject", "uncertain")], [20, 2, 18, 1, 1, 1])
        with self.assertRaises(ValueError):
            self.evaluation.metrics(self.calibration, [rows[0], rows[0]])

    def test_optional_source_context_is_carried_without_gold_fields(self):
        original = self.calibration[0]
        context = {"heading": "Add(entry) / Parameters", "container": "cell",
                   "before": ["Adds an entry", " to the collection.\n"], "after": "Returns no value.",
                   "context_clipped": True}
        plain = self.evaluation.item_for(original)
        contextual = self.evaluation.item_for({**original, **context})
        expected = {**context, "before": "Adds an entry to the collection.\n"}
        self.assertEqual({key: contextual[key] for key in context}, expected)
        self.assertEqual({key: contextual[key] for key in ("unit_id", "source", "candidate")},
                         {key: plain[key] for key in ("unit_id", "source", "candidate")})
        self.assertFalse({"expected_accept", "reason", "defect", "partition"} & contextual.keys())
        self.assertEqual((plain["heading"], plain["before"], plain["after"]),
                         (original["family"], "", ""))

    def test_native_attempt_accounting_includes_failed_protocol_corrections(self):
        calls = [{"outcome": "failed", "detail": {"protocol_attempt": 1}},
                 {"outcome": "answered", "detail": {"protocol_attempt": 2, "corrects_call_id": "first"}},
                 {"outcome": "failed", "detail": {"protocol_attempt": 1}},
                 {"outcome": "failed", "detail": {"protocol_attempt": 2, "corrects_call_id": "third"}}]
        self.assertEqual(self.evaluation.attempt_metrics(calls),
                         {"native_calls": 4, "native_failed_calls": 3, "retries": 2})
        self.assertEqual(self.evaluation.attempt_metrics([]),
                         {"native_calls": 0, "native_failed_calls": 0, "retries": 0})

    def test_second_call_failure_preserves_observed_and_unobserved_counts_without_retry(self):
        reviewer = Reviewer()
        first = self.evaluation.batches(self.calibration)[0]
        answer = reviewer.call("fidelity", first, task_id="fixture")
        caller = Mock()
        caller.unrecorded_call = None
        caller.call.side_effect = [answer, RuntimeError("429 quota exhausted")]
        result = self.evaluation.evaluate(self.calibration, caller, active_catalog(), self.root)
        self.assertEqual((result["observed"], result["unobserved"], result["attempted_calls"]), (12, 8, 2))
        self.assertEqual(caller.call.call_count, 2)
        self.assertEqual(result["state"], "failed")
        self.assertIn("429", result["error"])
        self.assertEqual(json.loads((self.root / "results.json").read_text(encoding="utf-8")), result)

    def test_invalid_evidence_is_a_failed_call_with_zero_adjudicated_cases(self):
        caller = Mock()
        caller.unrecorded_call = None
        caller.call.return_value = {"verdicts": []}
        result = self.evaluation.evaluate(self.calibration, caller, active_catalog(), self.root)
        self.assertEqual((result["observed"], result["unobserved"], caller.call.call_count), (0, 20, 1))
        self.assertEqual(result["state"], "failed")

    def test_freeze_preserves_corpus_and_request_hashes_and_refuses_overwrite(self):
        output = self.root / "frozen"
        with redirect_stdout(StringIO()):
            self.evaluation.freeze(output, "held-out")
        manifest = json.loads((output / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual((manifest["selected"], manifest["max_calls"]), (24, 2))
        self.assertEqual((manifest["logical_requests"], manifest["max_native_calls"]), (2, 4))
        self.assertEqual((output / "corpus.json").read_bytes(), self.evaluation.CORPUS.read_bytes())
        with self.assertRaisesRegex(ValueError, "never overwritten"):
            self.evaluation.freeze(output, "held-out")

    def test_new_corpus_keeps_exposed_labels_and_batch_requests_while_reserving_new_sources(self):
        path = self.evaluation.CORPUS.with_name("fidelity_corpus_v2.json")
        new = self.evaluation.load_cases(path)
        regressions = [row for row in new if row["partition"] == "calibration"]
        held_out = [row for row in new if row["partition"] == "held-out"]
        self.assertEqual((len(regressions), len(held_out)), (44, 24))
        self.assertEqual([{k: v for k, v in row.items() if k not in {"partition", "batch_group"}}
                          for row in regressions],
                         [{k: v for k, v in row.items() if k != "partition"} for row in self.cases])
        self.assertFalse({row["source"] for row in self.cases} & {row["source"] for row in held_out})
        original_held_out = [row for row in self.cases if row["partition"] == "held-out"]
        self.assertEqual(self.evaluation.batches(regressions),
                         self.evaluation.batches(self.calibration) + self.evaluation.batches(original_held_out))
        for request in self.evaluation.batches(regressions):
            self.assertTrue(all("batch_group" not in item for item in request["items"]))
        with redirect_stdout(StringIO()):
            self.evaluation.freeze(self.root / "new-frozen", "held-out", path)
        manifest = json.loads((self.root / "new-frozen/manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["corpus_path"], "tests/reprose/fixtures/fidelity_corpus_v2.json")

    def test_effort_comparison_keeps_identical_corpus_prompt_and_requests(self):
        manifests = []
        for effort in ("low", "medium"):
            output = self.root / effort
            with redirect_stdout(StringIO()):
                self.evaluation.freeze(output, "calibration", effort=effort)
            manifests.append(json.loads((output / "manifest.json").read_text(encoding="utf-8")))
        self.assertEqual([row["effort"] for row in manifests], ["low", "medium"])
        for key in ("corpus_sha256", "catalog_sha256", "instructions_sha256", "requests_sha256", "model", "seed"):
            self.assertEqual(manifests[0][key], manifests[1][key])
        with self.assertRaisesRegex(ValueError, "verified supported"):
            self.evaluation.freeze(self.root / "invalid", "calibration", effort="unverified")

    def test_context_corpus_has_disjoint_balanced_partitions_and_explicit_source_context(self):
        path = self.evaluation.CORPUS.with_name("fidelity_context_corpus.json")
        cases = self.evaluation.load_cases(path)
        partitions = {part: [row for row in cases if row["partition"] == part]
                      for part in ("calibration", "held-out")}
        self.assertEqual({part: len(rows) for part, rows in partitions.items()},
                         {"calibration": 20, "held-out": 14})
        self.assertFalse({row["source"] for row in partitions["calibration"]}
                         & {row["source"] for row in partitions["held-out"]})
        for rows in partitions.values():
            self.assertEqual(len(self.evaluation.batches(rows)), 2)
            self.assertEqual(len({row["family"] for row in rows}), 5)
            choices = [row for row in rows if row["defect"] == "parameter-choice-role"]
            self.assertEqual(len(choices), 2)
            self.assertEqual({row["expected_accept"] for row in choices}, {True, False})
            for source in {row["source"] for row in rows}:
                pair = [row for row in rows if row["source"] == source]
                self.assertEqual({row["expected_accept"] for row in pair}, {True, False})
            for row in rows:
                item = self.evaluation.item_for(row)
                self.assertTrue(item["before"] and item["heading"])
                before = "".join(row["before"]) if isinstance(row["before"], list) else row["before"]
                self.assertEqual(item["before"], before)
                self.assertFalse({"expected_accept", "reason", "defect", "partition"} & item.keys())
        retained = [row for row in cases if row["id"].startswith("native-label")]
        self.assertEqual((len(retained), sum(row["expected_accept"] for row in retained)), (6, 3))
        for row in retained:
            self.assertEqual(row["partition"], "calibration")
            item = self.evaluation.item_for(row)
            keys = ("source", "candidate", "heading", "container", "before", "after", "context_clipped")
            raw = json.dumps({key: item[key] for key in keys}, sort_keys=True, separators=(",", ":"),
                             ensure_ascii=False).encode()
            self.assertEqual(sha256(raw).hexdigest(), row["context_sha256"])
            self.assertTrue(item["context_clipped"])
            self.assertNotIn("provenance_call_id", item)


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "filesystem", "subjects": ["kaizen_components.reprose_engine"],
}


if __name__ == "__main__":
    unittest.main()
