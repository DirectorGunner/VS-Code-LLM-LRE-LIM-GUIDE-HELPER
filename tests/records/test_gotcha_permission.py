"""The owner's permission gate on the SAVMI runner: a GOTCHA is created or revised only after an explicit affirmative is read from
standard input, every other answer refuses with the denial and writes nothing, a payload the writer cannot admit is
refused without asking, and the leaves around the gate read no standard input at all."""

import io
import json
import os
import re
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout, suppress
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

from records_fixture import ROOT, RecordsFixture
from kaizen_components import db
from kaizen_components import glld_promotion
from kaizen_components.manage import gotcha_purge
from kaizen_components import planning_support
from kaizen_components import task_records
import kaizen_components.adapt.learning_records as adapt_learning_records
import kaizen_components.manage.gotcha_records as manage_gotcha_records
import kaizen_components.verify.learned_records as verify_learned_records
from kaizen_components.savmi.catalogue import using_language, word
from kaizen_components.savmi.runner import savmi_main

HASH = "a" * 64
STAMP = "2026-09-01T00:00:00+00:00"
GOTCHA = {"learned_id": "ld_1", "title": "Pitfall", "summary": "Avoid the pitfall.", "body": "How the pitfall is avoided."}
LEARNING = {"title": "Observed problem", "summary": "The command failed.", "body": "Detail of the failure.",
            "category": "environment", "priority": "high", "surfaced_by_command": "kaizen.py verify test run",
            "exit_code": 1, "error_excerpt": "boom", "repro": "run the command"}
PERMISSION_DENIED = "DENIED_GOTCHA_OWNER_PERMISSION_NOT_CONFIRMED"


class NoStandardInput:
    """Standard input that fails the test when anything reads it."""

    def readline(self):
        raise AssertionError("standard input was read")


class GotchaPermissionChecks(unittest.TestCase):
    def setUp(self):
        self.enterContext(using_language("english"))
        self.fixture = RecordsFixture(
                           db,
                           planning_support,
                           adapt_learning_records,
                           manage_gotcha_records,
                           task_records,
                           glld_promotion,
                           verify_learned_records,
                           gotcha_purge,
                       )
        self.addCleanup(self.fixture.close)
        self.enterContext(patch.object(task_records, "capture_git_state", lambda: ("abc", 0)))
        fixture_root = os.environ.get("KAIZEN_TEST_FIXTURE_ROOT")
        if fixture_root:
            allocation = Path(fixture_root)
        else:
            allocation = ROOT / "work" / (datetime.now(timezone.utc).strftime("%Y%m%d%H%M") + "_records_gotcha_permission")

            def remove_empty_allocation():
                with suppress(OSError):
                    allocation.rmdir()

            self.addCleanup(remove_empty_allocation)
        allocation.mkdir(parents=True, exist_ok=True)
        temporary = tempfile.TemporaryDirectory(dir=allocation, prefix="case-")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.fixture.execute(
            "INSERT INTO learning (id, created_at, updated_at, scope, status, title, summary, body, source_command, "
            "writer_role, artifact_ids_json, content_hash, current_revision_id, category, priority) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            ("l_1", STAMP, STAMP, "kaizen", "active", "Problem", "Summary.", "Body.", "adapt learning create",
             "agent", "[]", HASH, "lr_1", "behavior", "normal"))
        self.fixture.execute(
            "INSERT INTO learned (id, created_at, updated_at, scope, status, title, summary, body, source_command, "
            "writer_role, artifact_ids_json, source_learning_id, content_hash, current_revision_id) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            ("ld_1", STAMP, STAMP, "kaizen", "active", "Lesson", "Summary.", "Body.", "verify learned create",
             "agent", "[]", "l_1", HASH, "ldr_1"))
        self.fixture.db.commit()

    def payload(self, name, body):
        path = self.root / f"{name}.json"
        path.write_text(json.dumps(body), encoding="utf-8", newline="\n")
        return str(path)

    def invoke(self, argv, stdin):
        """Run one argv through the runner with standard input replaced; returns exit code, stdout, stderr."""
        out, err = io.StringIO(), io.StringIO()
        with patch.object(sys, "stdin", stdin), redirect_stdout(out), redirect_stderr(err):
            code = savmi_main(argv)
        return code, out.getvalue(), err.getvalue()

    def create(self, answer):
        argv = ["manage", "gotcha", "create", "--input_json", self.payload("gotcha", GOTCHA), "--output_json"]
        return self.invoke(argv, io.StringIO(answer))

    def count(self, table):
        return self.fixture.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]

    @staticmethod
    def after_prompt(err):
        """The prompt line and the JSON denial the runner wrote after it."""
        prompt, _, rest = err.partition("\n")
        return prompt, json.loads(rest)

    def test_create_with_yes_writes_one_gotcha(self):
        code, out, err = self.create("yes\n")
        self.assertEqual(code, 0, err)
        result = json.loads(out)
        self.assertEqual((result["status"], result["source_learned_id"]), ("OK", "ld_1"))
        self.assertTrue(result["id"].startswith("got_"))
        self.assertEqual(err, word("prompt.gotcha.create", affirmative="yes", negative="no") + "\n")
        self.assertEqual([row[0] for row in self.fixture.execute("SELECT id FROM gotcha")], [result["id"]])
        self.assertEqual(self.count("gotcha_revision"), 1)

    def test_create_refuses_every_answer_but_yes_and_writes_nothing(self):
        for answer in ("no\n", "\n", ""):
            with self.subTest(answer=answer):
                code, out, err = self.create(answer)
                self.assertEqual(code, 2)
                self.assertEqual(out, "")
                prompt, denied = self.after_prompt(err)
                self.assertEqual(prompt, word("prompt.gotcha.create", affirmative="yes", negative="no"))
                self.assertEqual((denied["status"], denied["code"], denied["action"], denied["exit_code"]),
                                 ("DENIED", PERMISSION_DENIED, "create", 2))
                self.assertEqual(denied["required_action"],
                                 word("deny.gotcha_permission_not_confirmed", action="create", affirmative="yes"))
        self.assertEqual((self.count("gotcha"), self.count("gotcha_revision")), (0, 0))

    def test_create_refuses_an_unadmitted_payload_without_asking(self):
        body = {key: value for key, value in GOTCHA.items() if key != "learned_id"}
        argv = ["manage", "gotcha", "create", "--input_json", self.payload("gotcha", body), "--output_json"]
        code, out, err = self.invoke(argv, NoStandardInput())
        self.assertEqual((code, out), (2, ""))
        self.assertEqual(json.loads(err)["code"], "DENIED_ID_REQUIRED")
        self.assertEqual(self.count("gotcha"), 0)

    def test_revise_asks_then_updates(self):
        created = json.loads(self.create("yes\n")[1])
        revise = ["manage", "gotcha", "revise", "--id", created["id"],
                  "--input_json", self.payload("revise", {"status": "resolved"}), "--output_json"]
        code, out, err = self.invoke(revise, io.StringIO("no\n"))
        self.assertEqual((code, out), (2, ""))
        prompt, denied = self.after_prompt(err)
        self.assertEqual(prompt, word("prompt.gotcha.revise", affirmative="yes", negative="no"))
        self.assertEqual((denied["code"], denied["action"]), (PERMISSION_DENIED, "revise"))
        self.assertEqual(self.count("gotcha_revision"), 1)
        code, out, err = self.invoke(revise, io.StringIO("yes\n"))
        self.assertEqual(code, 0, err)
        result = json.loads(out)
        self.assertEqual((result["status"], result["revision_number"]), ("OK", 2))
        self.assertEqual(self.fixture.execute("SELECT status FROM gotcha").fetchone()[0], "resolved")
        unadmitted = ["manage", "gotcha", "revise", "--id", created["id"],
                      "--input_json", self.payload("unadmitted", {"status": "completed"}), "--output_json"]
        code, out, err = self.invoke(unadmitted, NoStandardInput())
        self.assertEqual((code, out), (2, ""))
        self.assertEqual(json.loads(err)["code"], "DENIED_STATUS_INVALID")
        self.assertEqual(self.count("gotcha_revision"), 2)

    def test_spanish_affirmative_creates_and_revises_without_changing_record_identity(self):
        with using_language("spanish"):
            code, out, err = self.create(" si\u0301 \n")
            self.assertEqual(code, 0, err)
            created = json.loads(out)
            self.assertEqual((created["status"], created["source_learned_id"]), ("OK", "ld_1"))
            self.assertIn("sí o no", err)
            self.assertIn("también se acepta yes", err)
            argv = ["gestionar", "precaución", "revisar", "--id", created["id"],
                    "--entrada_json", self.payload("spanish-revise", {"estatus": "resuelto"}), "--salida_json"]
            code, out, err = self.invoke(argv, io.StringIO("SÍ\n"))
            self.assertEqual(code, 0, err)
            self.assertEqual(json.loads(out)["revision_number"], 2)
            self.assertEqual(self.fixture.execute("SELECT status FROM gotcha").fetchone()[0], "resolved")
            self.assertEqual((self.count("gotcha"), self.count("gotcha_revision")), (1, 2))

    def test_spanish_nonaffirmative_refuses_and_writes_no_records(self):
        with using_language("spanish"):
            for answer in ("no\n", "si\n", "yes please\n", "\n", ""):
                with self.subTest(answer=answer):
                    code, out, err = self.create(answer)
                    self.assertEqual((code, out), (2, ""))
                    prompt, denied = self.after_prompt(err)
                    self.assertIn("sí o no", prompt)
                    self.assertEqual((denied["code"], denied["action"], denied["exit_code"]),
                                     (PERMISSION_DENIED, "create", 2))
                    self.assertIn("crear", denied["required_action"])
                    self.assertIn("responda sí", denied["required_action"])
        self.assertEqual((self.count("gotcha"), self.count("gotcha_revision")), (0, 0))

    def test_confirmation_reads_one_line_and_accepts_only_admitted_aliases(self):
        from kaizen_components.denials import KaizenDenied
        from kaizen_components.manage.gotcha_permission import confirm_owner_permission

        with using_language("spanish"):
            for action in ("create", "revise"):
                for answer in ("yes\n", " YES \n", "sí\n", "SI\u0301\n"):
                    with self.subTest(action=action, answer=answer):
                        stream = io.StringIO(answer + "unread\n")
                        with patch.object(sys, "stdin", stream), redirect_stderr(io.StringIO()):
                            confirm_owner_permission(action)
                        self.assertEqual(stream.readline(), "unread\n")
        with patch.object(sys, "stdin", io.StringIO("sí\n")), redirect_stderr(io.StringIO()):
            with self.assertRaises(KaizenDenied) as caught:
                confirm_owner_permission("create")
        self.assertEqual(caught.exception.code, PERMISSION_DENIED)

    def test_learning_create_and_gotcha_purge_read_no_standard_input(self):
        argv = ["adapt", "learning", "create", "--input_json", self.payload("learning", LEARNING), "--output_json"]
        code, out, err = self.invoke(argv, NoStandardInput())
        self.assertEqual(code, 0, err)
        learning = json.loads(out)
        self.assertTrue(learning["id"].startswith("l_"))
        row = self.fixture.execute(
            "SELECT category, priority, surfaced_by_command, exit_code, error_excerpt, repro, commit_sha, commit_dirty, "
            "source_command FROM learning WHERE id = ?", (learning["id"],)).fetchone()
        self.assertEqual(row, ("environment", "high", "kaizen.py verify test run", 1, "boom", "run the command",
                               "abc", 0, "adapt learning create"))
        created = json.loads(self.create("yes\n")[1])
        purge = ["manage", "gotcha", "purge", "--input_json", self.payload("purge", {"gotcha_ids": [created["id"]]}),
                 "--output_json"]
        code, out, err = self.invoke(purge, NoStandardInput())
        self.assertEqual(code, 0, err)
        self.assertEqual(json.loads(out)["purged"], [created["id"]])
        self.assertEqual((self.count("gotcha"), self.count("gotcha_revision"), self.count("learned")), (0, 0, 1))

    def test_removed_verbs_are_unknown_leaves(self):
        for argv in (["adapt", "gotcha", "create"], ["adapt", "gotcha", "revise"], ["adapt", "gotcha", "purge"],
                     ["adapt", "gotcha", "promote"], ["adapt", "learning", "attempt"],
                     ["adapt", "learning", "complete"], ["adapt", "learning", "reopen"]):
            with self.subTest(argv=argv):
                code, out, err = self.invoke([*argv, "--output_json"], NoStandardInput())
                self.assertEqual((code, out), (2, ""))
                self.assertEqual(json.loads(err)["code"], "DENIED_UNKNOWN_VERB")

    def test_help_renders_for_the_lesson_areas(self):
        cases = ((["adapt", "gotcha", "--help"], ("search", "return"), ("create", "revise", "purge", "promote")),
                 (["manage", "gotcha", "--help"], ("create", "revise", "purge"), ("promote",)),
                 (["adapt", "learning", "--help"], ("create", "revise"), ("attempt", "complete", "reopen")),
                 (["verify", "learned", "--help"], ("create", "trace"), ()))
        for argv, present, absent in cases:
            with self.subTest(argv=argv):
                code, out, err = self.invoke(argv, NoStandardInput())
                self.assertEqual((code, err), (0, ""))
                for verb in present:
                    self.assertIsNotNone(re.search(rf"^\s*{verb}\b", out, re.M), verb)
                for verb in absent:
                    self.assertIsNone(re.search(rf"^\s*{verb}\b", out, re.M), verb)


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core",
    "subjects": [
        'kaizen_components.glld_promotion', 'kaizen_components.manage.gotcha_records', 'kaizen_components.verify.learned_records',
        "kaizen_components.manage.gotcha_permission",
        "kaizen_components.manage.gotcha_purge",
        'kaizen_components.adapt.service', 'kaizen_components.savmi.lifecycle_reads', 'kaizen_components.savmi.request',
        "kaizen_components.savmi.catalogue",
        "kaizen_components.savmi.contract",
        "kaizen_components.savmi.help_text",
        'kaizen_components.manage.service', 'kaizen_components.savmi.service_errors',
        "kaizen_components.savmi.parser",
        "kaizen_components.savmi.runner",
        'kaizen_components.adapt.learning_records', 'kaizen_components.manage.gotcha_records', 'kaizen_components.task_records',
    ],
    "effect": "database",
}
