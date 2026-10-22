"""Delegation leaf declarations route every read/write and publish specification inputs."""

import json
import re
import unittest
from unittest.mock import patch

from kaizen_components import delegation_reads
from kaizen_components.adapt import delegation_records
from kaizen_components.adapt import service as adapt_service
from kaizen_components.savmi import catalogue
from kaizen_components.manage import command_doc
from kaizen_components.savmi import help_text
from kaizen_components.savmi import parser
from kaizen_components.savmi.leaf_inputs import LEAF_INPUTS


class DelegationSurfaceChecks(unittest.TestCase):
    def test_each_leaf_routes_its_anchor_and_payload(self):
        payload = {"title": "Packet", "summary": "A packet.", "body": "Assignment."}
        for verb, module, name in (("prepare", delegation_records, "prepare_packet"),
                                   ("accept", delegation_records, "accept_packet"),
                                   ("return", delegation_reads, "read_packet")):
            with self.subTest(verb=verb):
                invocation = parser.parse(["adapt", "delegation", verb, "--id", "selected"])
                with patch.object(module, name, return_value={"status": "OK"}) as handler:
                    with patch.object(adapt_service, '_payload', return_value=payload) as read_payload:
                        self.assertEqual(adapt_service.execute(invocation.leaf, invocation.options), {"status": "OK"})
                if verb == "return":
                    handler.assert_called_once_with("selected")
                    read_payload.assert_not_called()
                else:
                    handler.assert_called_once_with("selected", payload)

    def test_search_passes_all_native_filters_without_reading_payload(self):
        invocation = parser.parse(["adapt", "delegation", "search", "--id", "target", "--query", "needle",
                                   "--status", "unanswered", "--limit", "7"])
        with patch.object(delegation_reads, "search_packets", return_value={"records": []}) as search:
            with patch.object(adapt_service, '_payload', side_effect=AssertionError("read requested payload")):
                adapt_service.execute(invocation.leaf, invocation.options)
        search.assert_called_once_with(query="needle", status="unanswered", anchor="target", limit=7)

    def test_body_fields_match_writers_and_all_four_specification_inputs_are_declared(self):
        for verb in ("prepare", "accept"):
            leaf = LEAF_INPUTS["adapt", "delegation", verb]
            self.assertEqual({field for field, _ in leaf.required}, {"title", "summary", "body"})
            self.assertEqual({field for field, _ in leaf.optional},
                             {"payload_json", "task_ids"} if verb == "prepare" else {"payload_json"})
        for area in ("plan", "research"):
            for verb in ("create", "revise"):
                self.assertIn("design_spec_path", dict(LEAF_INPUTS["scope", area, verb].optional))


class DelegationHelpChecks(unittest.TestCase):
    def test_noun_lists_eight_steps_and_routes_to_each_verb_without_expanding_payloads(self):
        page = help_text.render_area("adapt", "delegation")
        self.assertEqual(re.findall(r"^(\d+)\. ", page, re.MULTILINE), list(map(str, range(1, 9))))
        for verb in ("prepare", "return", "search", "accept"):
            route = f"kaizen.py adapt delegation {verb} --help"
            self.assertIn(route, page)
            parser.parse(route.split()[1:])
        self.assertNotIn('"design_spec_path"', page)
        self.assertNotIn('"body":', page)
        self.assertIn("Your agent host launches the worker.", page)

    def test_leaf_details_reveal_their_own_mechanics_and_keep_json_examples_parseable(self):
        expected = {"prepare": ("program manifest", "final assembled body", "81920 characters"),
                    "return": ("content_hash_verified", "source_integrity_ok", "reading conditions"),
                    "search": ("exact program", "adapt situation report", "historical_unlinked"),
                    "accept": ("Multiple results", "parent still reviews", "81920 characters")}
        for verb, phrases in expected.items():
            with self.subTest(verb=verb):
                page = help_text.render_leaf("adapt", "delegation", verb)
                normalized = " ".join(page.split())
                self.assertNotIn("Workflow:", page)
                for phrase in phrases:
                    self.assertIn(phrase, normalized)
                examples = re.findall(r"^    \{\n.*?^    \}", page, re.MULTILINE | re.DOTALL)
                decoded = [json.loads(example) for example in examples]
                self.assertEqual(len(decoded), {"prepare": 2, "accept": 1}.get(verb, 0))
                if verb == "prepare":
                    self.assertEqual(set(decoded[0]), {"expected_revision_id", "design_spec_path"})
                for payload in decoded[-1:] if verb in {"prepare", "accept"} else ():
                    expected_keys = {"title", "summary", "body"} | ({"payload_json"} if verb == "prepare" else set())
                    self.assertEqual(set(payload), expected_keys)
                for command in re.findall(r"^    (kaizen\.py .+)$", page, re.MULTILINE):
                    parser.parse(command.split()[1:])

    def test_optional_guidance_uses_the_active_catalogue_and_preserves_literal_examples(self):
        translated = dict(catalogue.ENGLISH_PACK)
        translated.update({"help.area.adapt.delegation": "1. Traduit\n\n    literal  spacing",
                           "help.leaf.adapt.delegation.prepare.purpose": "But traduit",
                           "help.leaf.adapt.delegation.prepare": "Detail traduit"})
        with patch.object(catalogue, "_pack", return_value=translated):
            self.assertIn("1. Traduit\n\n    literal  spacing", help_text.render_area("adapt", "delegation"))
            self.assertIn("But traduit", help_text.render_leaf("adapt", "delegation", "prepare"))
            self.assertIn("Detail traduit", help_text.render_leaf("adapt", "delegation", "prepare"))
            pages = command_doc.render_tree()
            area_page = pages[f"{command_doc.DIRECTORY}/{command_doc.page_path('adapt', 'delegation')}"]
            self.assertIn("1. Traduit\n\n    literal  spacing", area_page)
            page = pages[f"{command_doc.DIRECTORY}/{command_doc.page_path('adapt', 'delegation', 'prepare')}"]
            self.assertIn("But traduit", page)
            self.assertIn("Detail traduit", page)
            self.assertNotIn("1. Traduit", page)
            self.assertNotIn("Detail traduit", area_page)
            self.assertIn(f"]({command_doc.page_name('adapt', 'delegation')})", page)

    def test_help_without_specific_guidance_keeps_the_shared_purpose_and_document_lists_workflow_once(self):
        shared = dict(catalogue.ENGLISH_PACK)
        del shared["help.leaf.scope.plan.create.purpose"]
        with patch.object(catalogue, "_pack", return_value=shared):
            page = help_text.render_leaf("scope", "plan", "create")
        self.assertIn(" ".join(catalogue.word("area.scope.plan.purpose").split()), " ".join(page.split()))
        self.assertNotIn("Workflow:", page)
        self.assertEqual("\n".join(command_doc.render_tree().values()).count("1. Agree on the design with the user"), 1)


if __name__ == "__main__":
    unittest.main()

KAIZEN_TEST_DECLARATIONS = {
    "lane": "core",
    "subjects": [
        'kaizen_components.adapt.service',
        'kaizen_components.savmi.leaf_inputs',
    ],
    "effect": "pure",
}
