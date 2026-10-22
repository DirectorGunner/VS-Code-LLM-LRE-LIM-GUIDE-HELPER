"""Without --output_json a success answer prints every field: the message first, the status word, then each other
field as field: value in answer order, an object one level indented, a list by its length and one line per item,
and nothing is cut."""

from contextlib import redirect_stdout
import io
import unittest
from unittest.mock import patch

from kaizen_components import output
from kaizen_components.savmi import catalogue

CURSOR = "eyJzY29wZSI6InBsYW5zIiwidmFsdWVzIjpbIiIsIjIwMjYtMTAtMDRUMTg6MDE6MzguNDI5OTk2KzAwOjAwIiwicF8yMDI2MTAwNDE3NTUwM18iXX0"


class TerminalAnswerChecks(unittest.TestCase):
    def setUp(self):
        catalogue.forget()
        self.addCleanup(catalogue.forget)
        self.enterContext(patch.object(catalogue, "pack_name", return_value="english"))

    def printed(self, payload):
        stream = io.StringIO()
        with redirect_stdout(stream):
            self.assertEqual(output.emit(payload), 0)
        return stream.getvalue()

    def test_a_search_answer_prints_its_count_each_record_and_the_cursor_whole(self):
        records = [{"id": "p_owner_1", "state": "ready", "title": "Título {ñ}"},
                   {"id": "p_owner_2", "state": "completed", "title": "Second"}]
        answer = {"status": "OK", "records": records, "count": 2, "has_more": True, "next_cursor": CURSOR}
        self.assertEqual(self.printed(answer), "\n".join([
            "OK",
            "records: 2",
            '  {"id": "p_owner_1", "state": "ready", "title": "Título {ñ}"}',
            '  {"id": "p_owner_2", "state": "completed", "title": "Second"}',
            "count: 2",
            "has_more: true",
            f"next_cursor: {CURSOR}",
        ]) + "\n")

    def test_a_return_answer_prints_the_record_fields_one_level_indented(self):
        answer = {"status": "OK", "id": "p_owner_1",
                  "record": {"id": "p_owner_1", "state": "ready", "work_ids": ["w_1", "w_2"], "abandon_reason": None,
                             "design": {"kind": "a"}}}
        self.assertEqual(self.printed(answer), "\n".join([
            "OK",
            "id: p_owner_1",
            "record:",
            "  id: p_owner_1",
            "  state: ready",
            '  work_ids: ["w_1", "w_2"]',
            "  abandon_reason: null",
            '  design: {"kind": "a"}',
        ]) + "\n")

    def test_a_status_answer_prints_the_message_first_and_every_count(self):
        answer = {"status": "OK", "message": "Harness is ready.", "doctrine_drift": 0, "plans_ready": 20,
                  "help": "unused", "exit_code": 0}
        self.assertEqual(self.printed(answer),
                         "Harness is ready.\nOK\ndoctrine_drift: 0\nplans_ready: 20\n")

    def test_a_started_answer_translates_only_its_status_word(self):
        with catalogue.using_language("spanish"):
            printed = self.printed({"status": "STARTED", "id": "d_owner", "count": 0})
        self.assertEqual(printed, "Iniciado\nid: d_owner\ncount: 0\n")


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "pure",
    "subjects": ["kaizen_components.output"],
}


if __name__ == "__main__":
    unittest.main()
