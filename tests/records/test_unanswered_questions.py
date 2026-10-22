"""Open-question snapshots, terminal pagination, and exclusive report exports."""

from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime, timezone
import hashlib
import io
import json
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from records_fixture import RecordsFixture, plan_payload
from kaizen_components import configuration_settings, db, goal_records, paths, program_records
from kaizen_components import plan_aggregate_records as plans
import kaizen_components.adapt.completion_authority as completion_authority
import kaizen_components.adapt.goal_lifecycle as goal_lifecycle
import kaizen_components.adapt.plan_lifecycle as plan_lifecycle
import kaizen_components.adapt.program_lifecycle as program_lifecycle
from kaizen_components.denials import KaizenDenied
from kaizen_components.output import emit, emit_error
from kaizen_components.savmi import catalogue, parser
from kaizen_components.scope import goal_authoring, plan_authoring, program_authoring
from kaizen_components.scope import plan_qa_records as qa
from kaizen_components.scope import service, unanswered_questions as unanswered


OBSERVED = datetime(2026, 10, 2, 0, 7, 31, tzinfo=timezone.utc)


class Terminal(io.StringIO):
    def isatty(self):
        return True


class UnansweredQuestionChecks(unittest.TestCase):
    def setUp(self):
        self.fixture = RecordsFixture(
            db, completion_authority, plan_lifecycle, plans, plan_authoring, qa,
            goal_lifecycle, goal_records, goal_authoring,
            program_lifecycle, program_records, program_authoring, unanswered)
        self.addCleanup(self.fixture.close)
        temporary = tempfile.TemporaryDirectory(dir=os.environ["KAIZEN_TEST_FIXTURE_ROOT"], prefix="unanswered-")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.tool = self.root / "tool"
        self.data = self.root / "project-data"
        self.tool.mkdir()
        self.data.mkdir()
        self.enterContext(patch.object(configuration_settings, "source", return_value=configuration_settings.source()))
        self.enterContext(patch.object(paths, "TOOL_ROOT", self.tool))
        self.enterContext(patch.object(paths, "DATA_ROOT", self.data))
        clock = self.enterContext(patch.object(unanswered, "datetime"))
        clock.now.return_value = OBSERVED
        self.enterContext(patch.object(catalogue, "_pack", return_value=catalogue.ENGLISH_PACK))
        self.plan = plan_authoring.create_plan(plan_payload())

    def ask(self, text="Which choice remains open?", record=None, created_at="2026-10-01T00:00:00+00:00"):
        record = record or self.plan
        with patch.object(qa, "now", return_value=created_at):
            return qa.add_question(SimpleNamespace(
                id=record["id"], body=text, body_file=None,
                expected_record_revision_id=record["revision_id"]))

    def seed(self, count):
        return [self.ask(f"Complete question number {index}.", created_at=f"2026-10-01T00:00:{index:02d}+00:00")
                for index in range(count)]

    def invoke(self, options=None, *, terminal=False, stdin_terminal=None, stdout_terminal=None, answers=None):
        before = list(self.fixture.db.iterdump())
        input_is_terminal = terminal if stdin_terminal is None else stdin_terminal
        output_is_terminal = terminal if stdout_terminal is None else stdout_terminal
        output = Terminal() if output_is_terminal else io.StringIO()
        incoming = Terminal() if input_is_terminal else io.StringIO()
        response = answers if answers is not None else AssertionError("unexpected input prompt")
        with redirect_stdout(output), patch("sys.stdin", incoming), patch("builtins.input", side_effect=response) as prompt:
            invocation = parser.parse(["scope", "answer", "unanswered"])
            result = service.execute(invocation.leaf, options or {})
            emit(result, as_json=bool((options or {}).get("--output_json")))
        self.assertEqual(list(self.fixture.db.iterdump()), before)
        return result, output.getvalue(), prompt.call_count

    def export(self, count="10", order="current"):
        return self.invoke({"--outputfile": (count, order)})[0]

    def denied(self, options, code, *, unread=False):
        before = list(self.fixture.db.iterdump())
        files = sorted(self.tool.rglob("*"))
        if unread:
            with patch.object(unanswered, "fetch_all", side_effect=AssertionError("invalid options read records")):
                with self.assertRaises(KaizenDenied) as refused:
                    unanswered.execute(options)
        else:
            with self.assertRaises(KaizenDenied) as refused:
                unanswered.execute(options)
        self.assertEqual(refused.exception.code, code)
        self.assertTrue(refused.exception.fields.get("required_action"))
        self.assertEqual(list(self.fixture.db.iterdump()), before)
        if unread:
            self.assertEqual(sorted(self.tool.rglob("*")), files)
        return refused.exception.fields

    def test_lists_open_questions_across_all_parent_kinds_without_an_id(self):
        research = plan_authoring.create_plan(plan_payload(), "research")
        program = program_authoring.create_program({"plan_group_id": "unanswered-group", "title": "Program",
                                                     "summary": "A program."})
        goal = goal_authoring.create_goal({"title": "Goal", "summary": "A goal.", "goal_text": "Intent.",
                                           "work_ids": [program["id"]]})
        opened = [self.ask(record=record) for record in (self.plan, research, program, goal)]
        answered = self.ask("Already answered?")
        qa.answer_question(SimpleNamespace(id=answered["id"], body="Answered.", body_file=None))
        superseded = self.ask("No longer relevant?")
        qa.supersede_question(SimpleNamespace(
            id=superseded["id"], summary="A newer question supersedes this one.",
            expected_content_hash=superseded["content_hash"], expected_record_revision_id=self.plan["revision_id"]))
        orphan = self.ask("Missing parent?")
        self.fixture.execute("UPDATE plan_qa SET record_id=? WHERE id=?", ("p_missing", orphan["id"]))
        self.fixture.db.commit()
        result, output, prompts = self.invoke()
        self.assertCountEqual([row["id"] for row in result["records"]], [row["id"] for row in opened])
        self.assertEqual((result["count"], result["order"], prompts), (4, "current", 0))
        self.assertEqual(result["source_data_root"], paths.shown_path(self.data))
        for question in opened:
            for value in (question["id"], question["record_id"], question["record"]["question"], question["record"]["created_at"]):
                self.assertIn(value, output)

    def test_orders_and_limits_each_export_deterministically(self):
        earliest = self.ask("Earliest?", created_at="2026-09-01T00:00:00+00:00")
        ties = [self.ask("Same original timestamp?") for _ in range(3)]
        newest = self.ask("Newest?", created_at="2026-10-01T01:00:00+00:00")
        current = self.export("3", "current")
        oldest = self.export("3", "oldest")
        ids = sorted(row["id"] for row in ties)
        self.assertEqual([row["id"] for row in current["records"]], [newest["id"], *reversed(ids[-2:])])
        self.assertEqual([row["id"] for row in oldest["records"]], [earliest["id"], *ids[:2]])
        for result, order in ((current, "current"), (oldest, "oldest")):
            self.assertEqual((result["count"], result["requested_count"], result["order"]), (3, 3, order))

    def test_reopened_question_retains_original_asked_order(self):
        earlier = self.ask("Original question?", created_at="2026-09-01T00:00:00+00:00")
        newer = self.ask("Newer question?")
        answered = qa.answer_question(SimpleNamespace(id=earlier["id"], body="First answer.", body_file=None))
        qa.revise_question(SimpleNamespace(
            id=earlier["id"], body="Reopened original question?", body_file=None,
            expected_content_hash=answered["content_hash"], expected_record_revision_id=self.plan["revision_id"]))
        result, _, _ = self.invoke()
        self.assertEqual([row["id"] for row in result["records"]], [newer["id"], earlier["id"]])
        self.assertEqual(result["records"][1]["created_at"], earlier["record"]["created_at"])

    def test_empty_and_excess_count_exports_are_valid_reports(self):
        empty = self.export("99", "oldest")
        self.assertEqual((empty["count"], empty["records"]), (0, []))
        self.assertIn("0", (self.tool / empty["path"]).read_text(encoding="utf-8"))
        self.seed(2)
        excessive = self.export("99", "current")
        self.assertEqual((excessive["count"], excessive["requested_count"]), (2, 99))

    def test_report_has_exact_utc_destination_and_preserves_question_text(self):
        text = "¿Qué configuración usamos?\nSegunda línea: acción y región."
        question = self.ask(text)
        result = self.export("1")
        expected = self.tool / "generation" / "reports" / "20261002000731_1_unanswered_questions_current.md"
        self.assertEqual(result["path"], "generation/reports/20261002000731_1_unanswered_questions_current.md")
        raw = expected.read_bytes()
        report = raw.decode("utf-8")
        self.assertNotIn(b"\r", raw)
        self.assertIn(text, report)
        self.assertIn(question["id"], report)
        self.assertIn(question["record_id"], report)
        self.assertIn(paths.shown_path(self.data), report)
        self.assertNotIn(str(self.data), report)
        self.assertIn("2026-10-02", report)
        self.assertEqual(result["sha256"], hashlib.sha256(raw).hexdigest())
        self.assertFalse((self.data / "generation").exists())

    def test_same_second_collisions_increment_without_overwriting_reports(self):
        self.ask()
        first = self.export("1")
        path = self.tool / first["path"]
        before = path.read_bytes()
        self.ask("A later question joins the next report.")
        second = self.export("2")
        third = self.export("2")
        self.assertEqual(Path(second["path"]).name, "20261002000731_2_unanswered_questions_current.md")
        self.assertEqual(Path(third["path"]).name, "20261002000731_3_unanswered_questions_current.md")
        self.assertEqual(path.read_bytes(), before)
        self.assertEqual(len(list(path.parent.iterdir())), 3)
        self.assertIn("A later question joins the next report.", (self.tool / second["path"]).read_text(encoding="utf-8"))

    def test_concurrent_claim_at_exclusive_open_preserves_claimed_file_and_advances(self):
        self.ask()
        first = self.tool / "generation" / "reports" / "20261002000731_1_unanswered_questions_current.md"
        original = Path.open
        claimed = False
        competing_text = "Concurrent owner's report.\n"

        def claim_before_open(path, mode="r", *args, **kwargs):
            nonlocal claimed
            if mode == "x" and path == first and not claimed:
                claimed = True
                with original(path, mode, *args, **kwargs) as competing:
                    competing.write(competing_text)
            return original(path, mode, *args, **kwargs)

        with patch.object(Path, "open", claim_before_open):
            result = self.export("1")
        self.assertTrue(claimed)
        self.assertEqual(Path(result["path"]).name, "20261002000731_2_unanswered_questions_current.md")
        self.assertEqual(first.read_bytes(), competing_text.encode("utf-8"))
        self.assertEqual(len(list(first.parent.iterdir())), 2)
        self.assertEqual(hashlib.sha256((self.tool / result["path"]).read_bytes()).hexdigest(), result["sha256"])

    def test_pager_advances_in_tens_and_finishes_without_final_prompt(self):
        questions = self.seed(23)
        with patch.object(unanswered, "fetch_all", wraps=unanswered.fetch_all) as snapshot:
            result, output, prompts = self.invoke(terminal=True, answers=["", "N"])
        snapshot.assert_called_once()
        self.assertEqual((result["count"], result["shown"], prompts), (23, 23, 2))
        for question in questions:
            self.assertIn(question["record"]["question"], output)

    def test_pager_exit_keys_interrupt_and_eof_leave_readonly_success(self):
        self.seed(23)
        for response in ("x", "X", KeyboardInterrupt(), EOFError()):
            with self.subTest(response=response):
                result, output, prompts = self.invoke(terminal=True, answers=[response])
                self.assertEqual((result["status"], result["count"], result["shown"], prompts), ("OK", 23, 10, 1))
                paged, answer = output.split("\nOK\n", 1)
                self.assertIn("Complete question number 22.", paged)
                self.assertNotIn("Complete question number 12.", paged)
                self.assertIn("records: 23\n", answer)

    def test_each_redirected_stream_disables_paging(self):
        self.seed(12)
        for incoming, outgoing in ((False, True), (True, False), (False, False)):
            with self.subTest(stdin_terminal=incoming, stdout_terminal=outgoing):
                result, output, prompts = self.invoke(stdin_terminal=incoming, stdout_terminal=outgoing)
                self.assertEqual((result["count"], result["shown"], prompts), (12, 12, 0))
                self.assertIn("Complete question number 0.", output)

    def test_json_on_a_terminal_emits_one_document_without_input(self):
        self.seed(12)
        result, output, prompts = self.invoke({"--output_json": True}, terminal=True)
        self.assertEqual((result["count"], prompts), (12, 0))
        self.assertEqual(json.loads(output), result)

    def test_terminal_exports_never_page_or_display_questions(self):
        self.seed(12)
        for as_json in (False, True):
            with self.subTest(as_json=as_json):
                options = {"--outputfile": ("12", "current")}
                if as_json:
                    options["--output_json"] = True
                result, output, prompts = self.invoke(options, terminal=True)
                self.assertEqual((result["count"], prompts), (12, 0))
                if as_json:
                    self.assertEqual(json.loads(output), result)
                else:
                    self.assertIn(result["path"], output)
                    self.assertIn("records: 12\n", output)
                    self.assertNotIn(catalogue.word("unanswered.heading"), output)

    def test_empty_and_single_terminal_page_never_prompt(self):
        result, _, prompts = self.invoke(terminal=True)
        self.assertEqual((result["count"], result["shown"], prompts), (0, 0, 0))
        self.seed(10)
        result, output, prompts = self.invoke(terminal=True)
        self.assertEqual((result["count"], result["shown"], prompts), (10, 10, 0))
        self.assertIn("Complete question number 0.", output)

    def test_unanswered_declares_only_report_and_json_arguments(self):
        invocation = parser.parse(["scope", "answer", "unanswered"])
        self.assertEqual(invocation.options, {})
        self.assertCountEqual(invocation.leaf.flags, ("--outputfile", "--output_json"))

    def test_invalid_counts_pairs_and_orders_refuse_before_effects(self):
        cases = [
            ({"--outputfile": ("1",)}, "DENIED_UNANSWERED_OUTPUTFILE"),
            ({"--outputfile": ("1", "current", "extra")}, "DENIED_UNANSWERED_OUTPUTFILE"),
            ({"--outputfile": "1 current"}, "DENIED_UNANSWERED_OUTPUTFILE"),
            ({"--outputfile": ("1", "unknown")}, "DENIED_UNANSWERED_ORDER"),
        ]
        cases.extend(({"--outputfile": (value, "current")}, "DENIED_UNANSWERED_COUNT")
                     for value in ("0", "-1", "1.5", "", "one", "١", "9223372036854775808"))
        for options, code in cases:
            with self.subTest(options=options):
                fields = self.denied(options, code, unread=True)
                self.assertEqual(fields["field"], "--outputfile")
                self.assertIn("--outputfile", fields["example"])
                errors = io.StringIO()
                with redirect_stderr(errors):
                    emit_error({"code": code, **fields})
                self.assertNotIn("None", errors.getvalue())
                self.assertIn("--outputfile", errors.getvalue())
                self.assertIn(fields["required_action"], errors.getvalue())
        for suffix in (["--outputfile", "1"], ["--outputfile=1", "current"]):
            with self.subTest(suffix=suffix), self.assertRaises(KaizenDenied):
                parser.parse(["scope", "answer", "unanswered", *suffix])

    def test_report_path_escape_refuses_before_creating_output(self):
        outside = self.root / "outside"
        outside.mkdir()
        original = Path.resolve
        generation = self.tool / "generation"

        def redirected(path, *args, **kwargs):
            if path == generation or generation in path.parents:
                return outside / path.relative_to(generation)
            return original(path, *args, **kwargs)

        with patch.object(Path, "resolve", redirected):
            self.denied({"--outputfile": ("1", "current")}, "DENIED_UNANSWERED_REPORT_PATH")
        self.assertEqual(list(outside.iterdir()), [])
        self.assertFalse(generation.exists())

    def test_failed_or_interrupted_report_write_removes_only_owned_partial_file(self):
        self.ask()
        records = list(self.fixture.db.iterdump())
        report_root = self.tool / "generation" / "reports"
        report_root.mkdir(parents=True)
        retained = report_root / "retained.md"
        retained.write_text("Preserve this report.", encoding="utf-8")
        original = Path.open

        for failure in (OSError("fixture write failure"), KeyboardInterrupt()):
            class BrokenWriter:
                def __init__(self, stream):
                    self.stream = stream

                def __enter__(self):
                    return self

                def __exit__(self, *args):
                    self.stream.close()

                def close(self):
                    self.stream.close()

                def fileno(self):
                    return self.stream.fileno()

                def write(self, text):
                    self.stream.write(text[:7])
                    self.stream.flush()
                    raise failure

            def broken_open(path, mode="r", *args, **kwargs):
                stream = original(path, mode, *args, **kwargs)
                return BrokenWriter(stream) if mode == "x" else stream

            with self.subTest(failure=failure), patch.object(Path, "open", broken_open):
                try:
                    unanswered.execute({"--outputfile": ("1", "current")})
                except KaizenDenied as denied:
                    self.assertEqual(denied.code, "DENIED_UNANSWERED_REPORT_WRITE")
                except KeyboardInterrupt:
                    self.assertIsInstance(failure, KeyboardInterrupt)
                else:
                    self.fail("failed report write reported success")
            self.assertEqual(list(report_root.iterdir()), [retained])
            self.assertEqual(retained.read_text(encoding="utf-8"), "Preserve this report.")
        self.assertEqual(list(self.fixture.db.iterdump()), records)

    def test_interrupt_during_identity_read_recovers_owned_file_and_cleans_up(self):
        self.ask()
        records = list(self.fixture.db.iterdump())
        report_root = self.tool / "generation" / "reports"
        report_root.mkdir(parents=True)
        retained = report_root / "retained.md"
        retained.write_text("Preserve this report.", encoding="utf-8")
        original = os.fstat
        calls = 0

        def interrupt_first_read(descriptor):
            nonlocal calls
            calls += 1
            if calls == 1:
                raise KeyboardInterrupt()
            return original(descriptor)

        with patch.object(unanswered.os, "fstat", interrupt_first_read):
            with self.assertRaises(KeyboardInterrupt):
                unanswered.execute({"--outputfile": ("1", "current")})
        self.assertGreaterEqual(calls, 1)
        self.assertEqual(list(report_root.iterdir()), [retained])
        self.assertEqual(retained.read_text(encoding="utf-8"), "Preserve this report.")
        self.assertEqual(list(self.fixture.db.iterdump()), records)

    def test_localized_selector_flags_order_and_prose_share_canonical_behavior(self):
        self.seed(11)
        before = list(self.fixture.db.iterdump())
        translated = dict(catalogue.ENGLISH_PACK) | {
            "verb.unanswered": "pendientes", "flag.outputfile": "--archivo",
            "unanswered_order.current": "actuales", "unanswered_order.oldest": "antiguas",
            "unanswered.heading": "Preguntas pendientes",
            "unanswered.question": "Pregunta {number}: {id}",
            "unanswered.parent": "Registro {record_id}", "unanswered.asked": "Creada {created_at}",
            "unanswered.summary": "Mostradas {shown} de {count} preguntas.",
            "unanswered.saved": "Guardadas {count} preguntas en {path}.",
            "unanswered.prompt": "Entrar o N para continuar; X para salir: ",
        }
        with patch.object(catalogue, "_pack", return_value=translated):
            invocation = parser.parse(["scope", "answer", "pendientes", "--archivo", "1", "antiguas"])
            self.assertEqual(invocation.leaf.verb, "unanswered")
            result = unanswered.execute(invocation.options)
            self.assertEqual((result["count"], result["order"]), (1, "oldest"))
            self.assertIn("unanswered_questions_oldest.md", result["path"])
            self.assertIn("Guardadas", result["message"])
            self.assertIn("Pregunta", (self.tool / result["path"]).read_text(encoding="utf-8"))
            invocation = parser.parse(["scope", "answer", "pendientes"])
            self.assertEqual(invocation.options, {})
            output = Terminal()
            with redirect_stdout(output), patch("sys.stdin", Terminal()), patch("builtins.input", return_value="x") as prompt:
                listed = service.execute(invocation.leaf, invocation.options)
            self.assertEqual(listed["shown"], 10)
            self.assertIn("Preguntas pendientes", output.getvalue())
            prompt.assert_called_once_with(translated["unanswered.prompt"])
        self.assertEqual(list(self.fixture.db.iterdump()), before)


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core",
    "subjects": [
        "kaizen_components.scope.unanswered_questions", "kaizen_components.scope.service",
        "kaizen_components.scope.plan_qa_records", "kaizen_components.savmi.catalogue",
        "kaizen_components.savmi.parser", "kaizen_components.savmi.contract",
    ],
    "effect": "database",
}


if __name__ == "__main__":
    unittest.main()
