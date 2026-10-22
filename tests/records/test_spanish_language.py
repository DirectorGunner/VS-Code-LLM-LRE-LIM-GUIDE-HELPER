"""Real Spanish packs, executable surface parity and bounded reference language selection."""
import json
import os
from pathlib import Path
import unittest
from unittest.mock import patch

from kaizen_components import paths
from kaizen_components.denials import KaizenDenied
from kaizen_components.language_pack_data import load_parts
from kaizen_components.manage import command_doc, reference_service
from kaizen_components.savmi import catalogue, help_text, parser
from kaizen_components.savmi.contract import LEAVES


class SpanishLanguageChecks(unittest.TestCase):
    def setUp(self):
        catalogue.forget()
        self.addCleanup(catalogue.forget)
        self.enterContext(patch.object(catalogue, "pack_name", return_value="english"))

    def test_each_component_translates_every_owned_key_explicitly(self):
        merged = {}
        for owner in catalogue.OWNERS:
            english = load_parts(owner, "english")
            spanish = load_parts(owner, "spanish")
            reference = {key: value for part in english for key, value in part.items()}
            actual = {}
            for part in spanish:
                self.assertFalse(set(actual) & set(part))
                self.assertFalse(set(merged) & set(part))
                actual.update(part)
            self.assertEqual(set(actual), set(reference), owner)
            merged.update(actual)
        self.assertEqual(set(merged), set(catalogue.ENGLISH_PACK))
        with catalogue.using_language("spanish"):
            self.assertEqual(catalogue._pack(), merged)
            self.assertEqual(catalogue.word("family.scope"), "alcance")

    def test_every_leaf_and_flag_resolves_in_both_languages(self):
        with catalogue.using_language("spanish"):
            for key, leaf in LEAVES.items():
                localized = [catalogue.surface(kind, name)
                             for kind, name in zip(("family", "area", "verb"), key)]
                with self.subTest(leaf=key):
                    self.assertEqual(parser.parse(localized).leaf, leaf)
                    self.assertEqual(parser.parse(list(key)).leaf, leaf)
                    for flag in leaf.flags:
                        self.assertEqual(catalogue.canonical_flag(catalogue.surface_flag(flag), leaf.flags), flag)
                        self.assertEqual(catalogue.canonical_flag(flag, leaf.flags), flag)
                    rendered = help_text.render_leaf(*key)
                    self.assertIn(" ".join(localized), rendered)
                    self.assertTrue(catalogue.example_text(leaf))
                    self.assertTrue(catalogue.remedy_text(leaf))

    def test_nested_context_restores_configured_cache_and_exception_state(self):
        original = catalogue._pack()
        with catalogue.using_language("spanish"):
            self.assertEqual(catalogue.active_language(), "spanish")
            with catalogue.using_language("english"):
                self.assertEqual(catalogue.active_language(), "english")
            self.assertEqual(catalogue.active_language(), "spanish")
            with self.assertRaisesRegex(RuntimeError, "fixture"):
                with catalogue.using_language("english"):
                    raise RuntimeError("fixture")
            self.assertEqual(catalogue.active_language(), "spanish")
        self.assertEqual(catalogue.active_language(), "english")
        self.assertIs(catalogue._pack(), original)

    def test_real_spanish_answer_selectors_fields_and_choices_reach_canonical_writer(self):
        from kaizen_components.scope import service, plan_qa_records

        root = Path(os.environ["KAIZEN_TEST_FIXTURE_ROOT"]) / self._testMethodName
        root.mkdir()
        path = root / "respuesta.json"
        path.write_text(json.dumps({"respuesta": "Mi respuesta: título y owner permanecen",
                                    "respondido_por": "conjunto", "decisión": "aprobado"},
                                   ensure_ascii=False), encoding="utf-8")
        with catalogue.using_language("spanish"):
            parsed = parser.parse(["alcance", "respuesta", "crear", "--id", "pqa_fixture",
                                   "--entrada_json", str(path)])
            with patch.object(plan_qa_records, "plan_qa", return_value={"status": "OK"}) as writer:
                self.assertEqual(service.execute(parsed.leaf, parsed.options), {"status": "OK"})
            request = writer.call_args.args[0]
            self.assertEqual(request.body, "Mi respuesta: título y owner permanecen")
            self.assertEqual(request.answered_by, "joint")
            self.assertEqual(request.decision, "approved")
            self.assertEqual(request.id, "pqa_fixture")

    def test_real_spanish_file_keeps_nested_and_opaque_values(self):
        from kaizen_components.savmi.request import _payload, prepare_options

        root = Path(os.environ["KAIZEN_TEST_FIXTURE_ROOT"]) / self._testMethodName
        root.mkdir()
        path = root / "entrada.json"
        authored = {"título": "Título del propietario", "resumen": "Resumen del propietario",
                    "ejecutor": "propietario", "tareas": [{"título": "Primer paso", "resumen": None}]}
        path.write_text(json.dumps(authored, ensure_ascii=False), encoding="utf-8")
        original = path.read_bytes()
        with catalogue.using_language("spanish"):
            parsed = parser.parse(["alcance", "plan", "crear", "--entrada_json", str(path)])
            actual = _payload(prepare_options(parsed.leaf, parsed.options))
        self.assertEqual(actual, {"title": "Título del propietario", "summary": "Resumen del propietario",
                                  "executor": "owner", "tasks": [{"title": "Primer paso", "summary": None}]})
        self.assertEqual(path.read_bytes(), original)

    def test_spanish_task_lists_translate_on_create_and_revision(self):
        from kaizen_components.savmi.input_translation import normalize_payload

        authored = [{"id": "t_fixture", "título": "Paso", "acción": "edit", "destino": "a.py"}]
        expected = [{"id": "t_fixture", "title": "Paso", "action": "edit", "target": "a.py"}]
        with catalogue.using_language("spanish"):
            revised = normalize_payload(LEAVES[("scope", "plan", "revise")],
                                        {"expected_revision_id": "pr_fixture", "tareas": authored})
            created = normalize_payload(LEAVES[("scope", "plan", "create")], {"tareas": authored})
        self.assertEqual(revised, {"expected_revision_id": "pr_fixture", "tasks": expected})
        self.assertEqual(created, {"tasks": expected})

    def test_doctrine_ids_have_localized_flags_fields_help_and_refusals(self):
        from kaizen_components.plan_doctrine_ids import requested_ids
        from kaizen_components.savmi.request import _payload, prepare_options

        root = Path(os.environ["KAIZEN_TEST_FIXTURE_ROOT"]) / self._testMethodName
        root.mkdir()
        payload = root / "doctrina.json"
        payload.write_text(json.dumps({"ids_doctrinales": ["CRT-001"]}), encoding="utf-8")
        with catalogue.using_language("spanish"):
            flagged = parser.parse(["scope", "plan", "revise", "--id", "p_fixture",
                                    "--ids_doctrinales", "rule_fixture", "--ids_permanentes"])
            self.assertEqual(flagged.options["--doctrine_ids"], "rule_fixture")
            self.assertTrue(flagged.options["--permids"])
            canonical = parser.parse(["scope", "plan", "revise", "--id", "p_fixture",
                                      "--doctrine_ids", "rule_fixture", "--permids"])
            self.assertEqual(canonical.options, flagged.options)
            parsed = parser.parse(["scope", "plan", "create", "--entrada_json", str(payload)])
            self.assertEqual(_payload(prepare_options(parsed.leaf, parsed.options)), {"doctrine_ids": ["CRT-001"]})
            for area in ("plan", "research"):
                help_output = help_text.render_leaf("scope", area, "create")
                self.assertIn("ids_doctrinales", help_output)
                self.assertIn("al menos", help_output)
                self.assertIn("--ids_permanentes", help_output)
            with self.assertRaises(KaizenDenied) as denied:
                requested_ids({}, required=True)
            self.assertEqual(denied.exception.code, "DENIED_REQUIRED_FIELDS")
            self.assertIn("al menos", denied.exception.fields["required_action"])
            self.assertIn("metadata.critical", catalogue.word("doc.manage.rules.detail"))
            self.assertIn("transacción", catalogue.word("doc.manage.rules.detail"))

    def test_real_spanish_invalid_choice_keeps_canonical_error_and_localized_repair(self):
        from kaizen_components.savmi.request import prepare_options

        with catalogue.using_language("spanish"):
            parsed = parser.parse(["alcance", "plan", "buscar", "--estatus", "inventado"])
            with self.assertRaises(KaizenDenied) as caught:
                prepare_options(parsed.leaf, parsed.options)
        self.assertEqual(caught.exception.code, "DENIED_FLAG_VALUE_INVALID")
        self.assertEqual(caught.exception.fields["flag"], "--estatus")
        self.assertIn("listo", caught.exception.fields["allowed"])
        self.assertIn("--ayuda", caught.exception.fields["required_action"])

    def test_invalid_context_does_not_replace_existing_language(self):
        with catalogue.using_language("spanish"):
            original = catalogue._pack()
            for name, code in (("../other", "DENIED_LANGUAGE_PACK_INVALID"),
                               ("missing_language_fixture", "DENIED_LANGUAGE_PACK_UNKNOWN")):
                with self.subTest(name=name), self.assertRaises(KaizenDenied) as denied:
                    with catalogue.using_language(name):
                        self.fail("invalid package activated")
                self.assertEqual(denied.exception.code, code)
                self.assertIs(catalogue._pack(), original)

    def test_context_is_not_inherited_by_an_unrelated_context(self):
        from contextvars import Context

        with catalogue.using_language("spanish"):
            self.assertEqual(Context().run(catalogue.active_language), "english")
            self.assertEqual(catalogue.active_language(), "spanish")

    def test_reference_target_is_leaf_local_and_does_not_change_installation_language(self):
        root = Path(os.environ["KAIZEN_TEST_FIXTURE_ROOT"]) / self._testMethodName
        root.mkdir()
        parsed = parser.parse(["manage", "cli", "commands", "--language", "spanish", "--regenerate"])
        with patch.object(paths, "TOOL_ROOT", root):
            result = reference_service.execute(parsed.leaf, parsed.options)
            self.assertFalse(result["drift"])
            self.assertEqual(catalogue.active_language(), "english")
            self.assertFalse((root / "docs/CLI/CLI_KAIZEN.md").exists())
            self.assertTrue((root / "docs/CLI/languages/spanish/CLI_KAIZEN.md").exists())
            with catalogue.using_language("spanish"):
                self.assertFalse(command_doc.report(root)["drift"])
        with self.assertRaises(KaizenDenied):
            parser.parse(["manage", "database", "schema", "--language", "spanish", "--check"])

    def test_reference_failure_restores_language_and_no_action_does_not_generate(self):
        parsed = parser.parse(["manage", "cli", "commands", "--language", "spanish", "--regenerate"])
        with patch.object(reference_service, "reference_result", side_effect=RuntimeError("fixture")):
            with self.assertRaisesRegex(RuntimeError, "fixture"):
                reference_service.execute(parsed.leaf, parsed.options)
        self.assertEqual(catalogue.active_language(), "english")
        with patch.object(reference_service, "reference_result", side_effect=AssertionError("write")):
            result = reference_service.execute(parsed.leaf, {"--language": "spanish"})
        self.assertEqual(result["message"], help_text.render_leaf("manage", "cli", "commands"))


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "filesystem",
    "subjects": ["kaizen_components.savmi.catalogue", "kaizen_components.manage.reference_service",
                 "kaizen_components.manage.surface"],
}
