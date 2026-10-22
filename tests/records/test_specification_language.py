"""Specification denials translate without changing generated or registered packet content."""
import unittest
from unittest.mock import Mock, patch

from kaizen_components.denials import KaizenDenied
from kaizen_components.savmi import catalogue
from kaizen_components.design_specs import text, provenance
from kaizen_components.design_specs.validation import CapturedSpec


class SpecificationLanguageChecks(unittest.TestCase):
    def setUp(self):
        catalogue.forget()
        self.addCleanup(catalogue.forget)
        self.enterContext(patch.object(catalogue, "pack_name", return_value="english"))

    def denied(self, kind):
        with self.assertRaises(KaizenDenied) as caught:
            text.deny(kind, artifact_id="owner-{ñ}", revision_id="pr_fixture")
        self.assertEqual(caught.exception.code, "DENIED_DESIGN_SPEC_" + kind.upper())
        self.assertEqual(caught.exception.exit_code, 2)
        self.assertEqual(caught.exception.fields["artifact_id"], "owner-{ñ}")
        return caught.exception.fields["required_action"]

    def test_all_six_default_recovery_actions_change_at_call_time(self):
        for kind in ("invalid", "source", "missing", "integrity", "recovery", "referenced"):
            with self.subTest(kind=kind), catalogue.using_language("english"):
                self.assertEqual(self.denied(kind), text.TEXT[kind])
            with catalogue.using_language("spanish"):
                self.assertNotEqual(self.denied(kind), text.TEXT[kind])
            with catalogue.using_language("english"):
                self.assertEqual(self.denied(kind), text.TEXT[kind])

    def test_public_recovery_commands_use_the_active_selector_vocabulary(self):
        with catalogue.using_language("spanish"):
            missing = self.denied("missing")
            recovery = self.denied("recovery")
            for area in ("plan", "research"):
                command = " ".join(catalogue.word(kind + "." + value) for kind, value in
                                   (("family", "scope"), ("area", area), ("verb", "revise")))
                self.assertIn(command, missing)
            command = " ".join(catalogue.word(kind + "." + value) for kind, value in
                               (("family", "manage"), ("area", "database"), ("verb", "reconcile")))
            self.assertIn(command, recovery)

    def test_custom_map_values_and_entire_map_replacement_remain_opaque(self):
        opaque = "owner {custom} --help ñ"
        with catalogue.using_language("spanish"), patch.dict(text.TEXT, {"invalid": opaque}):
            self.assertEqual(self.denied("invalid"), opaque)
        with catalogue.using_language("spanish"), patch.object(text, "TEXT", {"invalid": opaque}):
            self.assertEqual(self.denied("invalid"), opaque)

    def test_assembled_bundle_bytes_and_hashes_are_language_invariant(self):
        captured = CapturedSpec(
            {"format": 1, "core": {"path": "core.md"}, "sections": [
                {"key": "owner", "path": "owner ñ.md", "covers": "owner {facts}", "load_when": "owner condition"}]},
            {"core.md": b"# Owner\n\nExact bytes.\n", "owner ñ.md": "# Detalle\r\n{literal}\n".encode("utf-8")})
        answers = []
        for language in ("english", "spanish"):
            with catalogue.using_language(language):
                answers.append(provenance.assemble(captured, [{"owner": "opaque-{ñ}"}]))
        self.assertEqual(answers[0], answers[1])
        self.assertEqual(answers[0][1]["owner ñ.md"], captured.files["owner ñ.md"])
        self.assertTrue(answers[0][1]["INDEX.md"].startswith(b"# Design specification\n"))
        self.assertEqual(text.TEXT["artifact"], "Managed design specification manifest.")

    def test_missing_question_denial_is_localized_before_any_other_query(self):
        connection = Mock()
        connection.execute.return_value.fetchone.return_value = None
        captured = CapturedSpec({"sources": [{"id": "q_owner-{ñ}"}]}, {})
        with catalogue.using_language("spanish"), self.assertRaises(KaizenDenied) as caught:
            provenance.capture_sources(connection, captured)
        self.assertEqual(connection.execute.call_count, 1)
        self.assertEqual(caught.exception.fields["id"], "q_owner-{ñ}")
        self.assertIn("pregunta citada", caught.exception.fields["required_action"])


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "pure",
    "subjects": ["kaizen_components.design_specs.text", "kaizen_components.design_specs.provenance"],
}
