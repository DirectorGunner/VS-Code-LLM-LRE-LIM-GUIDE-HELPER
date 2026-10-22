"""Runner prechecks use the canonical source-specific character repertoire."""

import unittest

from kaizen_components.reprose_engine.coordination.patch_validation import validate_patches
from kaizen_components.reprose_engine.runners.authoring_contract import defects
from kaizen_components.reprose_engine.classification.catalog import load_catalog
from kaizen_components.reprose_engine.verification.critical_tokens import critical_token_delta


class RunnerCharacterTests(unittest.TestCase):
    def check(self, source, replacement, **context):
        span = {"span_id": "example", "text": source, **context}
        patches = [{"span_id": "example", "replacement_text": replacement}]
        rows = defects([span], patches)
        return span, patches, [finding for row in rows for finding in row["findings"]]

    def test_source_unicode_is_preserved_without_local_refusal(self):
        for source, replacement in (
            ("This maps InputNode \u2192 OutputNode.", "Mapping: InputNode \u2192 OutputNode."),
            ("The caf\u00e9 is open.", "Open: the caf\u00e9."),
        ):
            with self.subTest(source=source):
                span, patches, findings = self.check(source, replacement)
                self.assertEqual(findings, [])
                validate_patches(patches, [span], error=ValueError)

    def test_introduced_unicode_and_controls_are_still_refused(self):
        for char in ("\u2192", "\u00e9", "\x1a", "\x00", "\x7f"):
            with self.subTest(char=char):
                span, patches, findings = self.check("The buffer is read.", f"Read {char} the buffer.")
                character_findings = [row for row in findings if row["code"] == "LOCAL_CHARACTERS"]
                self.assertEqual(character_findings[0]["characters"], [f"U+{ord(char):04X}"])
                with self.assertRaises(ValueError):
                    validate_patches(patches, [span], error=ValueError)

    def test_heading_and_context_repertoire_match_canonical_policy(self):
        for field in ("heading", "context"):
            with self.subTest(field=field):
                span, patches, findings = self.check("Read the buffer.", "Read the caf\u00e9 buffer.", **{field: "caf\u00e9"})
                self.assertEqual(findings, [])
                validate_patches(patches, [span], error=ValueError)

    def test_entity_substitution_still_loses_the_protected_arrow(self):
        delta = critical_token_delta("InputNode \u2192 OutputNode", "InputNode &rarr; OutputNode")
        self.assertEqual([row["value"] for row in delta["lost"]], ["\u2192"])
        self.assertEqual([row["value"] for row in delta["added"]], ["&rarr;"])

    def test_instructions_do_not_contradict_source_repertoire(self):
        catalog = load_catalog()
        instructions = catalog.files[catalog.presentations["common.mixed-prose"]["instructions_file"]]
        self.assertIn("characters already present", instructions)
        self.assertIn("Do not replace protected characters with HTML entities", instructions)


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "pure",
    "subjects": [
        "kaizen_components.reprose_engine.classification.catalog",
        "kaizen_components.reprose_engine.coordination.patch_validation",
        "kaizen_components.reprose_engine.runners.authoring_contract",
        "kaizen_components.reprose_engine.verification.critical_tokens",
    ],
}


if __name__ == "__main__":
    unittest.main()
