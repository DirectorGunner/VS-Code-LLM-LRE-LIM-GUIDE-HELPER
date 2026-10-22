"""Language packages preserve English coverage and translate the command surface."""

from __future__ import annotations

import ast
import io
import re
import unittest
from collections.abc import Mapping
from contextlib import redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from kaizen_components.denials import KaizenDenied
from kaizen_components.language_pack_data import load_parts, read_topic
from kaizen_components.reprose_engine.conformance import texts as conformance
from kaizen_components.savmi import catalogue, parser, runner


OWNERS = catalogue.OWNERS
REPOSITORY_ROOT = Path(catalogue.__file__).resolve().parents[3]
PART_WORDS = re.compile(
    r"\bpart (one|two|three|four|five|six|seven|eight|nine|ten|\d+)\b|\bother parts?\b",
    re.I,
)


def package_name(owner: str, language: str = "french") -> str:
    return f"{owner}.languages.{language}"


class LanguagePackChecks(unittest.TestCase):
    def setUp(self):
        catalogue.forget()
        self.addCleanup(catalogue.forget)
        self.setting = self.enterContext(patch.object(catalogue, "pack_name", return_value="english"))

    def use_language(self, components, name="french"):
        """Supply package exports or import failures without modifying global imports."""
        self.setting.return_value = name

        def import_language(owner, language):
            requested = package_name(owner, language)
            for component, parts in components.items():
                if requested == package_name("kaizen_components." + component, name):
                    if isinstance(parts, Exception):
                        raise parts
                    return parts
            raise ModuleNotFoundError(f"No module named {requested!r}", name=requested)

        importer = Mock(side_effect=import_language)
        self.enterContext(patch.object(catalogue, "load_parts", importer))
        catalogue.forget()
        return importer

    def test_english_packages_cover_every_key_without_duplicates(self):
        self.assertEqual(catalogue.ENGLISH, "english")
        self.assertIsInstance(OWNERS, tuple)
        self.assertEqual(len(OWNERS), len(set(OWNERS)))
        self.assertTrue({"kaizen_components", "setup", "kaizen_components.transcriptor",
                         "kaizen_components.graph"}.issubset(OWNERS))
        merged = {}
        for owner in OWNERS:
            with self.subTest(owner=owner):
                parts = load_parts(owner, "english")
                self.assertIsInstance(parts, tuple)
                owner_words = {}
                for part in parts:
                    self.assertIsInstance(part, Mapping)
                    self.assertFalse(set(part) & set(merged), "Duplicate canonical keys in PARTS")
                    self.assertTrue(all(isinstance(key, str) and isinstance(value, str)
                                        for key, value in part.items()))
                    owner_words.update(part)
                    merged.update(part)
                module_words = {}
                folder = REPOSITORY_ROOT.joinpath(*owner.split("."), "languages", "english")
                modules = sorted(folder.glob("*.py"))
                self.assertTrue(modules)
                for path in modules:
                    if path.name == "__init__.py" or (owner, path.stem) == (conformance.OWNER, conformance.topic("english")):
                        continue
                    words = read_topic(owner, "english", path.stem)
                    self.assertIsInstance(words, dict)
                    self.assertFalse(set(words) & set(module_words))
                    module_words.update(words)
                self.assertEqual(owner_words, module_words)
        self.assertEqual(frozenset(merged), catalogue.keys())
        self.assertEqual(merged, catalogue.ENGLISH_PACK)
        self.assertEqual(catalogue.word("family.scope"), "scope")
        self.assertEqual(catalogue.word("flag.output_json"), "--output_json")

    def test_language_module_docstrings_do_not_name_parts(self):
        paths = sorted(path for owner in OWNERS
                       for path in REPOSITORY_ROOT.joinpath(*owner.split("."), "languages").rglob("*.py"))
        self.assertTrue(paths)
        for path in paths:
            with self.subTest(path=str(path.relative_to(REPOSITORY_ROOT))):
                tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
                self.assertIsNone(PART_WORDS.search(ast.get_docstring(tree) or ""))

    def test_partial_component_translation_falls_back_to_english(self):
        importer = self.use_language({"adapt": ({"family.adapt": "adapter"},)})
        self.assertEqual(catalogue.word("family.adapt"), "adapter")
        self.assertEqual(catalogue.word("family.scope"), "scope")
        self.assertEqual(catalogue.surface_flag("--output_json"), "--output_json")
        self.assertTrue(catalogue.has_word("family.scope"))
        self.assertFalse(catalogue.has_word("missing.contract.key"))
        self.assertCountEqual([call.args for call in importer.call_args_list],
                              [(owner, "french") for owner in OWNERS])

    def test_empty_existing_package_uses_english_fallback(self):
        self.use_language({"adapt": ()})
        self.assertEqual(catalogue.word("family.adapt"), "adapt")

    def test_unknown_language_has_the_typed_denial_and_folder_remedy(self):
        name = "missing_language_for_contract_test"
        self.use_language({}, name=name)
        with self.assertRaises(KaizenDenied) as caught:
            catalogue.word("family.adapt")
        self.assertEqual(caught.exception.code, "DENIED_LANGUAGE_PACK_UNKNOWN")
        self.assertEqual(caught.exception.exit_code, 2)
        self.assertEqual(caught.exception.fields, {
            "setting": "cli.language_pack",
            "value": name,
            "required_action": (
                "declare a language folder that exists, such as english, "
                "for cli.language_pack in configuration.toml"
            ),
        })
        self.setting.return_value = "english"
        self.assertEqual(catalogue.word("family.adapt"), "adapt")

    def test_dependency_failures_propagate_after_a_valid_component(self):
        for missing_name in ("translation_dependency", "kaizen_components.manage.languages",
                             package_name("kaizen_components.manage") + ".missing_dependency", None):
            with self.subTest(missing_name=missing_name):
                error = ModuleNotFoundError("language dependency failed", name=missing_name)
                self.use_language({"savmi": ({"family.adapt": "adapter"},), "manage": error})
                with self.assertRaises(ModuleNotFoundError) as caught:
                    catalogue.word("family.adapt")
                self.assertIs(caught.exception, error)

    def test_other_import_failures_are_not_unknown_language_denials(self):
        error = ImportError("invalid language dependency")
        self.use_language({"savmi": ({"family.adapt": "adapter"},), "manage": error})
        with self.assertRaises(ImportError) as caught:
            catalogue.word("family.adapt")
        self.assertIs(caught.exception, error)

    def test_duplicate_translation_keys_serve_the_first_declaration_with_a_warning(self):
        examples = (
            {"adapt": ({"family.adapt": "adapter"}, {"family.adapt": "modifier"})},
            {"adapt": ({"family.adapt": "adapter"},), "manage": ({"family.adapt": "modifier"},)},
        )
        for components in examples:
            with self.subTest(components=components):
                self.use_language(components)
                self.assertEqual(catalogue.word("family.adapt"), "adapter")
                warnings = catalogue.language_warnings()
                self.assertEqual([(warning["key"], warning["reason"]) for warning in warnings],
                                 [("family.adapt", "duplicate_key")])
                self.assertTrue(warnings[0]["repair"])

    def test_forget_rereads_the_setting_and_reloads_the_language(self):
        importer = self.use_language({"adapt": ({"family.adapt": "adapter"},)})
        self.assertEqual(catalogue.word("family.adapt"), "adapter")
        loaded = importer.call_count
        self.assertEqual(loaded, len(OWNERS))
        self.setting.return_value = "english"
        self.assertEqual(catalogue.word("family.adapt"), "adapter")
        self.assertEqual(importer.call_count, loaded)
        self.setting.assert_called_once_with()
        catalogue.forget()
        self.assertEqual(catalogue.word("family.adapt"), "adapt")
        self.assertEqual(self.setting.call_count, 2)
        self.assertEqual(importer.call_count, loaded)
        self.setting.return_value = "french"
        catalogue.forget()
        self.assertEqual(catalogue.word("family.adapt"), "adapter")
        self.assertEqual(importer.call_count, 2 * loaded)

    def test_active_language_stays_with_cached_text_until_forget(self):
        importer = self.use_language({"adapt": ({"family.adapt": "adapter"},)})
        self.assertEqual(catalogue.active_language(), "french")
        self.assertEqual(catalogue.word("family.adapt"), "adapter")
        self.setting.return_value = "english"
        self.assertEqual(catalogue.active_language(), "french")
        self.assertEqual(catalogue.word("family.adapt"), "adapter")
        self.setting.assert_called_once_with()
        self.assertEqual(importer.call_count, len(OWNERS))
        catalogue.forget()
        self.assertEqual(catalogue.active_language(), "english")
        self.assertEqual(catalogue.word("family.adapt"), "adapt")
        self.assertEqual(self.setting.call_count, 2)

    def test_component_overlays_feed_canonical_selectors_flags_and_templates(self):
        self.use_language({
            "savmi": ({"flag.id": "--identifiant", "flag.output_json": "--json"},),
            "adapt": (
                {"family.adapt": "adapter", "area.delegation": "deleguer", "verb.prepare": "preparer"},
                {
                    "example.payload.identified": "cmd {family} {area} {verb} {flag_id} {identifier} {flag_input_json} request.json {flag_output_json}",
                    "identifier.packet": "PAQUET",
                    "effect.store": "Ecrire {verb} {area}",
                },
            ),
        })
        invocation = parser.parse(
            ["ADAPTER", "DELEGUER", "PREPARER", "--IDENTIFIANT", "packet", "--JSON"])
        self.assertIsInstance(invocation, parser.Invocation)
        self.assertEqual((invocation.leaf.family, invocation.leaf.area, invocation.leaf.verb),
                         ("adapt", "delegation", "prepare"))
        self.assertEqual(invocation.options, {"--id": "packet", "--output_json": True})
        self.assertEqual(catalogue.flag_words()["flag_id"], "--identifiant")
        self.assertEqual(catalogue.canonical("family", "ADAPTER", ("adapt", "scope")), "adapt")
        self.assertIsNone(catalogue.canonical("family", "absent", ("adapt", "scope")))
        self.assertIsNone(catalogue.canonical_flag("--absent", ("--id", "--output_json")))
        leaf = SimpleNamespace(family="adapt", area="delegation", verb="prepare",
                               effect="effect.store", example="example.payload.identified",
                               identifier="identifier.packet")
        self.assertEqual(catalogue.example_text(leaf),
                         "cmd adapter deleguer preparer --identifiant PAQUET --input_json request.json --json")
        self.assertEqual(catalogue.effect_text(leaf), "Ecrire preparer deleguer")

    def test_translated_help_and_json_flags_reach_runner_without_dispatch(self):
        self.use_language({
            "savmi": ({"flag.help": "--aide", "flag.output_json": "--json"},),
            "adapt": ({"family.adapt": "adapter", "area.delegation": "deleguer",
                       "verb.prepare": "preparer"},),
        })
        output = io.StringIO()
        with patch.object(runner, "_resolve_service", side_effect=AssertionError("help dispatched")) as service:
            with patch.object(runner, "terminal_painter") as painter, redirect_stdout(output):
                result = runner.savmi_main(["adapter", "deleguer", "preparer", "--aide", "--json"])
        self.assertEqual(result, 0)
        service.assert_not_called()
        painter.assert_not_called()
        self.assertIn("adapter deleguer preparer", output.getvalue())
        self.assertIn("--json", output.getvalue())
        self.assertNotIn("\x1b[", output.getvalue())


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core",
    "subjects": ["kaizen_components.savmi.catalogue"],
    "effect": "pure",
}
