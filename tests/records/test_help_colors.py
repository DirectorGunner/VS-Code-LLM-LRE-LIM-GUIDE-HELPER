"""Selector colors preserve every help page's plain layout and terminal fallbacks."""

import ctypes
import io
import json
import os
import re
import unittest
from contextlib import redirect_stdout
from types import SimpleNamespace
from unittest.mock import Mock, patch

from kaizen_components.savmi import catalogue, help_text, runner
from kaizen_components.savmi.contract import AREAS, FAMILIES, LEAVES, VERBS


def color(kind, text):
    return help_text._ANSI[kind] + text + help_text._RESET


def uncolor(text):
    return re.sub(r"\x1b\[[0-9;]*m", "", text)


class HelpColorChecks(unittest.TestCase):
    def test_every_page_and_aggregate_keep_their_plain_layout(self):
        selectors = [(None, None, None)]
        for family in FAMILIES:
            selectors.append((family, None, None))
            selectors.extend((family, area, None) for area in AREAS[family])
        selectors.extend(LEAVES)
        for selector in selectors:
            with self.subTest(selector=selector):
                plain = help_text.render(*selector)
                colored = help_text.render(*selector, paint=color)
                self.assertEqual(uncolor(colored), plain)
                self.assertIn("\x1b[", colored)
        self.assertEqual(uncolor(help_text.render_all(color)), help_text.render_all())

    def test_usage_navigation_and_examples_share_the_root_palette(self):
        root = help_text.render_root(color)
        placeholders = " ".join(color(kind, f"<{kind}>") for kind in ("family", "area", "verb"))
        self.assertIn("kaizen.py " + placeholders, root)
        self.assertIn("kaizen.py " + color("family", "<family>") + " --help", root)
        self.assertIn(color("family", "ADAPT") + " " + color("area", "delegation"), root)
        family = help_text.render_family("adapt", color)
        self.assertIn("kaizen.py " + color("family", "adapt") + " " + color("area", "<area>"), family)
        for verb in VERBS["adapt", "delegation"]:
            self.assertIn(color("verb", verb), family)
        noun = help_text.render_area("adapt", "delegation", color)
        stem = color("family", "adapt") + " " + color("area", "delegation")
        self.assertIn("kaizen.py " + stem + " " + color("verb", "<verb>") + " --help", noun)
        for verb in VERBS["adapt", "delegation"]:
            self.assertIn("kaizen.py " + stem + " " + color("verb", verb) + " --help", noun)
            leaf = help_text.render_leaf("adapt", "delegation", verb, color)
            command = "kaizen.py " + stem + " " + color("verb", verb)
            self.assertGreaterEqual(leaf.count(command), 2)
        title = " ".join(color(kind, name) for kind, name in
                         (("family", "ADAPT"), ("area", "DELEGATION"), ("verb", "PREPARE")))
        self.assertIn(title + "\n\n", help_text.render_all(color))

    def test_wrapped_commands_color_each_selector_without_touching_whitespace(self):
        translated = dict(catalogue.ENGLISH_PACK)
        translated["help.area.adapt.delegation"] = "1. Read the design through scope question ask before acting."
        with patch.object(catalogue, "_pack", return_value=translated), patch.object(help_text, "_WIDTH", 37):
            plain = help_text.render_area("adapt", "delegation")
            colored = help_text.render_area("adapt", "delegation", color)
        self.assertIn("scope\n   question ask", plain)
        self.assertIn(color("family", "scope") + "\n   " + color("area", "question")
                      + " " + color("verb", "ask"), colored)
        self.assertEqual(uncolor(colored), plain)

    def test_verb_columns_color_only_names_and_preserve_alignment_and_descriptions(self):
        rows = [("ask", "Ask for decisions and return the answer."),
                ("prepare", "Prepare work; search and return stay ordinary prose.")]
        with patch.object(help_text, "_WIDTH", 38):
            plain = help_text._columns(rows)
            colored = help_text._columns(rows, kind="verb", paint=color)
        self.assertEqual([uncolor(line) for line in colored], plain)
        self.assertTrue(colored[0].startswith("  " + color("verb", "ask") + " " * 7))
        self.assertNotIn(color("verb", "return"), "\n".join(colored))
        self.assertNotIn(color("verb", "search"), "\n".join(colored))
        for verb in VERBS["adapt", "delegation"]:
            leaf = LEAVES["adapt", "delegation", verb]
            self.assertEqual(help_text._verb_row(leaf)[1],
                             catalogue.word(f"help.leaf.adapt.delegation.{verb}.purpose"))

    def test_help_pages_omit_effect_metadata(self):
        self.assertNotIn("effect:", help_text.render_all())
        for key in (("verify", "delegation", "check"), ("adapt", "delegation", "prepare")):
            purpose = catalogue.word(f"help.leaf.{key[0]}.{key[1]}.{key[2]}.purpose")
            self.assertIn(purpose, " ".join(help_text.render_leaf(*key).split()))
        for verb in VERBS["manage", "intake"]:
            purpose_key = f"help.leaf.manage.intake.{verb}.purpose"
            purpose = catalogue.word(purpose_key) if catalogue.has_word(purpose_key) else ""
            self.assertEqual(help_text._verb_row(LEAVES["manage", "intake", verb]), (verb, purpose))
            self.assertNotIn("effect:", purpose.casefold())

    def test_active_localized_selectors_and_placeholders_are_colored(self):
        translated = dict(catalogue.ENGLISH_PACK)
        translated.update({"family.adapt": "adapter", "area.delegation": "deleguer", "verb.prepare": "preparer",
                           "family.scope": "cadrer", "area.question": "questionner", "verb.ask": "demander",
                           "help.usage_root": "usage: kaizen.py <famille> <objet> <action>",
                           "help.area.adapt.delegation": "1. Utiliser cadrer questionner demander.",
                           "help.leaf.adapt.delegation.prepare.purpose": "Preparer le travail.",
                           "help.leaf.adapt.delegation.prepare": "    kaizen.py adapter deleguer preparer --help"})
        with patch.object(catalogue, "_pack", return_value=translated):
            for selector in ((None, None, None), ("adapt", None, None), ("adapt", "delegation", None),
                             ("adapt", "delegation", "prepare")):
                self.assertEqual(uncolor(help_text.render(*selector, paint=color)), help_text.render(*selector))
            self.assertIn(color("family", "<famille>"), help_text.render_root(color))
            self.assertIn(color("area", "<objet>"), help_text.render_root(color))
            self.assertIn(color("verb", "<action>"), help_text.render_root(color))
            self.assertIn(color("family", "ADAPTER"), help_text.render_root(color))
            self.assertIn(color("area", "deleguer"), help_text.render_family("adapt", color))
            command = " ".join(color(kind, value) for kind, value in
                               (("family", "cadrer"), ("area", "questionner"), ("verb", "demander")))
            self.assertIn(command, help_text.render_area("adapt", "delegation", color))
            self.assertIn(color("verb", "preparer"), help_text.render_leaf("adapt", "delegation", "prepare", color))
            self.assertEqual(help_text._paint_commands("scope question ask", color), "scope question ask")

    def test_unicode_selectors_keep_their_active_spelling(self):
        translated = dict(catalogue.ENGLISH_PACK)
        translated["verb.prepare"] = "größer"
        with patch.object(catalogue, "_pack", return_value=translated):
            self.assertIn(color("verb", "größer"), help_text.render_leaf("adapt", "delegation", "prepare", color))


class TerminalColorChecks(unittest.TestCase):
    def test_no_color_and_redirected_stdout_stay_plain(self):
        for isatty, no_color in ((True, "1"), (True, "0"), (False, "")):
            with self.subTest(isatty=isatty, no_color=no_color), patch.dict(os.environ, {"NO_COLOR": no_color}):
                with patch.object(help_text.sys, "stdout", Mock(isatty=Mock(return_value=isatty))):
                    self.assertIs(help_text.terminal_painter(), help_text.plain)

    def test_interactive_terminal_uses_palette(self):
        with patch.dict(os.environ, {"NO_COLOR": ""}), patch.object(help_text.sys, "platform", "linux"):
            with patch.object(help_text.sys, "stdout", Mock(isatty=Mock(return_value=True))):
                paint = help_text.terminal_painter()
        for kind in ("family", "area", "verb"):
            self.assertEqual(paint(kind, "selector"), color(kind, "selector"))

    def test_windows_console_failure_falls_back_to_plain(self):
        for readable, writable in ((0, 1), (1, 0)):
            kernel = Mock()
            kernel.GetConsoleMode.return_value = readable
            kernel.SetConsoleMode.return_value = writable
            with self.subTest(readable=readable, writable=writable), patch.dict(os.environ, {"NO_COLOR": ""}):
                with patch.object(help_text.sys, "platform", "win32"), patch.object(
                        help_text.sys, "stdout", Mock(isatty=Mock(return_value=True))):
                    with patch.object(ctypes, "windll", SimpleNamespace(kernel32=kernel), create=True):
                        self.assertIs(help_text.terminal_painter(), help_text.plain)

    def test_json_help_never_requests_terminal_color_or_a_service(self):
        output = io.StringIO()
        with redirect_stdout(output), patch.object(runner, "terminal_painter") as paint:
            with patch.object(runner, "_resolve_service", side_effect=AssertionError("help dispatched")):
                self.assertEqual(runner.savmi_main(["adapt", "delegation", "prepare", "--help", "--output_json"]), 0)
        paint.assert_not_called()
        self.assertEqual(json.loads(output.getvalue()),
                         {"status": "OK", "message": help_text.render_leaf("adapt", "delegation", "prepare")})

    def test_redirected_runner_help_is_plain(self):
        output = io.StringIO()
        with redirect_stdout(output), patch.dict(os.environ, {"NO_COLOR": ""}):
            self.assertEqual(runner.savmi_main(["adapt", "delegation", "--help"]), 0)
        self.assertEqual(output.getvalue(), help_text.render_area("adapt", "delegation") + "\n")


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "subjects": ["kaizen_components.savmi.help_text", "kaizen_components.savmi.runner"],
    "effect": "pure",
}
