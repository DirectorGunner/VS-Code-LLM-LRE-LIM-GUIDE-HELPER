"""Exact document inputs yield discoverable containers without document draft records."""

from pathlib import Path
import tempfile
import unittest

from kaizen_components.denials import KaizenDenied
from kaizen_components.doctrine.document_operations import prepare_document, render_document_marker
from kaizen_components.doctrine.exact_packets import packet_fields, read_exact_packets
from kaizen_components.doctrine.integrity_manifest import manifest_path, render_manifest
from kaizen_components.doctrine.source_configuration import SourceConfiguration
from tests.test_portable_metadata import metadata, marker


class DocumentOperationChecks(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="document-operation-")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        (self.root / "docs").mkdir()
        self.config = SourceConfiguration("fixture", ("docs",))
        content = {"entity_id": "item", "kind": "rule", "body": "Exact **prose**.\r\n", "term": "",
                   "metadata": {"categories": ["docs"]}, "predecessor": None,
                   "placement": {"document_id": "widget_guidance", "display_id": "R-001", "order": 1}}
        fields = packet_fields(**content)
        self.record = content | {"id": fields["revision_id"], "revision_sha256": fields["revision_sha256"],
                                 "namespace_id": "fixture", "audience": "project"}
        self.revisions = {self.record["id"]: self.record}
        self.operation = {"path": "docs/widgets.md", "metadata": metadata(),
                          "members": [{"entity_id": "item", "revision_id": self.record["id"],
                                       "revision_sha256": self.record["revision_sha256"]}],
                          "framing": [{"text": "<!-- Owner framing -->\n\n"}, {"document_metadata": True},
                                      {"text": "\n# Widgets\n\n"}, {"entity_id": "item"}]}

    def prepare(self, operation=None, noun="rules"):
        return prepare_document(self.root, self.config, self.operation if operation is None else operation,
                                self.revisions, noun=noun)

    def test_first_item_materializes_a_valid_container_without_any_side_effect(self):
        before = list(self.root.rglob("*"))
        prepared = self.prepare()
        assert prepared.raw is not None
        records = read_exact_packets(prepared.raw, prepared.path, manifest=prepared.integrity)
        self.assertEqual(records[0].body, self.record["body"])
        self.assertTrue(prepared.raw.startswith(b"<!-- Owner framing -->\n\n"))
        self.assertEqual(list(self.root.rglob("*")), before)

    def test_missing_duplicate_or_stale_members_refuse(self):
        for values in ([], self.operation["members"] * 2,
                       [self.operation["members"][0] | {"revision_sha256": "a" * 64}]):
            with self.subTest(values=values), self.assertRaises(KaizenDenied):
                self.prepare(self.operation | {"members": values})

    def test_withheld_items_do_not_force_new_revisions_for_approved_positions(self):
        from kaizen_components.doctrine.portable_discovery import discover_sources

        content = {key: self.record[key] for key in ("entity_id", "kind", "body", "term", "metadata", "predecessor", "placement")}
        content["placement"] = content["placement"] | {"order": 3}
        fields = packet_fields(**content)
        self.record = self.record | content | {"id": fields["revision_id"], "revision_sha256": fields["revision_sha256"]}
        self.revisions = {self.record["id"]: self.record}
        self.operation["members"] = [{"entity_id": "item", "revision_id": self.record["id"], "revision_sha256": fields["revision_sha256"]}]
        prepared = self.prepare()
        assert prepared.raw is not None
        (self.root / prepared.path).write_bytes(prepared.raw)
        (self.root / manifest_path(self.config)).write_bytes(render_manifest({"widget_guidance": prepared.integrity}))
        found = discover_sources(self.root, self.config)
        self.assertEqual(found[0].packets[0].fields["placement"]["order"], 3)
        self.assertEqual(found[0].packets[0].body, content["body"])

    def test_framing_requires_exact_membership_and_one_metadata_slot(self):
        for framing in ([{"document_metadata": True}], self.operation["framing"] + [{"entity_id": "item"}],
                        self.operation["framing"] + [{"document_metadata": True}]):
            with self.subTest(framing=framing), self.assertRaises(KaizenDenied):
                self.prepare(self.operation | {"framing": framing})

    def test_wrong_noun_and_human_owned_operations_refuse(self):
        with self.assertRaises(KaizenDenied):
            self.prepare(noun="definitions")
        with self.assertRaises(KaizenDenied):
            self.prepare(self.operation | {"metadata": metadata(edit_ownership="human")})
        original = marker(metadata(edit_ownership="human")).encode() + b"Owner text"
        path = self.root / self.operation["path"]
        path.write_bytes(original)
        with self.assertRaises(KaizenDenied):
            self.prepare()
        self.assertEqual(path.read_bytes(), original)

    def test_only_rules_owns_html_and_its_exact_css_js_bytes_are_preserved(self):
        declared = metadata(kind="design-reference")
        content = render_document_marker(declared) + b'<!DOCTYPE html>\n<style>.card { color: red; }</style>\r\n<script>const x = 1;</script>'
        operation = {"path": "docs/layout.html", "metadata": declared, "content": content.decode()}
        self.assertEqual(self.prepare(operation).raw, content)
        with self.assertRaises(KaizenDenied):
            self.prepare(operation, noun="definitions")


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "filesystem",
    "subjects": ["kaizen_components.doctrine.document_operations"],
}
