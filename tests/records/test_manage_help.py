"""Progressive Manage help keeps noun discovery separate from executable leaf guidance."""

from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from kaizen_components.manage import reports
from kaizen_components.savmi import catalogue
from kaizen_components.savmi import help_text
from kaizen_components.manage import rules_service as manage_rules
from kaizen_components.savmi import parser
from kaizen_components.savmi.contract import AREAS, LEAVES, VERBS
from kaizen_components.savmi.leaf_inputs import inputs_for


def _squeezed(text: str) -> str:
    """Text without whitespace, so wrapped lines compare equal wherever the wrap broke them, hyphens included."""

    return "".join(text.split())


class ManageHelpChecks(unittest.TestCase):
    def test_five_noun_pages_follow_scope_plan_structure(self):
        for noun in ("rules", "definitions", "report", "cli", "database"):
            with self.subTest(noun=noun):
                page = help_text.render_area("manage", noun)
                rows = page.split("Verbs:\n", 1)[1].split("\n\nDetails:", 1)[0]
                names = [row.split()[0] for row in rows.splitlines() if not row.startswith("   ")]
                self.assertEqual(names, list(VERBS["manage", noun]))
                self.assertIn(f"Details: kaizen.py manage {noun} <verb> --help", page)
                self.assertNotIn("request_id", page)
                for verb in VERBS["manage", noun]:
                    purpose = _squeezed(catalogue.word(f"help.leaf.manage.{noun}.{verb}.purpose"))
                    self.assertIn(purpose, _squeezed(rows))
                    self.assertIn(purpose, _squeezed(help_text.render_leaf("manage", noun, verb)))

    def test_hash_examples_execute_a_read_without_payload(self):
        config = SimpleNamespace(namespace_id="fixture", scope="project")
        for noun in ("rules", "definitions"):
            with self.subTest(noun=noun):
                words = catalogue.example_text(LEAVES["manage", noun, "hash"]).split()
                parsed = parser.parse(words[1:])
                self.assertNotIn("--input_json", parsed.options)
                self.assertNotIn("--apply", parsed.options)
                with patch.object(manage_rules, 'command_context', return_value=(Path.cwd(), config)), \
                        patch.object(manage_rules, 'check_items', return_value={"integrity": "passed"}) as check, \
                        patch.object(manage_rules, '_payload', side_effect=AssertionError("unexpected payload")), \
                        patch.object(manage_rules, '_write', side_effect=AssertionError("unexpected write")):
                    self.assertEqual(manage_rules.execute(parsed.leaf, "hash", parsed.options), {"integrity": "passed"})
                check.assert_called_once()

    def test_payload_help_explains_mode_requirements(self):
        for noun in ("rules", "definitions"):
            for verb in ("create", "edit", "sync", "hash"):
                with self.subTest(noun=noun, verb=verb):
                    inputs = inputs_for("manage", noun, verb)
                    self.assertEqual(set(dict(inputs.required)), {"request_id"})
                    self.assertNotIn("request_id", dict(inputs.optional))
                    page = help_text.render_leaf("manage", noun, verb)
                    self.assertIn("Required combinations:", page)
                    self.assertIn("mode-dependent fields", page)
                    self.assertIn("--apply", page)
                    self.assertNotIn("  optional:", page)
        for noun in ("rules", "definitions"):
            self.assertIn("target=item, item, path and document", help_text.render_leaf("manage", noun, "create"))
            self.assertIn("source_path, path and document", help_text.render_leaf("manage", noun, "sync"))

    def test_definitions_help_excludes_rules_only_modes(self):
        for verb in VERBS["manage", "definitions"]:
            page = help_text.render_leaf("manage", "definitions", verb).casefold()
            for unrelated in ("machine", "design html", "retire_archive_id", "convert_archive_id"):
                self.assertNotIn(unrelated, page.replace("machine-readable", "json-readable"))
        self.assertIn("machine", help_text.render_leaf("manage", "rules", "edit"))
        self.assertIn("design HTML", help_text.render_leaf("manage", "rules", "sync"))

    def test_search_help_explains_defaults_and_report_choices_do_not_split(self):
        for noun in ("rules", "definitions"):
            page = " ".join(help_text.render_leaf("manage", noun, "search").split())
            self.assertIn("default 20, accepted range 1 through 100", page)
            self.assertIn("literal keyword or phrase; case-insensitive by default", page)
            self.assertIn("--case_sensitive", page)
        for verb in ("search", "create"):
            page = help_text.render_leaf("manage", "report", verb)
            for kind in reports.REPORT_MAP:
                self.assertIn(kind, page)

    def test_reference_leaves_explain_both_actions_and_default(self):
        for noun, verb in (("cli", "commands"), ("database", "schema")):
            page = " ".join(help_text.render_leaf("manage", noun, verb).split())
            for phrase in ("--regenerate", "--check", "No action displays this help", "cannot be combined", "write nothing"):
                self.assertIn(phrase, page)

    def test_family_ownership_and_root_vocabulary(self):
        self.assertIn("situation", AREAS["adapt"])
        self.assertEqual(set(VERBS["adapt", "situation"]), {"search", "report"})
        self.assertEqual(set(VERBS["manage", "gui"]), {"explorer", "monitor"})
        self.assertNotIn("policies", help_text.render_root())
        self.assertNotIn("policies", help_text.render_family("manage"))
        self.assertNotIn("effect:", help_text.render_all())


KAIZEN_TEST_DECLARATIONS = {"lane": "core", "effect": "pure",
    "subjects": ["kaizen_components.savmi.help_text", "kaizen_components.manage.rule_surface",
                 "kaizen_components.manage.languages.english.english_help",
                 "kaizen_components.manage.languages.english.english_examples"]}
