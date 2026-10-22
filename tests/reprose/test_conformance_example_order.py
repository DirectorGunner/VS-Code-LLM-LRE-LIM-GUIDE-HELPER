"""Example ordering follows document role and retains source dependencies and exact code bytes."""

KAIZEN_TEST_DECLARATIONS = {"lane": "core", "effect": "filesystem", "subjects": [
    "kaizen_components.reprose_engine.conformance.example_order",
    "kaizen_components.reprose_engine.conformance.pipeline"]}

import unittest

from tests.reprose import conformance_fixture as fx

ENTRY = "---\nname: fixture\ndescription: Use when working with examples.\n---\n\nRead the guide.\n"
PAGE = "references/examples/printing-results.md"
README = "## Sources and license\n\n[Official source](https://example.com/docs). Licensed under AGPL-3.0.\n"


class ExampleOrder(unittest.TestCase):
    def run_page(self, text):
        campaign = fx.Campaign(self, {"SKILL.md": ENTRY, "README.md": README, PAGE: text})
        campaign.start()
        caller = fx.Scripted()
        results = campaign.drive(caller)
        self.assertEqual(campaign.stage(), "review")
        self.assertEqual(campaign.read("review.json")["condition"], "verified")
        output = (campaign.folder / "candidate" / PAGE).read_text(encoding="utf-8")
        self.assertEqual((campaign.folder / "candidate/README.md").read_text(encoding="utf-8"), README)
        audit = next(result["result"] for result in results if result["kind"] == "audit")
        return campaign, caller, output, audit

    def test_guide_examples_move_before_explanation_with_code_bytes_preserved(self):
        for heading, language, body in (("Tutorial", "python", "print('ready')\n"),
                                         ("Guide", "json", '{"ready": true}\n')):
            with self.subTest(language=language):
                fence = f"```{language}\n{body}```\n"
                source = f"# {heading}\n\nThe following example prints the result:\n\n{fence}"
                campaign, caller, output, audit = self.run_page(source)
                self.assertIn(fence, output)
                self.assertLess(output.index(fence), output.index("The preceding example prints the result."))
                self.assertEqual(audit["example_order"]["changed"], 1)
                self.assertGreaterEqual(audit["example_order"]["seconds"], 0)
                repairs = campaign.read("proposal.json")["repairs"]
                self.assertTrue(any(item["kind"] == "content" for item in repairs))
                self.assertTrue(caller.requests("review"))

    def test_prerequisite_stays_before_its_code(self):
        intro = "Before running the following example, create a queue:"
        source = f"# Tutorial\n\n{intro}\n\n```python\nprint('ready')\n```\n"
        _campaign, _caller, output, _audit = self.run_page(source)
        self.assertLess(output.index(intro), output.index("```python"))

    def test_api_reference_signature_and_parameters_keep_their_order(self):
        intro = "The following example prints the result:"
        source = (f"# API Reference\n\n{intro}\n\n```python\nprint('ready')\n```\n\n"
                  "| Parameter | Value |\n| --- | --- |\n| item | Input item |\n")
        _campaign, _caller, output, _audit = self.run_page(source)
        self.assertLess(output.index(intro), output.index("```python"))
        self.assertLess(output.index("```python"), output.index("| Parameter |"))

    def test_unknown_document_role_does_not_guess_an_order(self):
        intro = "The following example prints the result:"
        source = f"# Queue details\n\n{intro}\n\n```python\nprint('ready')\n```\n"
        _campaign, _caller, output, _audit = self.run_page(source)
        self.assertLess(output.index(intro), output.index("```python"))

    def test_conditions_and_multiple_directional_references_are_not_blindly_recast(self):
        for intro in ("The following example requires a configured queue:",
                      "The following example prints the values listed below:"):
            with self.subTest(intro=intro):
                source = f"# Tutorial\n\n{intro}\n\n```python\nprint('ready')\n```\n"
                _campaign, _caller, output, _audit = self.run_page(source)
                self.assertLess(output.index(intro), output.index("```python"))

    def test_unicode_prose_offsets_preserve_literal_code(self):
        fence = "```python\nprint('caf\u00e9')\n```\n"
        source = f"# Tutorial\n\nThe following example prints caf\u00e9:\n\n{fence}"
        _campaign, _caller, output, audit = self.run_page(source)
        self.assertIn(fence, output)
        self.assertLess(output.index(fence), output.index("The preceding example prints caf\u00e9."))
        self.assertEqual(audit["example_order"]["changed"], 1)
