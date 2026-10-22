"""Evidence recovery is bilingual while citations, lifecycle states and receipt content stay exact."""
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from kaizen_components.configuration_settings import integer
from kaizen_components.denials import KaizenDenied
from kaizen_components.hashing import file_sha256
from kaizen_components.paths import resolve_user_path
from kaizen_components.savmi import catalogue
from kaizen_components import artifact_records, glld_evidence, glld_records, verification_receipts


class EvidenceLanguageChecks(unittest.TestCase):
    def setUp(self):
        catalogue.forget()
        self.addCleanup(catalogue.forget)
        self.enterContext(patch.object(catalogue, "pack_name", return_value="english"))

    def denied(self, function, *args, **kwargs):
        with self.assertRaises(KaizenDenied) as caught:
            function(*args, **kwargs)
        return caught.exception

    def test_citation_recovery_asks_for_repository_paths_in_both_languages(self):
        for language, words in (("english", "repository path"), ("spanish", "ruta en el repositorio")):
            with self.subTest(language=language), catalogue.using_language(language):
                required = self.denied(glld_evidence.citations, [])
                invalid = self.denied(glld_evidence.citations, "owner-{ñ}")
                repeated = self.denied(glld_evidence.citations, ["kaizen.py", "kaizen.py"])
            self.assertIn(words, required.fields["required_action"])
            self.assertIn(words, invalid.fields["required_action"])
            self.assertEqual(invalid.fields["field"], "evidence_paths")
            self.assertEqual(repeated.fields["paths"], ["kaizen.py"])
        self.assertEqual(invalid.fields["expected"], "arreglo de rutas del repositorio")

    def test_missing_file_and_changed_hash_keep_paths_and_hashes(self):
        with catalogue.using_language("spanish"):
            missing = self.denied(artifact_records.cited_file, "work/owner {ñ}.txt", field="evidence_paths")
            changed = self.denied(artifact_records.cited_file, "kaizen.py", field="review", expected="a" * 64)
        self.assertEqual((missing.code, missing.fields["path"]), ("DENIED_EVIDENCE_FILE_MISSING", "work/owner {ñ}.txt"))
        self.assertIn("archivo citado", missing.fields["required_action"])
        self.assertEqual((changed.code, changed.fields["path"]), ("DENIED_EVIDENCE_CHANGED", "kaizen.py"))
        self.assertEqual((changed.fields["expected"], changed.fields["actual"]),
                         ("a" * 64, file_sha256(resolve_user_path("kaizen.py"))))
        self.assertIn("tiene ahora", changed.fields["required_action"])

    def test_valid_citation_digest_does_not_depend_on_selected_language(self):
        results = []
        for language in ("english", "spanish"):
            connection = Mock()
            connection.execute.return_value.fetchone.return_value = ("a_owner",)
            with catalogue.using_language(language):
                results.append(glld_evidence.resolve_evidence(connection, glld_evidence.citations(["kaizen.py"])))
        self.assertEqual(results[0], results[1])
        self.assertEqual(results[0][0], [{"artifact_id": "a_owner", "sha256": file_sha256(resolve_user_path("kaizen.py"))}])

    def test_lifecycle_refusals_keep_allowed_canonical_values(self):
        with catalogue.using_language("spanish"):
            category = self.denied(glld_records.normalize_category, "owner-{ñ}")
            priority = self.denied(glld_records.normalize_priority, "owner-{ñ}")
            status = self.denied(glld_records.revision_status, "learning", "owner-{ñ}")
        self.assertEqual(category.fields["category"], "owner-{ñ}")
        self.assertEqual(priority.fields["priority"], "owner-{ñ}")
        self.assertEqual(status.fields["status"], "owner-{ñ}")
        self.assertEqual(status.fields["allowed"], ["active", "superseded"])
        self.assertNotIn("owner-{ñ}", status.fields["required_action"])
        self.assertIn("APRENDIZAJE", category.fields["required_action"])

    def test_immutable_evidence_and_excerpt_guards_preserve_original_data(self):
        limit = integer("record_text.learning_error_excerpt_character_limit")
        self.assertEqual(glld_records.bounded_error_excerpt(SimpleNamespace(error_excerpt="ñ" * limit)), "ñ" * limit)
        text = "ñ" * (limit + 1)
        args = SimpleNamespace(error_excerpt=text)
        with catalogue.using_language("spanish"):
            excerpt = self.denied(glld_records.bounded_error_excerpt, args)
            immutable = self.denied(glld_records.deny_evidence_edit, args)
        self.assertEqual(args.error_excerpt, text)
        self.assertEqual(excerpt.fields["actual_chars"], len(text))
        self.assertEqual(excerpt.fields["max_chars"], limit)
        self.assertIn("rutas_de_evidencia", excerpt.fields["required_action"])
        self.assertIn(f"{limit} caracteres", excerpt.fields["required_action"])
        self.assertEqual(immutable.fields["fields"], ["error_excerpt"])

    def test_receipt_map_defaults_translate_but_custom_values_remain_opaque(self):
        for code in verification_receipts.MESSAGES:
            with self.subTest(code=code), catalogue.using_language("english"):
                english = self.denied(verification_receipts._deny, code, artifact_id="owner-{ñ}")
                self.assertEqual(english.fields["required_action"], verification_receipts.MESSAGES[code])
            with catalogue.using_language("spanish"):
                spanish = self.denied(verification_receipts._deny, code, artifact_id="owner-{ñ}")
            self.assertEqual(english.fields["artifact_id"], spanish.fields["artifact_id"])
            self.assertNotEqual(english.fields["required_action"], spanish.fields["required_action"])
        code = "DENIED_EVIDENCE_INVALID"
        with catalogue.using_language("spanish"), patch.object(verification_receipts, "MESSAGES", {code: "owner {custom} ñ"}):
            self.assertEqual(self.denied(verification_receipts._deny, code).fields["required_action"], "owner {custom} ñ")


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "pure",
    "subjects": ["kaizen_components.glld_evidence", "kaizen_components.glld_records", "kaizen_components.verification_receipts",
                 "kaizen_components.artifact_records"],
}
