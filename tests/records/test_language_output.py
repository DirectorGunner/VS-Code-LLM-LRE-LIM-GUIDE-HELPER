"""Human labels localize while JSON envelopes and user content remain stable."""
from contextlib import redirect_stderr, redirect_stdout
import io
import json
import unittest
from unittest.mock import patch

from kaizen_components import output
from kaizen_components.savmi import catalogue, runner
from kaizen_components.language_pack_data import read_topic
SPANISH = read_topic('kaizen_components.savmi', 'spanish', 'spanish_output')


class LanguageOutputChecks(unittest.TestCase):
    def setUp(self):
        catalogue.forget()
        self.addCleanup(catalogue.forget)
        self.setting = self.enterContext(patch.object(catalogue, "pack_name", return_value="english"))

    def spanish(self):
        def load(owner, language):
            name = f"{owner}.languages.{language}"
            if name == "kaizen_components.savmi.languages.fixture":
                return (SPANISH, {"family.scope": "alcance", "area.plan": "plan",
                                                      "verb.search": "buscar", "flag.help": "--ayuda",
                                                      "flag.output_json": "--salida_json"})
            raise ModuleNotFoundError(name=name)

        with patch.object(catalogue, "load_parts", side_effect=load):
            return self.enterContext(catalogue.using_language("fixture"))

    def test_human_success_uses_translated_status_but_preserves_identifier_and_message(self):
        self.spanish()
        stream = io.StringIO()
        with redirect_stdout(stream):
            self.assertEqual(output.emit({"status": "OK", "id": "p_owner_123"}), 0)
            self.assertEqual(output.emit({"status": "STARTED"}), 0)
            self.assertEqual(output.emit({"status": "OK", "message": "Owner-authored text"}), 0)
        self.assertEqual(stream.getvalue(), "Correcto\nid: p_owner_123\nIniciado\nOwner-authored text\nCorrecto\n")

    def test_human_error_uses_translated_recovery_and_example_labels(self):
        self.spanish()
        stream, stdout = io.StringIO(), io.StringIO()
        payload = {"code": "DENIED_FIXTURE", "field": "answer", "required_action": "Escriba una respuesta",
                   "example": {"respuesta": "Texto del propietario"}, "exit_code": 2}
        with redirect_stderr(stream), redirect_stdout(stdout):
            self.assertEqual(output.emit_error(payload), 2)
        self.assertEqual(stdout.getvalue(), "")
        self.assertIn("DENIED_FIXTURE: answer", stream.getvalue())
        self.assertIn("Acción requerida: Escriba una respuesta", stream.getvalue())
        self.assertIn('Ejemplo: {"respuesta": "Texto del propietario"}', stream.getvalue())

    def test_no_detail_is_rendered_without_none(self):
        stream = io.StringIO()
        with redirect_stderr(stream):
            output.emit_error({"code": "DENIED_FIXTURE", "message": None})
        self.assertEqual(stream.getvalue(), "DENIED_FIXTURE\n")

    def test_json_preserves_payload_keys_values_and_exit_codes(self):
        self.spanish()
        payload = {"status": "DENIED", "code": "DENIED_FIXTURE", "message": "árbol", "field": "answer",
                   "required_action": "Original authored value", "example": {"title": "Exact owner text"}, "exit_code": 2}
        stderr, stdout = io.StringIO(), io.StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            self.assertEqual(output.emit_error(payload, as_json=True), 2)
        self.assertEqual(stdout.getvalue(), "")
        self.assertEqual(json.loads(stderr.getvalue()), payload)
        success = {"status": "OK", "record": {"status": "custom", "body": "propietario"}, "exit_code": 1}
        with redirect_stdout(stdout):
            self.assertEqual(output.emit(success, as_json=True), 1)
        self.assertEqual(json.loads(stdout.getvalue()), success)

    def test_json_help_is_one_localized_document_without_service_dispatch_or_color(self):
        self.spanish()
        stream = io.StringIO()
        with patch.object(runner, "_resolve_service", side_effect=AssertionError("help dispatched")), \
                patch.object(runner, "terminal_painter", side_effect=AssertionError("JSON color")), redirect_stdout(stream):
            result = runner.savmi_main(["alcance", "plan", "buscar", "--ayuda", "--salida_json"])
        self.assertEqual(result, 0)
        payload = json.loads(stream.getvalue())
        self.assertEqual(set(payload), {"status", "message"})
        self.assertEqual(payload["status"], "OK")
        self.assertIn("alcance plan buscar", payload["message"])
        self.assertNotIn("\x1b", payload["message"])

    def test_canonical_json_and_help_flags_work_in_a_translated_context(self):
        self.spanish()
        stream = io.StringIO()
        with redirect_stdout(stream):
            self.assertEqual(runner.savmi_main(["scope", "plan", "search", "--help", "--output_json"]), 0)
        self.assertIn("alcance plan buscar", json.loads(stream.getvalue())["message"])

    def test_broken_language_still_reports_safe_reference_recovery(self):
        self.setting.return_value = "../invalid"
        stream = io.StringIO()
        with redirect_stderr(stream):
            self.assertEqual(output.emit_error({"code": "DENIED_FIXTURE", "required_action": "repair setting"}), 1)
        self.assertEqual(stream.getvalue(), "DENIED_FIXTURE\nrequired_action: repair setting\n")

    def test_human_non_utf8_stream_escapes_unencodable_characters(self):
        self.spanish()
        raw = io.BytesIO()
        stream = io.TextIOWrapper(raw, encoding="ascii", write_through=True)
        try:
            with redirect_stderr(stream):
                output.emit_error({"code": "DENIED_FIXTURE", "required_action": "acción", "example": "árbol"})
            actual = raw.getvalue().decode("ascii")
            self.assertIn("Acci\\xf3n requerida: acci\\xf3n", actual)
            self.assertIn("Ejemplo: \\xe1rbol", actual)
        finally:
            stream.close()


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "pure",
    "subjects": ["kaizen_components.output", "kaizen_components.savmi.runner"],
}
