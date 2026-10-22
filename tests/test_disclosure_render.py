"""Each instruction file renders from the synced sections that target it, the progressive disclosure list of the project
documents whose targets include it, and the critical items whose critical list names it, grouped under their
document's title; the baseline outputs differ only in their targeted sections, documents and items."""

import copy
import unittest

from kaizen_components.denials import KaizenDenied
from kaizen_components.doctrine.disclosure_render import render_disclosure_list, render_instructions, render_outputs
from tests.test_portable_metadata import metadata

SHARED = b"# Mechanics\n\nOwner mechanics.\n\n"
LIST = b"## Loaded on condition\n\n<!-- kaizen-disclosure -->\n<!-- /kaizen-disclosure -->\n\n"
AGENTS = b"## Agents only\n\nAgents text.\n\n"
CLAUDE = b"## Claude only\n\nClaude text.\n"
DEFINITIONS = b"## Critical Definitions\n\n{{critical:definitions}}\n\n"
RULES = b"## Rules and design specifications that bind all work\n\n{{critical:rules}}\n\n"
LINE = b": Widget behavior. When editing widgets.\n"


def section(ordinal, heading, targets, body):
    return {"ordinal": ordinal, "heading": heading, "targets": list(targets), "body": body.decode("utf-8"),
            "body_sha256": "0" * 64}


def synced(*sections):
    return {"sync_id": "bs_fixture", "sections": list(sections)}


class DisclosureChecks(unittest.TestCase):
    def setUp(self):
        self.documents = [("manual/Rules.md", metadata(document_id="rules")),
                          ("manual/layout example.html", metadata(document_id="design", kind="design-reference")),
                          ("local/machine.md", metadata(document_id="private", scope="machine", machine_id="a" * 64))]
        self.body = "  Exact **é** é\n\n- First\n- [Second](https://example.invalid/a)\n\n```python\nx = 1\n```\n "
        self.records = {"stable_rule": {"kind": "rule", "audience": "project", "body": self.body,
            "metadata": {"categories": ["all"]}, "placement": {"document_id": "rules", "display_id": "R-1", "order": 1}}}
        self.template = SHARED + LIST
        self.synced = synced(section(0, "", ("all",), SHARED), section(1, "Loaded on condition", ("all",), LIST),
                             section(2, "Agents only", ("agents",), AGENTS), section(3, "Claude only", ("claude",), CLAUDE))

    def test_disclosure_list_links_project_documents_root_relative_without_machine_material(self):
        output = render_disclosure_list(self.template, self.documents, "claude")
        self.assertIn(b"<!-- kaizen-disclosure -->\n- [Widget guidance](manual/layout%20example.html)" + LINE +
                      b"- [Widget guidance](manual/Rules.md)" + LINE, output)
        self.assertNotIn(b"local/machine", output)
        self.assertNotIn(b"a" * 64, output)
        self.assertTrue(output.startswith(SHARED))
        self.assertTrue(output.endswith(b"\n<!-- /kaizen-disclosure -->\n\n"))
        self.assertEqual(render_disclosure_list(output, self.documents, "claude"), output)
        for broken in (self.template.replace(b"<!-- /kaizen-disclosure -->\n", b""),
                       self.template.replace(b"<!-- kaizen-disclosure -->\n<!-- /kaizen-disclosure -->",
                                             b"<!-- /kaizen-disclosure -->\n<!-- kaizen-disclosure -->")):
            with self.subTest(broken=broken), self.assertRaises(KaizenDenied):
                render_disclosure_list(broken, self.documents, "claude")

    def test_each_output_lists_the_documents_it_is_targeted_by_that_have_a_loading_condition(self):
        unlisted = metadata(document_id="unlisted", title="Unlisted guidance")
        del unlisted["load_when"]
        documents = self.documents + [("manual/claude.md", metadata(document_id="claude_only", title="Claude guidance",
                                                                    targets=["claude"])),
                                      ("manual/unlisted.md", unlisted)]
        outputs = render_outputs(self.synced, documents, self.records)
        self.assertIn(b"- [Claude guidance](manual/claude.md)" + LINE, outputs["CLAUDE.md"])
        self.assertNotIn(b"manual/claude.md", outputs["AGENTS.md"])
        for name, rendered in outputs.items():
            with self.subTest(output=name):
                self.assertIn(b"- [Widget guidance](manual/Rules.md)" + LINE, rendered)
                self.assertNotIn(b"manual/unlisted.md", rendered)

    def test_each_output_carries_the_shared_sections_the_list_and_only_its_own_sections(self):
        outputs = render_outputs(self.synced, self.documents, self.records)
        self.assertEqual(list(outputs), ["AGENTS.md", "CLAUDE.md"])
        for name, stem, own in (("AGENTS.md", "agents", AGENTS), ("CLAUDE.md", "claude", CLAUDE)):
            shared = render_instructions(render_disclosure_list(self.template, self.documents, stem), self.records,
                                         self.documents, stem)
            self.assertEqual(outputs[name], shared + own)
        self.assertNotIn(b"Claude text", outputs["AGENTS.md"])
        self.assertNotIn(b"Agents text", outputs["CLAUDE.md"])

    def test_extra_stems_add_outputs_and_sections_render_in_ordinal_order(self):
        shared_by_two = b"## Gemini\n\nShared by two.\n\n"
        extra = synced(section(3, "Claude only", ("claude",), CLAUDE), section(2, "Gemini", ("agents", "gemini"), shared_by_two),
                       section(0, "", ("all",), SHARED), section(1, "Loaded on condition", ("all",), LIST))
        outputs = render_outputs(extra, self.documents, self.records)
        self.assertEqual(list(outputs), ["AGENTS.md", "CLAUDE.md", "GEMINI.md"])
        self.assertTrue(outputs["GEMINI.md"].startswith(b"# Mechanics\n\n"))
        self.assertTrue(outputs["GEMINI.md"].endswith(b"<!-- /kaizen-disclosure -->\n\n" + shared_by_two))
        self.assertEqual(outputs["GEMINI.md"], outputs["AGENTS.md"])
        self.assertNotIn(b"Shared by two", outputs["CLAUDE.md"])

    def test_a_template_without_rule_citations_renders_its_mechanics_and_list(self):
        plain = synced(section(0, "", ("all",), SHARED), section(1, "Loaded on condition", ("all",), LIST))
        outputs = render_outputs(plain, self.documents, self.records)
        for name, stem in (("AGENTS.md", "agents"), ("CLAUDE.md", "claude")):
            with self.subTest(output=name):
                self.assertEqual(outputs[name], render_disclosure_list(SHARED + LIST, self.documents, stem))
                self.assertTrue(outputs[name].startswith(b"# Mechanics\n\nOwner mechanics.\n\n"))
                self.assertNotIn(self.body.encode("utf-8"), outputs[name])

    def critical_record(self, kind, document_id, body, *, order=1, critical=("all",), **overrides):
        item_metadata: dict[str, object] = {"categories": ["docs"]} if kind == "rule" else {
            "semantic_key": "task_fixture", "category": "technical"}
        if critical is not None:
            item_metadata["critical"] = list(critical)
        return {"kind": kind, "audience": "project", "body": body, "term": "Task fixture" if kind == "definition" else "",
                "metadata": item_metadata,
                "placement": {"document_id": document_id, "display_id": f"ITEM-{order}", "order": order}, **overrides}

    def test_a_critical_item_renders_into_each_output_its_critical_list_names(self):
        records = {**self.records, "everywhere": self.critical_record("rule", "rules", "Every output body.\n"),
                   "claude_only": self.critical_record("rule", "rules", "Claude only body.\n", order=2, critical=("claude",))}
        outputs = render_outputs(synced(section(0, "", ("all",), SHARED + RULES + LIST)), self.documents, records)
        self.assertEqual({name: rendered.count(b"Every output body.") for name, rendered in outputs.items()},
                         {"AGENTS.md": 1, "CLAUDE.md": 1})
        self.assertEqual({name: rendered.count(b"Claude only body.") for name, rendered in outputs.items()},
                         {"AGENTS.md": 0, "CLAUDE.md": 1})

    def test_a_critical_item_in_draft_renders_into_no_output(self):
        records = {**self.records, "in_force": self.critical_record("rule", "rules", "Rule in force.\n"),
                   "drafted": self.critical_record("rule", "rules", "Rule in draft.\n", order=2)}
        records["drafted"]["metadata"]["status"] = "draft"
        outputs = render_outputs(synced(section(0, "", ("all",), SHARED + RULES + LIST)), self.documents, records)
        self.assertEqual({name: (rendered.count(b"Rule in force."), rendered.count(b"Rule in draft."))
                          for name, rendered in outputs.items()}, {"AGENTS.md": (1, 0), "CLAUDE.md": (1, 0)})

    def test_critical_items_group_under_their_document_titles_in_document_order(self):
        documents = self.documents + [
            ("handbook/terms.md", metadata(document_id="a_vocabulary", kind="definitions", title="Vocabulary")),
            ("policy/guidance.md", metadata(document_id="z_guidance", kind="rules", title="Guidance"))]
        records = {**self.records,
                   "second_term": self.critical_record("definition", "a_vocabulary", "Second definition body.\n", order=2,
                                                       term="Second term"),
                   "first_term": self.critical_record("definition", "a_vocabulary", "First definition body.\n", term="First term"),
                   "late_rule": self.critical_record("rule", "z_guidance", "Late guidance rule.\n", order=2),
                   "widget_rule": self.critical_record("rule", "rules", "Widget rule.\n"),
                   "early_rule": self.critical_record("rule", "z_guidance", "Early guidance rule.\n")}
        before = copy.deepcopy(records)
        rendered = render_instructions(DEFINITIONS + RULES, records, documents, "claude")
        self.assertEqual(rendered, b"## Critical Definitions\n\n### Vocabulary\n\n#### First term\n\nFirst definition body.\n\n\n"
                                   b"#### Second term\n\nSecond definition body.\n\n\n"
                                   b"## Rules and design specifications that bind all work\n\n"
                                   b"### Widget guidance\n\nWidget rule.\n\n\n"
                                   b"### Guidance\n\nEarly guidance rule.\n\n\nLate guidance rule.\n\n\n")
        self.assertEqual(render_instructions(DEFINITIONS + RULES, dict(reversed(list(records.items()))),
                                             list(reversed(documents)), "claude"), rendered)
        self.assertEqual(records, before)

    def test_critical_selection_excludes_private_omitted_and_wrong_document_kinds(self):
        documents = self.documents + [("other/terms.md", metadata(document_id="terms", kind="definitions"))]
        records = {**self.records,
                   "included": self.critical_record("definition", "terms", "Included critical definition."),
                   "ordinary_definition": self.critical_record("definition", "terms", "Omitted critical marker.", critical=None),
                   "machine_doc": self.critical_record("rule", "private", "Private machine document."),
                   "private_item": self.critical_record("rule", "rules", "Private item audience.", audience="machine"),
                   "wrong_kind": self.critical_record("rule", "terms", "Rule in a definition source."),
                   "wrong_definition": self.critical_record("definition", "rules", "Definition in a rule source."),
                   "design_item": self.critical_record("rule", "design", "Rule in a design reference."),
                   "unknown_document": self.critical_record("rule", "unpublished_source", "No published source document.")}
        result = render_instructions(SHARED + DEFINITIONS + RULES + LIST, records, documents, "claude")
        self.assertIn(b"Included critical definition.", result)
        for identity, record in records.items():
            if identity != "included":
                with self.subTest(identity=identity):
                    self.assertNotIn(record["body"].encode("utf-8"), result)

    def test_each_generated_output_contains_all_selected_critical_items_once(self):
        documents = self.documents + [("any/terms.md", metadata(document_id="terms", kind="definitions"))]
        body = "Exact critical Task definition.\n\nSecond paragraph.  \n"
        records = {**self.records, "task_definition": self.critical_record("definition", "terms", body),
                   "critical_rule": self.critical_record("rule", "rules", "Specific critical rule.", order=2)}
        template = synced(*self.synced["sections"], section(4, "Critical Definitions", ("all",), DEFINITIONS),
                          section(5, "Rules and design specifications that bind all work", ("all",), RULES),
                          section(6, "Third output", ("gemini",), b"## Third output\n\nExtra text.\n"))
        outputs = render_outputs(template, documents, records)
        self.assertEqual(set(outputs), {"AGENTS.md", "CLAUDE.md", "GEMINI.md"})
        for name, rendered in outputs.items():
            with self.subTest(output=name):
                self.assertEqual(rendered.count(body.encode("utf-8")), 1)
                self.assertEqual(rendered.count(b"Specific critical rule."), 1)
                self.assertNotIn(b"{{critical:", rendered)

    def test_only_the_selected_kind_requires_its_directive(self):
        documents = self.documents + [("any/terms.md", metadata(document_id="terms", kind="definitions"))]
        for kind, document_id, selected, other in (
                ("definition", "terms", b"{{critical:definitions}}", b"{{critical:rules}}"),
                ("rule", "rules", b"{{critical:rules}}", b"{{critical:definitions}}")):
            records = {**self.records, "critical_item": self.critical_record(kind, document_id, "Required prose.")}
            with self.subTest(kind=kind):
                result = render_instructions(SHARED + selected + b"\n" + LIST, records, documents, "claude")
                self.assertEqual(result.count(b"Required prose."), 1)
            for absent in (b"", other + b"\n", b"```text\n" + selected + b"\n```\n"):
                with self.subTest(kind=kind, absent=absent), self.assertRaises(KaizenDenied) as denied:
                    render_instructions(SHARED + absent + b"\n" + LIST, records, documents, "claude")
                self.assertEqual(denied.exception.code, "DENIED_RULE_DISCLOSURE")
                self.assertEqual(denied.exception.fields["entity_ids"], ["critical_item"])
                self.assertTrue(denied.exception.fields["required_action"])

    def test_mixed_selection_reports_only_the_kind_missing_a_directive(self):
        documents = self.documents + [("any/terms.md", metadata(document_id="terms", kind="definitions"))]
        records = {**self.records, "required_definition": self.critical_record("definition", "terms", "Definition body."),
                   "required_rule": self.critical_record("rule", "rules", "Rule body.")}
        for present, missing_id in ((DEFINITIONS, "required_rule"), (RULES, "required_definition")):
            with self.subTest(missing=missing_id), self.assertRaises(KaizenDenied) as denied:
                render_instructions(SHARED + present + LIST, records, documents, "claude")
            self.assertEqual(denied.exception.code, "DENIED_RULE_DISCLOSURE")
            self.assertEqual(denied.exception.fields["entity_ids"], [missing_id])

    def test_critical_kind_is_required_in_every_output_that_needs_it(self):
        documents = self.documents + [("any/terms.md", metadata(document_id="terms", kind="definitions"))]
        records = {**self.records, "required_definition": self.critical_record("definition", "terms", "Definition body."),
                   "required_rule": self.critical_record("rule", "rules", "Rule body.")}
        for definition_targets, rule_targets, missing_id in (
                (("agents",), ("all",), "required_definition"), (("all",), ("agents",), "required_rule")):
            partial = synced(*self.synced["sections"], section(4, "Critical Definitions", definition_targets, DEFINITIONS),
                             section(5, "Rules and design specifications that bind all work", rule_targets, RULES))
            with self.subTest(missing=missing_id), self.assertRaises(KaizenDenied) as denied:
                render_outputs(partial, documents, records)
            self.assertEqual(denied.exception.code, "DENIED_RULE_DISCLOSURE")
            self.assertEqual(denied.exception.fields["entity_ids"], [missing_id])

    def test_critical_expansion_refuses_malformed_nested_or_repeated_kinds(self):
        for kind in (b"definitions", b"rules"):
            selector = b"{{critical:" + kind + b"}}"
            invalid = (b"- " + selector, b"> " + selector, b"prefix " + selector,
                       selector + b" suffix", selector + b"  ", selector + b"\n\n" + selector,
                       b"# " + selector, b"### " + selector, b"{{critical:" + kind,
                       b"{{critical: " + kind + b"}}", b"{{critical:" + kind + b" }}",
                       b"{{critical :" + kind + b"}}", b"{{critical:}}", b"{{critical:unknown}}")
            for directive in invalid:
                with self.subTest(directive=directive), self.assertRaises(KaizenDenied) as denied:
                    render_instructions(SHARED + directive + b"\n\n" + LIST, self.records, self.documents, "claude")
                self.assertEqual(denied.exception.code, "DENIED_RULE_DISCLOSURE")

    def test_empty_critical_selectors_leave_one_blank_line(self):
        definitions, rules = b"{{critical:definitions}}\n", b"{{critical:rules}}\n"
        expected = render_instructions(self.template, self.records, self.documents, "claude")
        for selectors in (definitions, rules, definitions + b"\n" + rules, rules + b"\n" + definitions):
            for template in (SHARED + selectors + LIST, self.template + selectors.rstrip(b"\n")):
                with self.subTest(selectors=selectors, template=template):
                    self.assertEqual(render_instructions(template, self.records, self.documents, "claude"), expected)
        records = {**self.records, "everywhere": self.critical_record("rule", "rules", "Every output body.")}
        rendered = render_instructions(SHARED + definitions + b"\n" + rules + b"\n" + LIST, records, self.documents, "claude")
        self.assertEqual(rendered, SHARED + b"### Widget guidance\n\nEvery output body.\n\n" + LIST)

    def test_noncritical_and_mixed_content_need_a_route_for_each_target(self):
        declared = metadata(document_id="rules")
        del declared["load_when"]
        documents = [("manual/rules.md", declared)]
        records = copy.deepcopy(self.records)
        with self.assertRaises(KaizenDenied) as denied:
            render_instructions(SHARED + RULES + LIST, records, documents, "claude")
        self.assertEqual(denied.exception.fields["document_id"], "rules")
        self.assertEqual(denied.exception.fields["target"], "claude")
        records["stable_rule"]["metadata"]["critical"] = ["agents"]
        self.assertNotIn(self.body.encode(), render_instructions(SHARED + RULES + LIST, records, documents, "claude"))
        self.assertIn(self.body.encode(), render_instructions(SHARED + RULES + LIST, records, documents, "agents"))
        records["stable_rule"]["metadata"]["critical"] = ["all"]
        self.assertIn(self.body.encode(), render_instructions(SHARED + RULES + LIST, records, documents, "claude"))
        records["ordinary"] = copy.deepcopy(self.records["stable_rule"])
        with self.assertRaises(KaizenDenied):
            render_instructions(SHARED + RULES + LIST, records, documents, "claude")

    def test_fenced_critical_examples_remain_literal(self):
        selectors = b"{{critical:definitions}}\n\n{{critical:rules}}\n"
        examples = b"```text\n" + selectors + b"```\n\n"
        template = SHARED + selectors + examples + LIST
        expected = render_instructions(SHARED + examples + LIST, self.records, self.documents, "claude")
        result = render_instructions(template, self.records, self.documents, "claude")
        self.assertEqual(result, expected)
        self.assertIn(examples, result)
        self.assertEqual(result.count(b"{{critical:definitions}}"), 1)
        self.assertEqual(result.count(b"{{critical:rules}}"), 1)


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "pure",
    "subjects": ["kaizen_components.doctrine.disclosure_render"],
}
