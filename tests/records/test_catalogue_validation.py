"""Catalogue admission, executable Unicode matching, and formatted-consumer metadata."""

from __future__ import annotations

from contextlib import redirect_stderr, redirect_stdout
import io
import json
from pathlib import Path
from string import Formatter
from types import MappingProxyType
import unicodedata
import unittest
from unittest.mock import Mock, patch

from kaizen_components.denials import KaizenDenied
from kaizen_components.language_pack_data import PackDataError
from kaizen_components.savmi import catalogue, contract, parser, runner
from kaizen_components.savmi.catalogue import validation

from tests.records.catalogue_validation_support import ValidationFailure, fail, validate


class CatalogueValidationChecks(unittest.TestCase):
    def test_reference_and_partial_mapping_overlays_are_valid(self):
        validate()
        reference = dict(catalogue.ENGLISH_PACK)
        overlay = validation.merge_translations([
            ("scope", (MappingProxyType({"family.scope": "alcance"}),)),
            ("manage", ()),
        ], reference, fail=fail)
        self.assertEqual(overlay, {"family.scope": "alcance"})
        validate(overlay)
        self.assertEqual(reference, catalogue.ENGLISH_PACK)
        validate({"identifier.none": ""})

    def test_language_name_validation_is_one_ascii_package_segment(self):
        for name in ("english", "spanish", "spanish_south_america", "language2"):
            validation.validate_name(name, fail=fail)
        for name in (None, 4, False, "", "Spanish", "español", "es-ar", "a.b", "../spanish",
                     "spanish/other", "spanish\\other", " spanish", "spanish ", "spanish\n"):
            with self.subTest(name=name), self.assertRaises(ValidationFailure) as caught:
                validation.validate_name(name, fail=fail)
            self.assertEqual(caught.exception.reason, "name")

    def test_bad_parts_and_mapping_exports_identify_the_component(self):
        for parts in (None, [], {}, "text", 4):
            with self.subTest(parts=parts), self.assertRaises(ValidationFailure) as caught:
                validation.merge_translations([("scope", parts)], catalogue.ENGLISH_PACK, fail=fail)
            self.assertEqual(caught.exception.reason, "parts")
            self.assertEqual(caught.exception.fields["component"], "scope")
        for part in (None, [], "text", 4):
            with self.subTest(part=part), self.assertRaises(ValidationFailure) as caught:
                validation.merge_translations([("scope", ({}, part))], catalogue.ENGLISH_PACK, fail=fail)
            self.assertEqual(caught.exception.reason, "mapping")
            self.assertEqual(caught.exception.fields["part_index"], 1)
            self.assertEqual(caught.exception.fields["component"], "scope")

    def test_invalid_mapping_keys_values_and_unknown_keys_refuse(self):
        cases = (({4: "value"}, "key_type"), ({"family.scope": None}, "value_type"),
                 ({"family.scope": 4}, "value_type"), ({"field.undeclared_fixture": "value"}, "unknown_key"))
        for words, reason in cases:
            with self.subTest(words=words), self.assertRaises(ValidationFailure) as caught:
                validation.merge_translations([("scope", (words,))], catalogue.ENGLISH_PACK, fail=fail)
            self.assertEqual(caught.exception.reason, reason)
            self.assertEqual(caught.exception.fields["component"], "scope")
            self.assertEqual(caught.exception.fields["part_index"], 0)

    def test_duplicate_keys_retain_both_declaration_locations(self):
        for components, expected in (
                ([("scope", ({"family.scope": "uno"}, {"family.scope": "dos"}))], ("scope", 1)),
                ([("scope", ({"family.scope": "uno"},)), ("manage", ({"family.scope": "dos"},))], ("manage", 0))):
            with self.subTest(components=components), self.assertRaises(ValidationFailure) as caught:
                validation.merge_translations(components, catalogue.ENGLISH_PACK, fail=fail)
            self.assertEqual(caught.exception.reason, "duplicate_key")
            fields = caught.exception.fields
            self.assertEqual((fields["first_component"], fields["first_part_index"]), ("scope", 0))
            self.assertEqual((fields["component"], fields["part_index"]), expected)
            self.assertEqual(fields["key"], "family.scope")

    def test_missing_merged_reference_key_refuses(self):
        pack = dict(catalogue.ENGLISH_PACK)
        del pack["family.scope"]
        with self.assertRaises(ValidationFailure) as caught:
            validation.validate_merged(pack, catalogue.ENGLISH_PACK, families=contract.FAMILIES,
                areas=contract.AREAS, verbs=contract.VERBS, leaves=contract.LEAVES, fail=fail)
        self.assertEqual(caught.exception.reason, "missing_key")
        self.assertEqual(caught.exception.fields["key"], "family.scope")

    def test_templates_allow_reordering_repetition_and_escaped_literal_braces(self):
        key = "doc.page.verb_title"
        validate({key: "{verb} {family} {area} {family} {{literal}}"})

    def test_templates_refuse_changed_fields_access_conversions_specs_and_bad_braces(self):
        key = "doc.page.verb_title"
        invalid = ("{family} {area}", "{family} {area} {verb} {extra}", "{family} {area} {verb",
                   "{family} {area} {}", "{family} {area} {0}", "{family} {area} {verb.name}",
                   "{family} {area} {verb[0]}", "{family} {area} {verb!r}", "{family} {area} {verb!s}",
                   "{family} {area} {verb!a}", "{family} {area} {verb!z}", "{family} {area} {verb:>10}",
                   "{family} {area} {verb:{width}}")
        for text in invalid:
            with self.subTest(text=text), self.assertRaises(ValidationFailure) as caught:
                validate({key: text})
            self.assertEqual(caught.exception.reason, "template")
            self.assertEqual(caught.exception.fields["key"], key)

    def test_zero_field_formatted_key_cannot_gain_a_placeholder(self):
        keys = validation.formatted_keys(contract.LEAVES)
        zero = next(key for key in sorted(keys)
                    if not any(field is not None for _, field, _, _ in Formatter().parse(catalogue.ENGLISH_PACK[key])))
        with self.assertRaises(ValidationFailure) as caught:
            validate({zero: "unexpected {injected}"})
        self.assertEqual(caught.exception.reason, "template")
        self.assertEqual(caught.exception.fields["extra_fields"], ["injected"])

    def test_reference_signature_preserves_conversions_and_format_specifications(self):
        reference = dict(catalogue.ENGLISH_PACK)
        reference["doc.page.verb_title"] = "{family!s} {area:>8} {verb!r}"
        validate({"doc.page.verb_title": "{verb!r} {area:>8} {family!s} {verb!r}"}, reference=reference)
        with self.assertRaises(ValidationFailure) as caught:
            validate({"doc.page.verb_title": "{family} {area} {verb}"}, reference=reference)
        self.assertEqual(caught.exception.reason, "template")
        self.assertEqual(caught.exception.fields["changed_fields"], ["area", "family", "verb"])

    def test_literal_json_help_is_not_admitted_as_a_format_template(self):
        formatted = validation.formatted_keys(contract.LEAVES)
        raw = [key for key, value in catalogue.ENGLISH_PACK.items()
               if key not in formatted and ("{" in value or "}" in value)]
        self.assertTrue(raw)
        values = {key: 'JSON literal: {"title": "árbol", "items": [{"body": "{unchanged}"}]}' for key in raw}
        validate(values)

    def test_token_syntax_refuses_empty_flags_prefix_errors_and_whitespace(self):
        for key, values in (
                ("family.scope", ("", "two words", "-scope", "scope=other", "scope/other", "scope\n", " scope")),
                ("flag.output_json", ("", "json", "-json", "---json", "--two words", "--json=1", "--")),
                ("flag.help", ("-help", "--two words"))):
            for value in values:
                with self.subTest(key=key, value=value), self.assertRaises(ValidationFailure) as caught:
                    validate({key: value})
                self.assertEqual(caught.exception.reason, "token")
                self.assertEqual(caught.exception.fields["key"], key)

    def test_collisions_are_checked_after_fallback_within_each_admitted_domain(self):
        cases = ({"family.scope": "ADAPT"}, {"area.plan": "program"}, {"verb.search": "RETURN"},
                 {"flag.output_json": "--HELP"}, {"flag.id": "--output_json"},
                 {"family.scope": "café", "family.adapt": "CAFE\u0301"},
                 {"flag.id": "--café", "flag.output_json": "--CAFE\u0301"})
        for words in cases:
            with self.subTest(words=words), self.assertRaises(ValidationFailure) as caught:
                validate(words)
            self.assertEqual(caught.exception.reason, "collision")
            self.assertTrue(caught.exception.fields["domain"])
            self.assertNotEqual(caught.exception.fields["key"], caught.exception.fields["other_key"])

    def test_distinct_domains_may_reuse_the_same_surface(self):
        validate({"family.scope": "plan"})
        validate({"flag.regenerate": "--id"})

    def test_translations_cannot_claim_another_admitted_canonical_identity(self):
        cases = (
            {"family.scope": "adapt", "family.adapt": "adaptar"},
            {"area.plan": "program", "area.program": "programa"},
            {"verb.search": "return", "verb.return": "retornar"},
            {"flag.id": "--help", "flag.help": "--ayuda"},
            {"flag.id": "--output_json", "flag.output_json": "--json"},
        )
        for words in cases:
            with self.subTest(words=words), self.assertRaises(ValidationFailure) as caught:
                validate(words)
            self.assertEqual(caught.exception.reason, "collision")
            self.assertNotEqual(caught.exception.fields["key"], caught.exception.fields["other_key"])

    def test_optional_finite_domains_validate_syntax_and_collisions(self):
        domains = {"unanswered_order": ("unanswered_order.current", "unanswered_order.oldest")}
        validate({"unanswered_order.current": "reciente", "unanswered_order.oldest": "antiguo"},
                 finite_domains=domains)
        for value, reason in (("oldest", "collision"), ("two words", "token")):
            with self.subTest(value=value), self.assertRaises(ValidationFailure) as caught:
                validate({"unanswered_order.current": value}, finite_domains=domains)
            self.assertEqual(caught.exception.reason, reason)
            self.assertEqual(caught.exception.fields["domain"], "unanswered_order")

    def test_normalization_is_nfc_casefold_nfc_without_compatibility_or_accent_folding(self):
        self.assertEqual(validation.normalize_token("CAFE\u0301"), "café")
        self.assertEqual(validation.normalize_token("\u01f0"), "\u01f0")
        self.assertEqual(validation.normalize_token("Straße"), validation.normalize_token("STRASSE"))
        self.assertNotEqual(validation.normalize_token("ｓｃｏｐｅ"), validation.normalize_token("scope"))
        self.assertNotEqual(validation.normalize_token("sсope"), validation.normalize_token("scope"))
        self.assertNotEqual(validation.normalize_token("cafe"), validation.normalize_token("café"))


class CatalogueAdmissionChecks(unittest.TestCase):
    def setUp(self):
        catalogue.forget()
        self.addCleanup(catalogue.forget)
        self.setting = self.enterContext(patch.object(catalogue, "pack_name", return_value="spanish"))
        self.components = {}
        self.importer = Mock(side_effect=self._import_language)
        self.enterContext(patch.object(catalogue, "load_parts", self.importer))

    def _import_language(self, owner, language):
        requested = f"{owner}.languages.{language}"
        for component, parts in self.components.items():
            if owner == f"kaizen_components.{component}" and language == self.setting.return_value:
                if isinstance(parts, Exception):
                    raise parts
                return parts
        raise ModuleNotFoundError(f"No module named {requested!r}", name=requested)

    def _use(self, words):
        self.components = {"scope": (words,)}
        catalogue.forget()

    def _invalid(self, reason):
        with self.assertRaises(KaizenDenied) as caught:
            catalogue.active_language()
        denied = caught.exception
        self.assertEqual(denied.code, "DENIED_LANGUAGE_PACK_INVALID")
        self.assertEqual(denied.exit_code, 2)
        self.assertEqual(denied.fields["validation_reason"], reason)
        self.assertEqual(denied.fields["setting"], "cli.language_pack")
        self.assertTrue(denied.fields["required_action"])
        self.assertIsNone(catalogue._ACTIVE["name"])
        self.assertIsNone(catalogue._ACTIVE["pack"])
        return denied

    def test_invalid_name_is_refused_before_import_and_cache_publication(self):
        self.setting.return_value = "../spanish"
        self._invalid("name")
        self.importer.assert_not_called()

    def _warning(self, key):
        return next(warning for warning in catalogue.language_warnings() if warning["key"] == key)

    def test_missing_parts_serves_english_for_that_owner_and_names_the_file(self):
        self.components = {"scope": PackDataError("parts", issue="missing",
                            path="scope/languages/spanish/__init__.py")}
        key = next(key for key, owner in catalogue._ENGLISH_OWNERS.items() if owner == "kaizen_components.scope")
        self.assertEqual(catalogue.active_language(), "spanish")
        self.assertEqual(catalogue.word(key), catalogue.ENGLISH_PACK[key])
        warning = self._warning(key)
        self.assertEqual((warning["language"], warning["reason"]), ("spanish", "parts"))
        self.assertEqual(warning["file"], "scope/languages/spanish/__init__.py")
        self.assertEqual(warning["repair"], catalogue.ENGLISH_PACK["language_pack.action.parts"])

    def test_colliding_overlay_falls_back_per_key_and_a_repair_serves_on_the_next_load(self):
        self._use({"family.scope": "adapt", "error.language_pack_invalid": "untrusted error override"})
        self.assertEqual(catalogue.word("family.scope"), "scope")
        self.assertEqual(catalogue.word("family.adapt"), "adapt")
        self.assertEqual(catalogue.word("error.language_pack_invalid"), "untrusted error override")
        warning = self._warning("family.scope")
        self.assertEqual((warning["language"], warning["reason"]), ("spanish", "collision"))
        self.assertEqual(warning["repair"], catalogue.ENGLISH_PACK["language_pack.action.collision"])
        self.assertEqual([warning["key"] for warning in catalogue.language_warnings()], ["family.scope"])
        self._use({"family.scope": "alcance"})
        self.assertEqual(catalogue.word("family.scope"), "alcance")
        self.assertEqual(catalogue.language_warnings(), [])
        self.assertEqual(catalogue.active_language(), "spanish")

    def test_output_flag_spelled_as_help_falls_back_and_the_runner_answers_with_a_warning(self):
        self._use({"flag.output_json": "--help"})
        output, errors = io.StringIO(), io.StringIO()
        handler = Mock(return_value={"status": "OK"})
        with patch.object(runner, "_resolve_service", return_value=handler), \
                patch("kaizen_components.project_check.check"):
            with redirect_stdout(output), redirect_stderr(errors):
                code = runner.savmi_main(["scope", "plan", "search", "--output_json"])
        self.assertEqual(code, 0)
        self.assertEqual(errors.getvalue(), "")
        handler.assert_called_once()
        answer = json.loads(output.getvalue())
        self.assertEqual(answer["status"], "OK")
        warning = next(warning for warning in answer["language_warnings"] if warning["key"] == "flag.output_json")
        self.assertEqual((warning["language"], warning["reason"]), ("spanish", "collision"))
        self.assertTrue(warning["file"])

    def test_nfc_and_case_match_selectors_flags_help_and_json_without_changing_values(self):
        self._use({"family.scope": "ámbito", "area.plan": "planificación", "verb.search": "búsqueda",
                   "flag.query": "--consulta", "flag.help": "--guía", "flag.output_json": "--jéson"})
        nfd = lambda value: unicodedata.normalize("NFD", value.upper())
        opaque = "CAFE\u0301 /Path/Archivo"
        parsed = parser.parse([nfd("ámbito"), nfd("planificación"), nfd("búsqueda"),
                               nfd("--consulta"), opaque, nfd("--jéson")])
        self.assertEqual((parsed.leaf.family, parsed.leaf.area, parsed.leaf.verb), ("scope", "plan", "search"))
        self.assertEqual(parsed.options, {"--query": opaque, "--output_json": True})
        self.assertIsInstance(parser.parse([nfd("--guía")]), parser.HelpRequest)
        self.assertIsInstance(parser.parse([nfd("ámbito"), nfd("planificación"), nfd("--guía")]), parser.HelpRequest)
        self.assertTrue(catalogue.json_requested([nfd("--jéson")]))
        self.assertEqual(catalogue.canonical_flag(nfd("--consulta"), ("--query",)), "--query")

    def test_compatibility_confusables_and_accentless_substitutions_remain_refused(self):
        self.setting.return_value = "english"
        for token in ("ｓｃｏｐｅ", "sсope"):
            with self.subTest(token=token), self.assertRaises(KaizenDenied) as caught:
                parser.parse([token, "plan", "search"])
            self.assertEqual(caught.exception.code, "DENIED_UNKNOWN_FAMILY")
        self.setting.return_value = "spanish"
        self._use({"family.scope": "ámbito", "flag.help": "--guía", "flag.output_json": "--jéson"})
        with self.assertRaises(KaizenDenied) as caught:
            parser.parse(["ambito", "plan", "search"])
        self.assertEqual(caught.exception.code, "DENIED_UNKNOWN_FAMILY")
        self.assertIsNone(catalogue.canonical_flag("--jeson", ("--output_json",)))
        self.assertFalse(catalogue.json_requested(["--jeson"]))
        with self.assertRaises(KaizenDenied):
            parser.parse(["--guia"])

    def test_canonical_translated_and_mixed_inputs_resolve_identically(self):
        self._use({"family.scope": "ámbito", "area.plan": "planificación", "verb.search": "buscar",
                   "flag.query": "--consulta", "flag.limit": "--límite", "flag.help": "--ayuda",
                   "flag.output_json": "--salida_json"})
        opaque = "CAFE\u0301 /Path/Archivo"
        invocations = (
            ["scope", "plan", "search", "--query", opaque, "--limit", "7", "--output_json"],
            ["ámbito", "planificación", "buscar", "--consulta", opaque, "--límite", "7", "--salida_json"],
            ["scope", "planificación", "search", "--consulta", opaque, "--limit", "7", "--salida_json"],
        )
        for argv in invocations:
            with self.subTest(argv=argv):
                parsed = parser.parse(argv)
                self.assertIs(parsed.leaf, contract.LEAVES[("scope", "plan", "search")])
                self.assertEqual(parsed.options, {"--query": opaque, "--limit": "7", "--output_json": True})
        self.assertEqual(parser.parse(["scope", "plan", "--help"]),
                         parser.parse(["ámbito", "planificación", "--ayuda"]))
        self.assertTrue(catalogue.json_requested(["--output_json"]))
        self.assertTrue(catalogue.json_requested(["--salida_json"]))
        self.assertEqual(catalogue.surface("family", "scope"), "ámbito")

    def test_raw_json_help_survives_the_real_loader_without_formatting(self):
        keys = validation.formatted_keys(contract.LEAVES)
        key = next(key for key, value in catalogue.ENGLISH_PACK.items() if key not in keys and "{" in value)
        text = '{"título": "{valor literal}", "items": [{"id": "ámbito"}]}'
        self._use({key: text})
        self.assertEqual(catalogue.word(key), text)


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "pure",
    "subjects": ["kaizen_components.savmi.catalogue.validation", "kaizen_components.savmi.catalogue",
                 "kaizen_components.savmi.parser"],
}
