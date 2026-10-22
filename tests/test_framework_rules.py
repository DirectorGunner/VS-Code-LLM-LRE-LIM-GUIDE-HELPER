"""Focused checks for the framework-rule ingestion: the rule sentence that opens each of the six
numbered sections of KAIZEN_SYSTEM.md becomes KS-0..KS-5, a section count other than six or a
section that opens with a block instead of a sentence answers the typed denial, and the framework
document on disk parses."""

from __future__ import annotations

import unittest
from pathlib import Path

from kaizen_components.denials import KaizenDenied
from kaizen_components.doctrine.rule_itemizer import _parse_ks

ROOT = Path(__file__).resolve().parents[1]
SOURCE = "docs/KAIZEN_SYSTEM.md"
TITLES = ("The Blueprint of this framework", "Scope", "Adapt", "Verify", "Manage", "Improve")
RULES = tuple(f"Layer {number} must hold its rule." for number in range(6))
IDS = tuple(f"KS-{number}" for number in range(6))


def framework(openers):
    """Numbered sections whose first paragraphs are ``openers``, each followed by prose the ingestion ignores; an
    opener of None leaves its section with no text at all."""
    text = "# Kaizen System\n\nIntroductory prose the ingestion ignores.\n\n"
    for number, (title, opener) in enumerate(zip(TITLES, openers), start=1):
        text += f"## {number}. {title}\n\n"
        if opener is not None:
            text += f"{opener}\n\nMore prose about {title}.\n\n- a list item\n\n```text\nfence\n```\n\n"
    return text


class FrameworkRuleChecks(unittest.TestCase):
    def test_each_section_opening_sentence_becomes_its_rule(self):
        rows, findings = _parse_ks(framework(RULES), SOURCE)
        self.assertEqual(findings, [])
        self.assertEqual([row["id"] for row in rows], list(IDS))
        self.assertEqual([row["rule_text"] for row in rows], list(RULES))
        self.assertEqual([row["source_anchor"] for row in rows], list(TITLES))
        self.assertEqual({(row["family"], row["status"], row["source_doc"]) for row in rows}, {("KS", "approved", SOURCE)})

    def test_a_wrapped_first_paragraph_is_joined(self):
        openers = ("Layer 0 must hold\nits rule,\n  wrapped.", *RULES[1:])
        rows, _findings = _parse_ks(framework(openers), SOURCE)
        self.assertEqual(rows[0]["rule_text"], "Layer 0 must hold its rule, wrapped.")

    def test_five_sections_are_refused(self):
        text = framework(RULES)
        text = text[:text.index("## 6.")]
        with self.assertRaises(KaizenDenied) as denied:
            _parse_ks(text, SOURCE)
        self.assertEqual(denied.exception.code, "DENIED_DOCTRINE_KS_COVERAGE")
        self.assertEqual(denied.exception.fields["declared_sections"], [1, 2, 3, 4, 5])

    def test_a_section_opening_with_a_block_is_refused(self):
        for opener in ("- a list item first", "1. a numbered item first", "```text", "| a | table |", "### a heading", "> a quote", None):
            with self.subTest(opener=opener):
                with self.assertRaises(KaizenDenied) as denied:
                    _parse_ks(framework((*RULES[:3], opener, *RULES[4:])), SOURCE)
                self.assertEqual(denied.exception.code, "DENIED_DOCTRINE_KS_COVERAGE")
                self.assertEqual((denied.exception.fields["rule_id"], denied.exception.fields["section"]), ("KS-3", "Verify"))

    def test_the_framework_document_on_disk_parses(self):
        rows, findings = _parse_ks((ROOT / SOURCE).read_text(encoding="utf-8"), SOURCE)
        self.assertEqual(findings, [])
        self.assertEqual([row["id"] for row in rows], list(IDS))
        for row in rows:
            self.assertTrue(row["rule_text"], row["source_anchor"])


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core",
    "subjects": [
        "kaizen_components.denials",
        "kaizen_components.doctrine.rule_itemizer",
    ],
    "effect": "filesystem",
}


if __name__ == "__main__":
    unittest.main()
