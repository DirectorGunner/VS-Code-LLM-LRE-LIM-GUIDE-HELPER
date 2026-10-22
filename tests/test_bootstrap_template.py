"""The template reader splits sections at level-two headings, reads each section's output targets, keeps
every authored byte except the marker lines, and denies a malformed template naming the line."""

import hashlib
from pathlib import Path
import unittest

from kaizen_components.denials import KaizenDenied
from kaizen_components.doctrine.bootstrap_template import ALL, outputs, read_template

FIXTURE = (
    b"# Title\n\nPreamble text.\n\n"
    b"## Shared\n<!-- kaizen-section {\"targets\": [\"all\"]} -->\n\nShared text.\n\n"
    b"## Agents only\n<!-- kaizen-section {\"targets\": [\"agents\"]} -->\n\nAgents text.\n\n"
    b"## Claude only\n<!-- kaizen-section {\"targets\": [\"claude\"]} -->\n\nClaude text.\n\n"
    b"## Unmarked\n\n### Nested\n\nDefault text.\n\n"
    b"```\n## not a heading\n<!-- kaizen-section {\"targets\": [\"x\"]} -->\n```\n\n"
    b"## Loaded on condition\n\n<!-- kaizen-disclosure -->\n<!-- /kaizen-disclosure -->\n"
)


def marked(replacement: bytes, old: bytes = b"<!-- kaizen-section {\"targets\": [\"agents\"]} -->") -> bytes:
    assert FIXTURE.count(old) == 1
    return FIXTURE.replace(old, replacement)


class TemplateReaderChecks(unittest.TestCase):
    def setUp(self):
        self.template = read_template(FIXTURE, "docs/BOOTSTRAP.md")

    def test_sections_carry_ordinal_heading_targets_and_marker_free_bodies(self):
        self.assertEqual(self.template.sha256, hashlib.sha256(FIXTURE).hexdigest())
        self.assertEqual([(s.ordinal, s.heading, s.targets) for s in self.template.sections], [
            (0, "", (ALL,)), (1, "Shared", (ALL,)), (2, "Agents only", ("agents",)),
            (3, "Claude only", ("claude",)), (4, "Unmarked", (ALL,)), (5, "Loaded on condition", (ALL,)),
        ])
        self.assertEqual(self.template.sections[0].body, b"# Title\n\nPreamble text.\n\n")
        self.assertEqual(self.template.sections[2].body, b"## Agents only\n\nAgents text.\n\n")
        self.assertIn(b"<!-- kaizen-section {\"targets\": [\"x\"]} -->", self.template.sections[4].body)
        joined = b"".join(section.body for section in self.template.sections)
        self.assertEqual(joined, FIXTURE.replace(b"<!-- kaizen-section {\"targets\": [\"all\"]} -->\n", b"")
                         .replace(b"<!-- kaizen-section {\"targets\": [\"agents\"]} -->\n", b"")
                         .replace(b"<!-- kaizen-section {\"targets\": [\"claude\"]} -->\n", b""))
        spans = [(s.start, s.end) for s in self.template.sections]
        self.assertEqual(spans[0][0], 0)
        self.assertEqual(spans[-1][1], len(FIXTURE))
        self.assertTrue(all(spans[i][1] == spans[i + 1][0] for i in range(len(spans) - 1)))

    def test_targets_select_outputs(self):
        agents = [s.heading for s in self.template.sections if s.renders_into("agents")]
        claude = [s.heading for s in self.template.sections if s.renders_into("claude")]
        self.assertEqual(agents, ["", "Shared", "Agents only", "Unmarked", "Loaded on condition"])
        self.assertEqual(claude, ["", "Shared", "Claude only", "Unmarked", "Loaded on condition"])
        self.assertEqual(outputs(s.targets for s in self.template.sections), ("AGENTS.md", "CLAUDE.md"))
        extra = read_template(marked(b"<!-- kaizen-section {\"targets\": [\"agents\", \"gemini\"]} -->"), "t")
        self.assertEqual(outputs(s.targets for s in extra.sections), ("AGENTS.md", "CLAUDE.md", "GEMINI.md"))
        self.assertTrue(extra.sections[2].renders_into("gemini"))

    def assert_denied(self, raw: bytes, reason: str, line: int | None = None):
        with self.assertRaises(KaizenDenied) as denied:
            read_template(raw, "docs/BOOTSTRAP.md")
        self.assertEqual(denied.exception.code, "DENIED_BOOTSTRAP_TEMPLATE")
        self.assertEqual(denied.exception.fields["reason"], reason)
        if line is not None:
            self.assertEqual(denied.exception.fields["line"], line)

    def test_marker_placement_is_enforced(self):
        self.assert_denied(marked(b"\n<!-- kaizen-section {\"targets\": [\"agents\"]} -->", b"\nAgents text."),
                           "section marker must be the first non-blank line after a level-two heading", 13)
        self.assert_denied(marked(b"<!-- kaizen-section {\"targets\": [\"all\"]} -->\n# Title", b"# Title"),
                           "section marker must be the first non-blank line after a level-two heading", 1)
        self.assert_denied(marked(b"<!-- kaizen-section {\"targets\": [\"agents\"]} -->\n"
                                  b"<!-- kaizen-section {\"targets\": [\"claude\"]} -->"),
                           "section marker must be the first non-blank line after a level-two heading", 12)

    def test_marker_contents_are_validated(self):
        cases = [
            (b"<!-- kaizen-section not json -->", "section marker is not a JSON object"),
            (b"<!-- kaizen-section [\"agents\"] -->", "section marker must carry only a targets list"),
            (b"<!-- kaizen-section {\"targets\": [\"agents\"], \"x\": 1} -->", "section marker must carry only a targets list"),
            (b"<!-- kaizen-section {\"targets\": []} -->", "targets must be a non-empty list"),
            (b"<!-- kaizen-section {\"targets\": \"agents\"} -->", "targets must be a non-empty list"),
            (b"<!-- kaizen-section {\"targets\": [\"Agents\"]} -->", "a target is all or a lowercase output stem"),
            (b"<!-- kaizen-section {\"targets\": [\"agents\", \"agents\"]} -->", "repeated target"),
            (b"<!-- kaizen-section {\"targets\": [\"all\", \"agents\"]} -->", "all stands alone"),
        ]
        for replacement, reason in cases:
            with self.subTest(marker=replacement):
                self.assert_denied(marked(replacement), reason, 11)

    def test_region_and_selector_shape_are_enforced(self):
        self.assert_denied(FIXTURE.replace(b"<!-- /kaizen-disclosure -->\n", b""),
                           "exactly one progressive disclosure region is required")
        self.assert_denied(FIXTURE + b"<!-- kaizen-disclosure -->\n",
                           "exactly one progressive disclosure region is required")
        self.assert_denied(FIXTURE.replace(b"<!-- kaizen-disclosure -->\n<!-- /kaizen-disclosure -->",
                                           b"<!-- /kaizen-disclosure -->\n<!-- kaizen-disclosure -->"),
                           "progressive disclosure region is reversed")
        self.assert_denied(FIXTURE.replace(b"<!-- kaizen-disclosure -->\n", b"<!-- kaizen-disclosure -->\n- old list\n"),
                           "progressive disclosure region must be empty", 34)
        self.assert_denied(FIXTURE.replace(b"# Title\n", b"# Title\r\n"), "template must use LF line endings", 1)

    def test_a_template_of_the_two_critical_selectors_and_the_region_alone_reads(self):
        raw = b"{{critical:definitions}}\n\n{{critical:rules}}\n\n<!-- kaizen-disclosure -->\n<!-- /kaizen-disclosure -->\n"
        template = read_template(raw, "docs/BOOTSTRAP.md")
        self.assertEqual([(s.ordinal, s.heading, s.targets, s.body) for s in template.sections], [(0, "", (ALL,), raw)])
        self.assertEqual(outputs(s.targets for s in template.sections), ("AGENTS.md", "CLAUDE.md"))

    def test_standalone_critical_kinds_preserve_the_authored_template(self):
        definitions = b"{{critical:definitions}}\n"
        rules = b"{{critical:rules}}\n"
        for selectors in (definitions, rules, definitions + rules, rules + definitions):
            raw = FIXTURE.replace(b"Shared text.\n", b"Shared text.\n\n" + selectors)
            with self.subTest(selectors=selectors):
                result = read_template(raw, "arbitrary/bootstrap.md")
                self.assertIn(selectors, result.sections[1].body)
                self.assertEqual(result.sha256, hashlib.sha256(raw).hexdigest())
                self.assertEqual(result.sections[1].targets, (ALL,))
                self.assertEqual(result.sections[1].heading, "Shared")

    def test_repository_template_places_both_kinds_in_its_critical_section(self):
        source = Path(__file__).resolve().parents[1] / "docs" / "BOOTSTRAP.md"
        template = read_template(source.read_bytes(), "docs/BOOTSTRAP.md")
        for selector in (b"{{critical:definitions}}", b"{{critical:rules}}"):
            matches = [section for section in template.sections if selector in section.body]
            with self.subTest(selector=selector):
                self.assertEqual(len(matches), 1)
                self.assertEqual(matches[0].heading, "Critical Rules and Definitions")
                self.assertEqual(matches[0].targets, (ALL,))
                self.assertEqual(matches[0].body.splitlines().count(selector), 1)

    def test_malformed_nested_and_repeated_critical_kinds_refuse(self):
        for kind in (b"definitions", b"rules"):
            selector = b"{{critical:" + kind + b"}}"
            invalid = (b"- " + selector, b"> " + selector, b"    " + selector, b"prefix " + selector,
                       selector + b" suffix", selector + b"  ", selector + b"\n\n" + selector,
                       b"{{critical: " + kind + b"}}", b"{{critical:" + kind + b" }}",
                       b"{{critical :" + kind + b"}}", b"{{critical:" + kind)
            for replacement in invalid + (b"{{critical:}}", b"{{critical:unknown}}"):
                raw = FIXTURE.replace(b"Shared text.", replacement)
                with self.subTest(replacement=replacement), self.assertRaises(KaizenDenied) as denied:
                    read_template(raw, "docs/BOOTSTRAP.md")
                self.assertEqual(denied.exception.code, "DENIED_BOOTSTRAP_TEMPLATE")
                self.assertEqual(denied.exception.fields["source"], "docs/BOOTSTRAP.md")
                self.assertTrue(denied.exception.fields["required_action"])

    def test_fenced_critical_examples_are_inert(self):
        selectors = b"{{critical:definitions}}\n\n{{critical:rules}}\n"
        examples = b"```text\n" + selectors + b"- {{critical:definitions}}\n```\n"
        raw = FIXTURE.replace(b"Shared text.\n", selectors + b"\n" + examples)
        template = read_template(raw, "docs/BOOTSTRAP.md")
        self.assertIn(examples, template.sections[1].body)
        self.assertEqual(template.sections[1].body.count(b"{{critical:definitions}}"), 3)
        self.assertEqual(template.sections[1].body.count(b"{{critical:rules}}"), 2)


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "pure",
    "subjects": ["kaizen_components.doctrine.bootstrap_template"],
}


if __name__ == "__main__":
    unittest.main()
