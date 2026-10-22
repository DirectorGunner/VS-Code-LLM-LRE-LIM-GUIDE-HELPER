"""Focused checks for verify test run with targets: several targets run in one call, each in its own runner process
with its own result and its modules' seconds recorded, a failure leaves the rest running and the answer FAILED, an
unregistered target refuses the call before any runs, and target beside targets, an empty list or a blank entry is
refused."""

import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from records_fixture import RecordsFixture
from kaizen_components import db
from kaizen_components.denials import KaizenDenied
from kaizen_components.savmi.contract import LEAVES
from kaizen_components.verify import service

RUN = LEAVES[("verify", "test", "run")]
FIRST, SECOND = "test_lane_manifest", "records.test_run_completion"


class TestRunTargetChecks(unittest.TestCase):
    def setUp(self):
        self.fixture = RecordsFixture(db)
        self.addCleanup(self.fixture.close)
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory(
            dir=os.environ.get("KAIZEN_TEST_FIXTURE_ROOT"), prefix="targets-")))
        self.calls = []
        self.failing = set()
        self.enterContext(patch.object(service.subprocess, "run", self.fake_run))

    def fake_run(self, argv, **_kwargs):
        selector = argv[-1]
        self.calls.append(selector)
        code = 1 if selector in self.failing else 0
        return subprocess.CompletedProcess(argv, code, stdout=f"timing {selector} 0.250\n", stderr="")

    def run_payload(self, payload):
        request = self.folder / "request.json"
        request.write_bytes(json.dumps(payload).encode("utf-8"))
        return service.execute(RUN, {"--input_json": str(request)})

    def refused(self, payload, code):
        with self.assertRaises(KaizenDenied) as denied:
            self.run_payload(payload)
        self.assertEqual(denied.exception.code, code)
        self.assertEqual(self.calls, [])

    def timed(self):
        return {row[0] for row in self.fixture.execute("SELECT module FROM test_timing").fetchall()}

    def test_several_targets_run_in_one_call_each_with_its_result(self):
        answer = self.run_payload({"targets": [FIRST, SECOND]})
        self.assertEqual((answer["status"], answer["targets"], answer["passed"], answer["failed"]), ("OK", 2, 2, 0))
        self.assertEqual([result["target"] for result in answer["results"]], [FIRST, SECOND])
        self.assertEqual(self.calls, [f"tests.{FIRST}", f"tests.{SECOND}"])
        self.assertEqual(self.timed(), {FIRST, SECOND})

    def test_a_failure_leaves_the_rest_running_and_the_answer_failed(self):
        self.failing.add(f"tests.{FIRST}")
        answer = self.run_payload({"targets": [FIRST, SECOND]})
        self.assertEqual((answer["status"], answer["passed"], answer["failed"]), ("FAILED", 1, 1))
        self.assertEqual([result["status"] for result in answer["results"]], ["FAILED", "OK"])

    def test_an_unregistered_target_refuses_before_any_runs(self):
        self.refused({"targets": [FIRST, "records.test_no_such_module"]}, "DENIED_TEST_TARGET_UNREGISTERED")

    def test_target_beside_targets_an_empty_list_or_a_blank_entry_is_refused(self):
        for payload in ({"target": FIRST, "targets": [SECOND]}, {"targets": []}, {"targets": [FIRST, " "]}):
            with self.subTest(payload=payload):
                self.refused(payload, "DENIED_FIELD_VALUE")

    def test_one_target_still_answers_as_before(self):
        answer = self.run_payload({"target": FIRST})
        self.assertEqual((answer["status"], answer["target"], answer["exit_code"]), ("OK", FIRST, 0))
        self.assertNotIn("results", answer)


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "filesystem",
    "subjects": ["kaizen_components.verify.service"],
}


if __name__ == "__main__":
    unittest.main()
