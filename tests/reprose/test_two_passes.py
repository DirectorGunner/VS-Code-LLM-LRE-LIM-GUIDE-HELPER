"""The two passes over a file's units: pass one keeps every accepted unit and flags the refused ones without a retry,
fresh files are claimed before pass-two files, pass two answers the flagged units alone, a unit refused again with the
same codes is set aside and the task with it, final until reprocessed, and the units are counted in the database, the
status and the listing. Proved on a fixture campaign with a stand-in runner, verifier and semantic reviewer."""

from contextlib import redirect_stdout
from hashlib import sha256
import io
from pathlib import Path
import sqlite3
import tempfile
import threading
from types import SimpleNamespace
from typing import Any
import unittest
from unittest.mock import Mock, patch

from kaizen_components.manage.engine_service import _engine_listing
from kaizen_components.reprose_engine.analysis import rejection_retention
from kaizen_components.reprose_engine.campaign import configuration
from kaizen_components.reprose_engine.coordination import task_execution, unit_passes
from kaizen_components.reprose_engine.coordination.scheduler_settings import ClaimedTask
from kaizen_components.reprose_engine.database import campaigns, connection, records, status, tasks, units
from kaizen_components.reprose_engine.runners.unit_requests import scope_ids
from kaizen_components.reprose_engine.serialization import canonical_bytes
from tests.reprose import test_settings

CAMPAIGN = "202610190000_two_passes_fixture_run"
CONTROLLER = "fixture-controller"
HOLDER = CONTROLLER + "/0"
TEXTS = (("a", "Alpha sentence."), ("b", "Beta sentence."), ("c", "Gamma sentence."))


def finding(span_id: str | None, code: str) -> dict[str, Any]:
    return {"span_id": span_id, "code": code, "message": f"{code} on {span_id}"}


def packet_for(rel: str, source_hash: str) -> dict[str, Any]:
    """A packet of three one-span units, as the engine's decomposition builds one."""

    spans, listed, cursor = [], [], 0
    for span_id, text in TEXTS:
        spans.append({"span_id": span_id, "text": text, "heading": "", "context": ""})
        listed.append({
            "unit_id": f"unit-{cursor}-{cursor + len(text)}", "policy_id": "paragraph", "policy_revision": 1,
            "presentation": "paragraph",
            "parts": [{"kind": "editable", "start": cursor, "end": cursor + len(text), "span_id": span_id,
                       "text": text}],
        })
        cursor += len(text) + 2
    return {"rel": rel, "source_sha256": source_hash, "action": "author", "spans": spans, "authoring_units": listed}


def patches(*changed: str) -> list[dict[str, str]]:
    """Every span's patch, the named spans with a second rewording."""

    return [{"span_id": span_id, "replacement_text": f"{text[:-1]} reworded{' again' if span_id in changed else ''}."}
            for span_id, text in TEXTS]


class PureFunctionTests(unittest.TestCase):
    def setUp(self):
        self.packet = packet_for("fixture/sample.md", "0" * 64)
        self.ids = [unit["unit_id"] for unit in self.packet["authoring_units"]]

    def test_unit_verdicts_map_findings_to_units_and_keep_file_level_findings_apart(self):
        rows, remainder = unit_passes.unit_verdicts(
            self.packet, patches(), [finding("b", "X"), finding("b", "Y"), finding("b", "X"), finding(None, "ENC")])
        self.assertEqual([(row["unit_id"], row["state"], row["codes"]) for row in rows],
                         [(self.ids[0], "accepted", []), (self.ids[1], "flagged", ["X", "Y"]),
                          (self.ids[2], "accepted", [])])
        self.assertEqual(rows[1]["patches"], [patches()[1]])
        self.assertEqual(len(rows[1]["findings"]), 3)
        self.assertEqual(remainder, [finding(None, "ENC")])
        self.assertEqual(unit_passes.unit_verdicts({"spans": self.packet["spans"]}, patches(), [finding("b", "X")]),
                         ([], [finding("b", "X")]))
        self.assertEqual(unit_passes.summary(rows), {"accepted": 2, "flagged": 1, "set_aside": 0})

    def test_settle_marks_a_repeated_refusal_and_the_attempt_limit_as_set_aside(self):
        rows, _ = unit_passes.unit_verdicts(self.packet, patches(), [finding("b", "X"), finding("c", "Z")])
        previous = {
            self.ids[1]: {"unit_id": self.ids[1], "state": "flagged", "codes": ["X"], "attempts": 1},
            self.ids[2]: {"unit_id": self.ids[2], "state": "flagged", "codes": ["Y"], "attempts": 1},
            self.ids[0]: {"unit_id": self.ids[0], "state": "accepted", "codes": [], "attempts": 1},
        }
        settled = unit_passes.settle(rows, previous, pass_number=2, answered={self.ids[1], self.ids[2]}, final=False)
        self.assertEqual([(row["state"], row["attempts"], row["pass_number"]) for row in settled],
                         [("accepted", 1, 2), ("set_aside", 2, 2), ("flagged", 2, 2)])
        at_limit = unit_passes.settle(rows, previous, pass_number=2, answered={self.ids[1], self.ids[2]}, final=True)
        self.assertEqual([row["state"] for row in at_limit], ["accepted", "set_aside", "set_aside"])
        kept = unit_passes.settle(rows, {self.ids[1]: {**previous[self.ids[1]], "state": "set_aside"}},
                                  pass_number=2, answered={self.ids[2]}, final=False)
        self.assertEqual([(row["state"], row["attempts"]) for row in kept],
                         [("accepted", 0), ("set_aside", 1), ("flagged", 1)])
        first = unit_passes.settle(rows, {}, pass_number=1, answered=None, final=False)
        self.assertEqual([(row["state"], row["attempts"]) for row in first],
                         [("accepted", 1), ("flagged", 1), ("flagged", 1)])

    def test_the_pass_two_packet_repairs_the_flagged_units_alone(self):
        rows, _ = unit_passes.unit_verdicts(self.packet, patches(), [finding("b", "X")])
        rows = unit_passes.settle(rows, {}, pass_number=1, answered=None, final=False)
        repair = unit_passes.pass_two_packet(self.packet, rows, stage="verifier")
        self.assertEqual((repair["action"], repair["findings"]), ("repair", ["b:X:X on b"]))
        self.assertEqual(repair["rejection"]["previous_patches"], patches())
        self.assertEqual([item["span_id"] for item in repair["rejection"]["findings"]], ["b"])
        self.assertEqual(scope_ids(repair, ["b"]), ["b"])
        self.assertNotIn("_pending_rejection", repair)
        with self.assertRaises(configuration.PipelineError):
            unit_passes.pass_two_packet(self.packet, [{**row, "state": "accepted"} for row in rows], stage="verifier")
        self.assertEqual(unit_passes.pass_of(SimpleNamespace(detail={"pass": 2})), 2)
        self.assertEqual(unit_passes.pass_of(SimpleNamespace(detail=None)), 1)
        self.assertEqual(unit_passes.pass_one_stage(SimpleNamespace(detail={"pass_one": {"stage": "prelint"}})),
                         "prelint")
        self.assertEqual(unit_passes.pass_one_stage(SimpleNamespace(detail={})), "verifier")


class TwoPassExecutionTests(unittest.TestCase):
    def setUp(self):
        work_root = test_settings.WORK_ROOT
        existed = work_root.exists()
        work_root.mkdir(parents=True, exist_ok=True)
        if not existed:
            self.addCleanup(work_root.rmdir)
        temporary = tempfile.TemporaryDirectory(prefix="two-passes-", dir=work_root)
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.database = self.root / "db" / "reprose.db"
        self.output = self.root / "authored.md"
        source_root = self.root / "source"
        source_root.mkdir()
        self.source = source_root / "sample.md"
        self.source.write_bytes("\n\n".join(text for _, text in TEXTS).encode("utf-8") + b"\n")
        self.source_hash = sha256(self.source.read_bytes()).hexdigest()
        self.campaign: Any = SimpleNamespace(
            root=self.root, source_root=source_root, skill="fixture", config_path=self.root / "campaign.json", raw={},
            report_root=self.root / "reports", tool_hashes={"parser": "a" * 64, "verifier": "b" * 64},
            content_catalog=None,
        )
        self.rel = "fixture/sample.md"
        self.other = "fixture/other.md"
        campaigns.register(CAMPAIGN, "two_passes_fixture", "fixture", None,
                           [(0, self.rel, self.source_hash), (0, self.other, self.source_hash)], path=self.database)
        self.packet = packet_for(self.rel, self.source_hash)
        self.ids = [unit["unit_id"] for unit in self.packet["authoring_units"]]
        self.executor = task_execution.TaskExecution()
        self.record_result = Mock()
        self.executor.__dict__.update(
            root=self.root, campaign=self.campaign, campaign_id=CAMPAIGN, controller_id=CONTROLLER,
            database=self.database, max_attempts=3, settings=SimpleNamespace(task_timeout=1),
            runner_model="fixture-model", runner_effort="high", _stop=threading.Event(), _lock=threading.Lock(),
            _stranded=[], _callers={}, _reauthenticate_campaign=Mock(return_value=self.campaign), _emit=Mock(),
            _record_result=self.record_result,
        )
        self.prepared = SimpleNamespace(source_sha256=self.source_hash, document=object())
        self.review = self.enterContext(patch.object(
            task_execution.fidelity_review, "review", return_value=({"fixture": True}, []),
        ))
        self.enterContext(patch.object(task_execution.submission, "_prepare_source", return_value=self.prepared))
        self.enterContext(patch.object(task_execution, "_prelint_evidence", return_value=([], [])))
        # Each verification answers with the next queued item: a list of findings refuses, None accepts.
        self.verdicts: list[list[dict[str, Any]] | None] = []
        self.verified: list[list[dict[str, str]]] = []
        self.enterContext(patch.object(task_execution.submission, "complete_submission", side_effect=self.verify))

    def verify(self, campaign, rel, submitted, *, expected_source_sha256=None, **_options):
        self.verified.append([dict(patch) for patch in submitted])
        found = self.verdicts.pop(0)
        if found:
            raise configuration.VerificationRejected([item["code"] for item in found], found)
        return task_execution.submission.Completion(
            record={"rel": rel, "kind": "fixture-completion"}, rendered=b"authored\n", target=self.output,
        )

    def claim(self) -> ClaimedTask:
        """Claim the next file as a worker does, with the pass-two packet when the claim runs pass two."""

        record = tasks.claim(CAMPAIGN, HOLDER, lease_seconds=60.0, path=self.database)
        assert record is not None
        packet = packet_for(record.subject, self.source_hash)
        if unit_passes.pass_of(record) == unit_passes.PASS_TWO:
            packet = unit_passes.pass_two_packet(packet, units.listing(record.task_id, path=self.database),
                                                 stage=unit_passes.pass_one_stage(record))
        task = ClaimedTask(rel=record.subject, record=record, holder=HOLDER, worker_id="0", packet=packet,
                           packet_sha256=sha256(canonical_bytes(packet)).hexdigest(), generation="generation")
        self.executor._bind_runner_task(task)
        return task

    def terminal(self, *changed: str) -> dict[str, Any]:
        return {"type": "task/completed", "patches": patches(*changed)}

    def row(self, task_id: int) -> tasks.Task:
        found = tasks.get(task_id, path=self.database)
        assert found is not None
        return found

    def states(self, task_id: int) -> list[tuple[str, str, list[str], int, int]]:
        return [(row["unit_id"], row["state"], row["codes"], row["pass_number"], row["attempts"])
                for row in units.listing(task_id, path=self.database)]

    def flag_first(self, task: ClaimedTask) -> None:
        """Pass one of the claimed file: the middle unit refused once, the others accepted."""

        self.verdicts.append([finding("b", "X")])
        client = Mock()
        self.executor._resolve_task(client, task, self.terminal())
        client.submit_task.assert_not_called()

    def test_pass_one_flags_the_refused_units_and_keeps_the_accepted_ones_without_a_retry(self):
        task = self.claim()
        self.flag_first(task)
        row = self.row(task.record.task_id)
        self.assertEqual((row.state, row.holder, row.verdicts, row.detail["pass"]), ("ready", None, 1, 2))
        self.assertEqual(row.detail["pass_one"], {"stage": "verifier", "attempt_count": 1,
                                                  "units": {"accepted": 2, "flagged": 1, "set_aside": 0}})
        self.assertEqual(self.states(task.record.task_id), [
            (self.ids[0], "accepted", [], 1, 1), (self.ids[1], "flagged", ["X"], 1, 1),
            (self.ids[2], "accepted", [], 1, 1)])
        self.assertEqual(units.listing(task.record.task_id, path=self.database)[1]["patches"], [patches()[1]])
        self.assertFalse(self.output.exists())
        [event] = records.recent_events(CAMPAIGN, kinds=("task-flagged",), path=self.database)
        self.assertEqual((event["detail"]["subject"], event["detail"]["units"]["flagged"]), (self.rel, 1))
        self.record_result.assert_called_once_with(task, "flagged", findings=["b:X:X on b"], attempt_count=1,
                                                   units={"accepted": 2, "flagged": 1, "set_aside": 0},
                                                   runner={"calls": 0, "repair_rounds": 0, "inner_codes": {}})
        self.assertEqual(task.unit_outcome, "flagged")
        retained = rejection_retention.read_records(self.campaign, rels=[self.rel], issues=[])
        self.assertEqual([record["attempt_count"] for record in retained], [1])

    def test_a_clean_pass_one_finishes_the_file_with_every_unit_accepted(self):
        task = self.claim()
        self.verdicts.append(None)
        self.executor._resolve_task(Mock(), task, self.terminal())
        self.review.assert_called_once()
        row = self.row(task.record.task_id)
        self.assertEqual((row.state, row.patches), ("done", patches()))
        self.assertEqual(self.output.read_bytes(), b"authored\n")
        self.assertEqual([item[1:] for item in self.states(task.record.task_id)],
                         [("accepted", [], 1, 1)] * 3)
        self.record_result.assert_called_once_with(task, "completed", attempt_count=1,
                                                   runner={"calls": 0, "repair_rounds": 0, "inner_codes": {}})

    def test_a_fresh_file_is_claimed_before_a_pass_two_file_and_a_set_aside_file_is_never_offered_again(self):
        first = self.claim()
        self.flag_first(first)
        second = self.claim()
        self.assertEqual(second.rel, self.other)
        tasks.finish(second.record.task_id, HOLDER, {}, path=self.database)
        again = self.claim()
        self.assertEqual((again.rel, again.record.detail["pass"], again.packet["action"]), (self.rel, 2, "repair"))
        tasks.set_aside(again.record.task_id, HOLDER, {"outcome": "units-set-aside"}, path=self.database)
        self.assertIsNone(tasks.claim(CAMPAIGN, HOLDER, lease_seconds=60.0, path=self.database))
        counted = tasks.counts(CAMPAIGN, path=self.database)
        self.assertEqual((counted["by_state"]["set_aside"], counted["pass_two_files"]), (1, {"set_aside": 1}))

    def test_pass_two_accepts_the_repaired_unit_and_finishes_the_file(self):
        first = self.claim()
        self.flag_first(first)
        tasks.finish(self.claim().record.task_id, HOLDER, {}, path=self.database)
        second = self.claim()
        self.assertEqual(second.record.detail["pass"], 2)
        self.assertEqual([item["span_id"] for item in second.packet["rejection"]["findings"]], ["b"])
        self.verdicts.append(None)
        self.executor._resolve_task(Mock(), second, self.terminal("b"))
        row = self.row(second.record.task_id)
        self.assertEqual((row.state, row.verdicts, row.patches), ("done", 1, patches("b")))
        self.assertEqual(self.output.read_bytes(), b"authored\n")
        self.assertEqual(self.states(second.record.task_id), [
            (self.ids[0], "accepted", [], 2, 1), (self.ids[1], "accepted", [], 2, 2),
            (self.ids[2], "accepted", [], 2, 1)])
        self.assertEqual(self.verified[-1], patches("b"))

    def test_a_unit_refused_again_with_the_same_codes_is_set_aside_and_the_task_is_final_until_reprocessed(self):
        first = self.claim()
        self.flag_first(first)
        tasks.finish(self.claim().record.task_id, HOLDER, {}, path=self.database)
        second = self.claim()
        self.verdicts.append([finding("b", "X")])
        client = Mock()
        self.executor._resolve_task(client, second, self.terminal("b"))
        client.submit_task.assert_not_called()
        row = self.row(second.record.task_id)
        self.assertEqual((row.state, row.verdicts), ("set_aside", 2))
        self.assertEqual(row.detail["rejection"]["units"], [self.ids[1]])
        self.assertEqual(self.states(second.record.task_id), [
            (self.ids[0], "accepted", [], 2, 1), (self.ids[1], "set_aside", ["X"], 2, 2),
            (self.ids[2], "accepted", [], 2, 1)])
        self.record_result.assert_called_with(second, "rejected", findings=["b:X:X on b"], attempt_count=1,
                                              verdicts=2, set_aside=True,
                                              units={"accepted": 2, "flagged": 0, "set_aside": 1},
                                              runner={"calls": 0, "repair_rounds": 0, "inner_codes": {}})
        self.assertIsNone(tasks.claim(CAMPAIGN, HOLDER, lease_seconds=60.0, path=self.database))
        [event] = records.recent_events(CAMPAIGN, kinds=("task-set-aside",), path=self.database)
        self.assertEqual(event["detail"]["rejection"]["outcome"], "units-set-aside")
        returned = tasks.reprocess(CAMPAIGN, self.rel, reason="source fixed", path=self.database)
        self.assertEqual(returned["previous"]["state"], "set_aside")
        fresh = self.row(second.record.task_id)
        self.assertEqual((fresh.state, fresh.verdicts, "pass" in (fresh.detail or {})), ("ready", 0, False))
        self.assertEqual(units.listing(second.record.task_id, path=self.database), [])

    def test_a_unit_refused_with_other_codes_repairs_again_within_the_claim_until_the_limit(self):
        first = self.claim()
        self.flag_first(first)
        tasks.finish(self.claim().record.task_id, HOLDER, {}, path=self.database)
        second = self.claim()
        self.verdicts.extend([[finding("b", "Y")], [finding("b", "Z")], [finding("b", "Y")]])
        client = Mock()
        client.wait_task.side_effect = [self.terminal("b"), self.terminal("b")]
        self.executor._resolve_task(client, second, self.terminal("b"))
        self.assertEqual(client.submit_task.call_count, 2)
        submitted = client.submit_task.call_args_list[0].args[1]
        self.assertEqual((submitted["action"], [item["span_id"] for item in submitted["rejection"]["findings"]]),
                         ("repair", ["b"]))
        row = self.row(second.record.task_id)
        self.assertEqual((row.state, row.detail["rejection"]["attempt_count"]), ("set_aside", 3))
        self.assertEqual(self.states(second.record.task_id)[1], (self.ids[1], "set_aside", ["Y"], 2, 4))
        self.assertEqual(len(rejection_retention.read_records(self.campaign, rels=[self.rel], issues=[])), 4)

    def test_a_cross_unit_finding_in_pass_two_flags_an_accepted_unit_and_repairs_it(self):
        first = self.claim()
        self.flag_first(first)
        tasks.finish(self.claim().record.task_id, HOLDER, {}, path=self.database)
        second = self.claim()
        self.verdicts.extend([[finding("c", "RUN")], None])
        client = Mock()
        client.wait_task.return_value = self.terminal("b", "c")
        self.executor._resolve_task(client, second, self.terminal("b"))
        submitted = client.submit_task.call_args.args[1]
        self.assertEqual([item["span_id"] for item in submitted["rejection"]["findings"]], ["c"])
        self.assertEqual(scope_ids(submitted, ["c"]), ["c"])
        self.assertEqual(self.row(second.record.task_id).state, "done")
        self.assertEqual([item[1] for item in self.states(second.record.task_id)], ["accepted"] * 3)

    def test_a_file_level_finding_keeps_the_whole_file_rejection(self):
        task = self.claim()
        self.verdicts.extend([[finding(None, "ENC")], [finding(None, "ENC")]])
        client = Mock()
        client.wait_task.return_value = self.terminal()
        self.executor._resolve_task(client, task, self.terminal())
        row = self.row(task.record.task_id)
        self.assertEqual((row.state, row.verdicts, "pass" in row.detail), ("ready", 1, False))
        self.assertEqual(units.listing(task.record.task_id, path=self.database), [])
        self.assertEqual(self.record_result.call_args.args, (task, "rejected"))
        self.assertTrue(self.record_result.call_args.kwargs["repeated"])

    def test_counts_status_and_listing_show_the_units(self):
        first = self.claim()
        self.flag_first(first)
        counted = tasks.counts(CAMPAIGN, path=self.database)
        self.assertEqual((counted["units"], counted["pass_two_files"]),
                         ({"accepted": 2, "flagged": 1, "set_aside": 0}, {"ready": 1}))
        standing = status.campaign_status(CAMPAIGN, path=self.database)
        assert standing is not None
        self.assertEqual((standing["units"], standing["pass_two_files"]),
                         ({"accepted": 2, "flagged": 1, "set_aside": 0}, {"ready": 1}))
        narrowed = status.campaign_status(CAMPAIGN, shard=1, path=self.database)
        assert narrowed is not None
        self.assertEqual(narrowed["units"]["flagged"], 0)
        [entry] = [item for item in campaigns.known(path=self.database) if item["id"] == CAMPAIGN]
        self.assertEqual((entry["units"], entry["pass_two_files"]), ({"accepted": 2, "flagged": 1, "set_aside": 0}, 1))
        self.assertEqual(units.file_counts(first.record.task_id, path=self.database),
                         {"accepted": 2, "flagged": 1, "set_aside": 0})
        shown = io.StringIO()
        with redirect_stdout(shown):
            _engine_listing([entry], {})
        lines = shown.getvalue().splitlines()
        self.assertIn("2 accepted, 1 flagged, 0 set aside; 1 files in pass two", lines[1])
        quiet = io.StringIO()
        with redirect_stdout(quiet):
            _engine_listing([{**entry, "units": {"accepted": 0, "flagged": 0, "set_aside": 0}}], {})
        self.assertEqual(len(quiet.getvalue().splitlines()), 1)


class SchemaAdditionTests(unittest.TestCase):
    def test_a_database_at_the_current_version_gains_the_units_table_on_open(self):
        work_root = test_settings.WORK_ROOT
        work_root.mkdir(parents=True, exist_ok=True)
        temporary = tempfile.TemporaryDirectory(prefix="additions-", dir=work_root)
        self.addCleanup(temporary.cleanup)
        database = Path(temporary.name) / "reprose.db"
        opened = connection.connect(database)
        opened.execute("DROP TABLE units")
        opened.close()
        raw = sqlite3.connect(database)
        self.assertEqual(raw.execute("SELECT name FROM sqlite_master WHERE name LIKE 'units%'").fetchall(), [])
        raw.close()
        reopened = connection.connect(database)
        names = sorted(row[0] for row in reopened.execute(
            "SELECT name FROM sqlite_master WHERE name LIKE 'units%'").fetchall())
        version = reopened.execute("PRAGMA user_version").fetchone()[0]
        reopened.close()
        self.assertEqual((names, version), (["units", "units_by_campaign"], 1))


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "filesystem",
    "subjects": [
        "kaizen_components.reprose_engine.coordination.task_execution",
        "kaizen_components.reprose_engine.coordination.unit_passes",
        "kaizen_components.reprose_engine.database.campaigns",
        "kaizen_components.reprose_engine.database.connection",
        "kaizen_components.reprose_engine.database.status",
        "kaizen_components.reprose_engine.database.tasks",
        "kaizen_components.reprose_engine.database.units",
        "kaizen_components.manage.engine_service",
    ],
}


if __name__ == "__main__":
    unittest.main()
