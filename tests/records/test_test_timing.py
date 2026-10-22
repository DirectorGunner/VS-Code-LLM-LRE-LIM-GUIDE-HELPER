"""A module's runtime class follows its last recorded run time both ways, a lane run leaves its verbose modules out
and records each printed time, and the verbose target runs only the verbose modules."""

from types import SimpleNamespace
import unittest
from unittest.mock import patch

from records_fixture import RecordsFixture
from kaizen_components import db
from kaizen_components.db_schema_test_timing import read_timings, record_timings
from kaizen_components.verify import service, test_registry

MEASURED_AT = "2026-10-09T00:00:00+00:00"


class TestTimingChecks(unittest.TestCase):
    def setUp(self):
        self.fixture = RecordsFixture()
        self.addCleanup(self.fixture.close)
        for target, name, value in ((db, "read_retry", lambda fn, **kwargs: fn(self.fixture)),
                                    (db, "write_tx", self.fixture.write), (db, "now", lambda: MEASURED_AT),
                                    (test_registry, "threshold", lambda: 90)):
            patcher = patch.object(target, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def record(self, timings, measured_at=MEASURED_AT):
        self.fixture.write(lambda conn, _attempt: record_timings(conn, timings, measured_at))

    def run_target(self, target, stdout=""):
        completed = SimpleNamespace(returncode=0, stdout=stdout, stderr="")
        with patch.object(service, "_payload", return_value={"target": target}), \
                patch.object(service.subprocess, "run", return_value=completed) as run:
            answer = service._test(None, "run", {})
        return answer, run.call_args.args[0][2:] if run.called else None

    def test_a_module_turns_verbose_above_the_threshold_and_fast_again_below_it(self):
        module = "records.test_item_authoring"
        self.assertEqual(test_registry.resolve_target(module, read_timings(self.fixture))["runtime"], "fast")
        self.record({module: 120.5})
        row = service._test(None, "return", {"--id": module})["record"]
        self.assertEqual((row["runtime"], row["last_seconds"]), ("verbose", 120.5))
        self.record({module: 3.25}, "2026-10-09T01:00:00+00:00")
        timings = read_timings(self.fixture)
        self.assertEqual(timings[module], {"last_seconds": 3.25, "runs": 2, "measured_at": "2026-10-09T01:00:00+00:00"})
        self.assertEqual(test_registry.resolve_target(module, timings)["runtime"], "fast")

    def test_a_lane_run_leaves_its_verbose_modules_out_and_records_each_printed_time(self):
        verbose, measured = "records.test_item_authoring", "records.test_item_queries"
        self.record({verbose: 200.0})
        answer, selectors = self.run_target("core", stdout=f"run root work\ntiming tests.{measured} 1.500\nOK\n")
        self.assertEqual(answer["status"], "OK")
        self.assertNotIn(f"tests.{verbose}", selectors)
        self.assertIn(f"tests.{measured}", selectors)
        self.assertEqual(read_timings(self.fixture)[measured], {"last_seconds": 1.5, "runs": 1, "measured_at": MEASURED_AT})

    def test_the_verbose_target_runs_only_the_verbose_modules(self):
        answer, selectors = self.run_target("verbose")
        self.assertEqual((answer["status"], answer["exit_code"], selectors), ("OK", 0, None))
        self.record({"records.test_item_authoring": 95.0, "records.test_item_queries": 90.0})
        answer, selectors = self.run_target("verbose")
        self.assertEqual(selectors, ["tests.records.test_item_authoring"])


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "database",
    "subjects": ["kaizen_components.verify.test_registry", "kaizen_components.verify.service"],
}
