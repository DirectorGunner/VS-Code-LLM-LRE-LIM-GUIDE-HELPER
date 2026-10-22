"""Reprocessing returns a finished, set-aside or skipped file's author task to ready and keeps its previous result as an
event. Inspection writes nothing; a clean completion, a held or waiting file and an inexact or unregistered relation
refuse; and the campaign command keeps its machine contract, also with replaced wording. Each test owns a campaign
whose folders and campaign database lie in its own fixture folder."""

from __future__ import annotations

from contextlib import redirect_stderr, redirect_stdout
from hashlib import sha256
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from tests.reprose import campaign_fixture
from kaizen_components.message_display import render_error
from kaizen_components.reprose_engine import campaign_init, serialization
from kaizen_components.reprose_engine.analysis import rejection_replay
from kaizen_components.reprose_engine.campaign import (
    campaign_commands, campaign_language, configuration, reprocessing, reprocessing_text, submission,
)
from kaizen_components.reprose_engine.database import connection, records, tasks
from kaizen_components.savmi import catalogue

SOURCE = b"```cpp\nint source();\n```\n"
CHANGED = SOURCE.replace(b"int source();", b"int changed();")
HOLDER = tasks.holder_for("fixture-controller", 0)
MISMATCH = "completion_sha256_does_not_match_the_current_completion_record"


class ReprocessingTests(unittest.TestCase):
    def setUp(self) -> None:
        temporary = tempfile.TemporaryDirectory(dir=os.environ["KAIZEN_TEST_FIXTURE_ROOT"], prefix="reprocessing-")
        self.addCleanup(temporary.cleanup)
        self.base = Path(temporary.name).resolve()
        self.source = self.base / "source"
        self.source.mkdir()
        (self.source / "sample.md").write_bytes(SOURCE)
        pair, _ = campaign_fixture.initialize(self, self.base, self.source)
        self.campaign = configuration.load_campaign(pair.campaign_folder / "campaign.json")
        self.campaign_id = pair.campaign_id
        self.database = connection.database_path()
        self.database.relative_to(self.base)
        self.rel = "fixture/sample.md"

    def integrate(self) -> dict:
        """Finish the file's author task through integration with an empty patch set, and return its record."""

        patches = self.campaign.root / "submissions" / "candidate.json"
        patches.parent.mkdir(parents=True, exist_ok=True)
        patches.write_bytes(serialization.canonical_bytes({"patches": []}))
        submission.integrate_submission(self.campaign, self.rel, patches, None)
        record = self.task().result
        self.working = self.campaign.root / record["working_path"]
        return record

    def task(self) -> tasks.Task:
        found = tasks.find(self.campaign_id, self.rel, path=self.database)
        assert found is not None
        return found

    def digest(self) -> str:
        return reprocessing.record_sha256(self.task().result)

    def state(self) -> tuple:
        """The campaign's task rows and events, everything reprocessing may write."""

        with connection.reading(self.database) as db:
            rows = [dict(row) for row in db.execute(
                "SELECT * FROM tasks WHERE campaign_id = ? ORDER BY task_id", (self.campaign_id,)).fetchall()]
            events = [dict(row) for row in db.execute(
                "SELECT * FROM events WHERE campaign_id = ? ORDER BY event_id", (self.campaign_id,)).fetchall()]
        return rows, events

    def files(self) -> dict:
        """Every fixture file outside db/, where a read may checkpoint the database's write-ahead log."""

        return {path.relative_to(self.base).as_posix(): path.read_bytes() for path in sorted(self.base.rglob("*"))
                if path.is_file() and path.relative_to(self.base).parts[0] != "db"}

    def rendered_only(self, raw: bytes) -> None:
        """Write raw as the accepted output and bind the completion record to it, so the record checks out, and
        clear the row's patches, as a finished row without patches holds, so the replay recovers them from raw."""

        record = dict(self.task().result)
        self.working.write_bytes(raw)
        record.update(rendered_sha256=sha256(raw).hexdigest(), rendered_bytes=len(raw))
        with connection.transaction(self.database) as db:
            db.execute("UPDATE tasks SET result = ?, patches = NULL WHERE campaign_id = ?",
                       (connection.encode(record), self.campaign_id))

    def refused(self, key: str, *, rel: str | None = None, **options) -> reprocessing.ReprocessingError:
        """Assert that reprocessing refuses with the canonical text of key and writes nothing."""

        rel = self.rel if rel is None else rel
        before = self.state()
        with self.assertRaises(reprocessing.ReprocessingError) as refused:
            reprocessing.reprocess(self.campaign, rel, **options)
        self.assertEqual(str(refused.exception), reprocessing_text.TEXT[key].format(rel=rel))
        self.assertEqual(self.state(), before)
        return refused.exception

    def command(self, *arguments: str) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = campaign_commands.main(list(arguments))
        return code, out.getvalue(), err.getvalue()

    def reprocess_arguments(self, *extra: str) -> list[str]:
        return ["--campaign", str(self.campaign.config_path), "reprocess", "--rel", self.rel, *extra]

    def reprocessed_events(self) -> list[dict]:
        return records.recent_events(self.campaign_id, kinds=("task-reprocessed",), path=self.database)

    def test_a_clean_completion_is_refused(self) -> None:
        self.integrate()
        for apply in (False, True):
            with self.subTest(apply=apply):
                self.refused("reprocessing_requires_a_fresh_rejection_or_an_invalid_record",
                             completion_sha256=self.digest(), apply=apply)
        self.assertEqual(self.task().state, "done")

    def test_an_invalid_record_is_inspected_without_writes_then_returned_by_its_digest(self) -> None:
        self.integrate()
        self.working.write_bytes(CHANGED)
        record, digest = self.task().result, self.digest()
        before_state, before_files = self.state(), self.files()
        inspected = reprocessing.reprocess(self.campaign, self.rel)
        self.assertEqual((inspected["state"], inspected["applied"], inspected["previous_state"]),
                         ("prepared", False, "done"))
        self.assertEqual(inspected["reason"]["completion_sha256"], digest)
        self.assertIn("rendered binding drifted", inspected["reason"]["invalid_record"])
        self.assertEqual((self.state(), self.files()), (before_state, before_files))
        required = self.refused("a_finished_file_needs_its_completion_sha256", apply=True)
        with catalogue.using_language("spanish"):
            self.assertIn("--sha256-de-finalización", render_error(required))
        self.refused(MISMATCH, completion_sha256="0" * 64, apply=True)
        applied = reprocessing.reprocess(self.campaign, self.rel, completion_sha256=digest, apply=True)
        self.assertEqual((applied["state"], applied["applied"], applied["task_id"]),
                         ("ready", True, inspected["task_id"]))
        task = self.task()
        self.assertEqual((task.state, task.verdicts, task.result, task.patches), ("ready", 0, None, None))
        [event] = self.reprocessed_events()
        self.assertEqual(event["task_id"], task.task_id)
        previous = event["detail"]["previous"]
        self.assertEqual((previous["state"], previous["result"]), ("done", record))
        self.assertEqual(self.files(), before_files)

    def test_a_fresh_rejection_of_a_valid_record_returns_the_file(self) -> None:
        self.integrate()
        self.rendered_only(CHANGED)
        replay = rejection_replay.replay_accepted(self.campaign, rels=(self.rel,), database=self.database)
        self.assertEqual((replay["checked"], len(replay["regressed"]), replay["errors"], replay["skipped"]),
                         (1, 1, [], []))
        self.assertEqual(replay["regressed"][0]["blocking_findings"][0]["code"], "ACCEPTED_PROTECTED_LINE_CHANGED")
        digest = self.digest()
        inspected = reprocessing.reprocess(self.campaign, self.rel)
        self.assertEqual((inspected["reason"]["completion_sha256"], inspected["reason"]["findings"]["rel"]),
                         (digest, self.rel))
        self.assertNotIn("invalid_record", inspected["reason"])
        for changed in ({"errors": [{"rel": self.rel, "error": "uncertain"}]},
                        {"checked": 0, "regressed": [], "skipped": [{"rel": self.rel, "reason": "uncertain"}]}):
            with self.subTest(changed=changed), \
                    patch.object(rejection_replay, "replay_accepted", return_value={**replay, **changed}):
                self.refused("reprocessing_requires_a_fresh_rejection_or_an_invalid_record",
                             completion_sha256=digest, apply=True)
        self.assertEqual(reprocessing.reprocess(self.campaign, self.rel, completion_sha256=digest, apply=True)["state"],
                         "ready")
        self.assertEqual(self.task().state, "ready")

    def test_a_set_aside_or_skipped_file_returns_without_a_digest(self) -> None:
        claimed = tasks.claim(self.campaign_id, HOLDER, lease_seconds=600, path=self.database)
        assert claimed is not None
        tasks.set_aside(claimed.task_id, HOLDER, {"code": "PACKET_UNAVAILABLE"}, path=self.database)
        self.assertEqual(reprocessing.reprocess(self.campaign, self.rel)["reason"],
                         {"state": "set_aside", "verdicts": 2})
        self.assertEqual(reprocessing.reprocess(self.campaign, self.rel, apply=True)["state"], "ready")
        with connection.transaction(self.database) as db:
            self.assertEqual(tasks.skip(db, self.campaign_id, reason="fixture"), 1)
        self.assertEqual(reprocessing.reprocess(self.campaign, self.rel)["reason"], {"state": "skipped", "verdicts": 0})
        self.assertEqual(reprocessing.reprocess(self.campaign, self.rel, apply=True)["state"], "ready")
        task = self.task()
        self.assertEqual((task.state, task.verdicts, task.detail), ("ready", 0, None))
        skipped, set_aside = [event["detail"]["previous"] for event in self.reprocessed_events()]
        self.assertEqual((skipped["state"], set_aside["state"], set_aside["verdicts"]), ("skipped", "set_aside", 2))
        self.assertEqual(set_aside["detail"], {"rejection": {"code": "PACKET_UNAVAILABLE"}})

    def test_a_waiting_or_held_file_and_an_inexact_or_unregistered_relation_refuse(self) -> None:
        self.refused("reprocessing_has_nothing_to_return_rel", apply=True)
        for rel in ("fixture/./sample.md", "fixture/missing.md"):
            with self.subTest(rel=rel):
                self.refused("reprocessing_requires_an_exact_manifest_relation", rel=rel, apply=True)
        tasks.claim(self.campaign_id, HOLDER, lease_seconds=600, path=self.database)
        self.refused("cannot_reprocess_a_file_a_worker_holds_rel", apply=True)
        other = campaign_fixture.allocate(self, self.base, "unregistered_campaign_run")
        campaign_init.initialize(self.source, "fixture", other.campaign_folder, other.work_folder)
        unregistered = configuration.load_campaign(other.campaign_folder / "campaign.json")
        with self.assertRaises(reprocessing.ReprocessingError) as refused:
            reprocessing.reprocess(unregistered, self.rel)
        self.assertEqual(str(refused.exception), f"the campaign database has no author task for {self.rel}")

    def test_a_database_failure_is_a_typed_refusal(self) -> None:
        with patch.object(tasks, "find", side_effect=connection.DatabaseError("campaign database is locked")):
            with self.assertRaises(reprocessing.ReprocessingError) as refused:
                reprocessing.reprocess(self.campaign, self.rel)
        self.assertEqual(str(refused.exception), "reprocessing authority unavailable: campaign database is locked")

    def test_the_command_inspects_without_writes_and_refuses_with_its_error_contract(self) -> None:
        self.integrate()
        self.working.write_bytes(CHANGED)
        digest = self.digest()
        before_state, before_files = self.state(), self.files()
        code, out, err = self.command(*self.reprocess_arguments("--completion-sha256", digest))
        self.assertEqual((code, json.loads(out)["state"], err), (0, "prepared", ""))
        self.assertEqual((self.state(), self.files()), (before_state, before_files))
        code, out, err = self.command(*self.reprocess_arguments("--completion-sha256", "0" * 64))
        message = reprocessing_text.TEXT[MISMATCH]
        self.assertEqual(code, configuration.EXIT_ERROR)
        self.assertEqual(json.loads(out), {"schema_version": configuration.SCHEMA_VERSION, "kind": "reprose-lean-error",
                                           "error": message})
        self.assertEqual(err, f"reprose: {message}\n")
        with patch.object(tasks, "find", side_effect=connection.DatabaseError("campaign database is locked")):
            code, out, err = self.command(*self.reprocess_arguments())
        self.assertEqual((code, json.loads(out)["kind"]), (configuration.EXIT_ERROR, "reprose-lean-error"))
        self.assertIn("reprocessing authority unavailable", err)
        self.assertEqual(self.state(), before_state)
        code, out, err = self.command(*self.reprocess_arguments("--completion-sha256", digest, "--apply"))
        self.assertEqual((code, json.loads(out)["state"], err), (0, "ready", ""))
        self.assertEqual(self.task().state, "ready")

    def test_replaced_wording_keeps_the_machine_contract(self) -> None:
        self.integrate()
        self.working.write_bytes(CHANGED)
        help_words = {"campaign.help.reprocess": "Inspection locale", "campaign.help.flag.completion-sha256":
                      "Empreinte exacte", "campaign.help.flag.apply": "Retour local"}
        original = campaign_language.word

        def word(key, **values):
            return help_words[key] if key in help_words else original(key, **values)

        before = self.state(), self.files()
        with patch.dict(reprocessing_text.TEXT, {MISMATCH: "Empreinte refusee"}), \
                patch.object(campaign_language, "word", side_effect=word):
            for arguments, expected in ((["--help"], ["Inspection locale"]),
                                        (["reprocess", "--help"], ["Empreinte exacte", "Retour local"])):
                code, out, err = self.command(*arguments)
                self.assertEqual((code, err), (0, ""))
                for value in expected:
                    self.assertIn(value, out)
            code, out, err = self.command(*self.reprocess_arguments("--completion-sha256", "0" * 64))
        self.assertEqual(code, configuration.EXIT_ERROR)
        self.assertEqual(json.loads(out), {"schema_version": configuration.SCHEMA_VERSION, "kind": "reprose-lean-error",
                                           "error": "Empreinte refusee"})
        self.assertEqual(err, "reprose: Empreinte refusee\n")
        self.assertEqual((self.state(), self.files()), before)

    def test_a_replaced_refusal_keeps_the_file_it_names(self) -> None:
        tasks.claim(self.campaign_id, HOLDER, lease_seconds=600, path=self.database)
        key = "cannot_reprocess_a_file_a_worker_holds_rel"
        with patch.dict(reprocessing_text.TEXT, {key: "Relation active: {rel}"}):
            with self.assertRaises(reprocessing.ReprocessingError) as refused:
                reprocessing.reprocess(self.campaign, self.rel, apply=True)
        self.assertEqual(str(refused.exception), f"Relation active: {self.rel}")


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "filesystem",
    "subjects": [
        "kaizen_components.reprose_engine.campaign.reprocessing",
        "kaizen_components.reprose_engine.campaign.reprocessing_text",
        "kaizen_components.reprose_engine.campaign.campaign_commands",
        "kaizen_components.reprose_engine.campaign.campaign_language",
        "kaizen_components.reprose_engine.campaign.completion_catalog",
        "kaizen_components.reprose_engine.analysis.rejection_replay",
        "kaizen_components.reprose_engine.database.tasks",
    ],
}


if __name__ == "__main__":
    unittest.main()
