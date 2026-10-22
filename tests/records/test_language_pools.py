"""Language texts pooled by owner: a broken pack falls back per key, warns, and never refuses a command."""

from __future__ import annotations

from contextlib import redirect_stderr, redirect_stdout
import io
import json
import os
from pathlib import Path
import unittest
from unittest.mock import Mock, patch

from kaizen_components import language_pack_data
from kaizen_components.denials import KaizenDenied
from kaizen_components.language_pack_data import PackDataError
from kaizen_components.savmi import catalogue, contract, parser, runner
from kaizen_components.savmi.catalogue import pack_check

TEMPLATE_KEY = "campaign.helper.lock.reentered"
BROKEN_FILE = "kaizen_components/scope/languages/spanish/spanish_fixture.py"


class LanguagePoolChecks(unittest.TestCase):
    def setUp(self):
        catalogue.forget()
        self.addCleanup(catalogue.forget)
        root = Path(os.environ["KAIZEN_TEST_FIXTURE_ROOT"]) / self._testMethodName
        root.mkdir()
        self.enterContext(patch.object(pack_check, "CACHE_PATH", root / "language_check.json"))
        self.setting = self.enterContext(patch.object(catalogue, "pack_name", return_value="spanish"))
        self.components = {}
        self.enterContext(patch.object(catalogue, "load_parts", Mock(side_effect=self._load)))

    def _load(self, owner, language):
        if language == catalogue.ENGLISH:
            return language_pack_data.load_parts(owner, language)
        parts = self.components.get(owner.removeprefix("kaizen_components."))
        if parts is None:
            requested = f"{owner}.languages.{language}"
            raise ModuleNotFoundError(f"No module named {requested!r}", name=requested)
        if isinstance(parts, Exception):
            raise parts
        return parts

    def _use(self, components):
        self.components = components
        catalogue.forget()

    def _warning(self, key):
        return next(warning for warning in catalogue.language_warnings() if warning["key"] == key)

    def test_an_owner_that_does_not_load_serves_english_for_its_keys_only(self):
        self._use({"scope": PackDataError("mapping", path=BROKEN_FILE, issue="declaration"),
                   "adapt": ({"family.adapt": "adaptar"},)})
        self.assertEqual(catalogue.word("family.adapt"), "adaptar")
        self.assertEqual(catalogue.word("family.scope"), "scope")
        warning = self._warning("family.scope")
        self.assertEqual((warning["language"], warning["reason"], warning["file"]),
                         ("spanish", "mapping", BROKEN_FILE))
        self.assertEqual(warning["repair"], catalogue.ENGLISH_PACK["language_pack.action.mapping"])
        self.assertEqual([warning["key"] for warning in catalogue.language_warnings()], ["family.scope"])
        self.assertIn(BROKEN_FILE, catalogue.language_problems()[0])

    def test_two_colliding_words_fall_back_while_the_other_words_stay_translated(self):
        self._use({"scope": ({"family.scope": "alcance"},),
                   "adapt": ({"family.adapt": "alcance"},), "verify": ({"family.verify": "verificar"},)})
        self.assertEqual(catalogue.word("family.scope"), "scope")
        self.assertEqual(catalogue.word("family.adapt"), "adapt")
        self.assertEqual(catalogue.word("family.verify"), "verificar")
        self.assertEqual({(warning["key"], warning["reason"]) for warning in catalogue.language_warnings()},
                         {("family.scope", "collision"), ("family.adapt", "collision")})

    def test_a_translation_with_a_changed_template_falls_back(self):
        self._use({"reprose_engine": ({TEMPLATE_KEY: "la misma cerradura no entra dos veces: {ruta}"},)})
        expected = catalogue.ENGLISH_PACK[TEMPLATE_KEY].format(path="x.lock")
        self.assertEqual(catalogue.word(TEMPLATE_KEY, path="x.lock"), expected)
        self.assertEqual(self._warning(TEMPLATE_KEY)["reason"], "template")

    def test_a_key_no_pack_declares_answers_its_last_resort(self):
        self.setting.return_value = catalogue.ENGLISH
        self._use({})
        self.assertEqual(catalogue.word("family.undeclared_fixture"), "undeclared_fixture")
        self.assertEqual(catalogue.word("flag.undeclared_fixture"), "--undeclared_fixture")
        self.assertEqual(catalogue.word("no.such.key", count=2), "no.such.key (count=2)")
        self.assertEqual(self._warning("no.such.key")["reason"], "missing_key")

    def test_a_text_that_cannot_take_its_values_falls_back(self):
        self.setting.return_value = catalogue.ENGLISH
        self._use({})
        self.assertEqual(catalogue.word(TEMPLATE_KEY, other=1), TEMPLATE_KEY + " (other=1)")
        self.assertEqual(self._warning(TEMPLATE_KEY)["reason"], "template")

    def test_an_english_owner_that_does_not_load_leaves_other_commands_resolving(self):
        self.setting.return_value = catalogue.ENGLISH

        def english(owner, language):
            if owner == "kaizen_components.scope":
                raise PackDataError("mapping", path="kaizen_components/scope/languages/english/english_fixture.py",
                                    issue="declaration")
            return language_pack_data.load_parts(owner, language)

        with patch.object(catalogue, "load_parts", side_effect=english):
            texts, owners, problems = catalogue._english()
        self.assertNotIn("family.scope", texts)
        self.assertEqual(problems[0]["component"], "kaizen_components.scope")
        with patch.object(catalogue, "ENGLISH_PACK", texts), patch.object(catalogue, "_ENGLISH_OWNERS", owners), \
                patch.object(catalogue, "_ENGLISH_LOAD_PROBLEMS", problems):
            catalogue.forget()
            for argv in (["scope", "plan", "search"], ["adapt", "task", "complete"]):
                with self.subTest(argv=argv):
                    parsed = parser.parse(argv)
                    self.assertIs(parsed.leaf, contract.LEAVES[tuple(argv)])
            self.assertEqual(catalogue.word("family.scope"), "scope")
            files, undeclared = catalogue.language_problems()
            self.assertIn("kaizen_components/scope/languages/english/english_fixture.py", files)
            self.assertIn("family.scope", undeclared)

    def test_the_runner_answer_carries_language_warnings(self):
        self._use({"scope": ({"family.scope": "alcance"},), "adapt": ({"family.adapt": "alcance"},)})
        output, errors = io.StringIO(), io.StringIO()
        with redirect_stdout(output), redirect_stderr(errors):
            code = runner.savmi_main(["scope", "plan", "--help", "--output_json"])
        self.assertEqual((code, errors.getvalue()), (0, ""))
        answer = json.loads(output.getvalue())
        warning = next(warning for warning in answer["language_warnings"] if warning["key"] == "family.scope")
        self.assertEqual(set(warning), {"key", "language", "reason", "file", "repair"})
        self.assertEqual((warning["language"], warning["reason"]), ("spanish", "collision"))
        self.assertTrue(warning["file"])
        self.assertTrue(warning["repair"])

    def test_an_unchanged_pack_reads_the_cache_and_a_changed_text_checks_again(self):
        check = Mock(wraps=pack_check._check)
        with patch.object(pack_check, "_check", check):
            self._use({"adapt": ({"family.adapt": "adaptar"},)})
            self.assertEqual(catalogue.word("family.adapt"), "adaptar")
            catalogue.forget()
            self.assertEqual(catalogue.word("family.adapt"), "adaptar")
            self.assertEqual(check.call_count, 1)
            self.assertTrue(pack_check.CACHE_PATH.is_file())
            self._use({"adapt": ({"family.adapt": "modificar"},)})
            self.assertEqual(catalogue.word("family.adapt"), "modificar")
            self.assertEqual(check.call_count, 2)

    def test_an_invalid_pack_name_still_refuses(self):
        self.setting.return_value = "../spanish"
        with self.assertRaises(KaizenDenied) as caught:
            catalogue.word("family.scope")
        self.assertEqual(caught.exception.code, "DENIED_LANGUAGE_PACK_INVALID")
        self.assertEqual(caught.exception.fields["validation_reason"], "name")


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "filesystem",
    "subjects": ["kaizen_components.savmi.catalogue", "kaizen_components.savmi.catalogue.pack_check",
                 "kaizen_components.savmi.runner"],
}
