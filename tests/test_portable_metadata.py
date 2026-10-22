"""Portable metadata validation and inert HTML discovery."""

import json
import unittest

from kaizen_components.denials import KaizenDenied
from kaizen_components.doctrine.document_metadata import document_metadata
from kaizen_components.doctrine.portable_metadata import validate_document_metadata, unique_documents


def metadata(**overrides):
    return {"schema_version": 2, "document_id": "widget_guidance", "kind": "rules",
            "title": "Widget guidance", "coverage": "Widget behavior", "load_when": "When editing widgets",
            "edit_ownership": "model", "scope": "project", "targets": ["all"], **overrides}


def marker(data):
    return "<!-- kaizen-document\n" + json.dumps(data, ensure_ascii=False) + "\n-->\n\n"


class PortableMetadataChecks(unittest.TestCase):
    def test_kinds_and_edit_ownership_are_independent(self):
        for kind, suffix in (("rules", ".md"), ("definitions", ".md"), ("design-reference", ".html")):
            for owner in ("human", "model"):
                data = metadata(kind=kind, edit_ownership=owner)
                with self.subTest(kind=kind, owner=owner):
                    self.assertEqual(document_metadata(marker(data), "other/location" + suffix), data)

    def test_unknown_missing_fields_and_invalid_values_have_actionable_errors(self):
        bad = [metadata(path="hardcoded.md"), metadata(schema_version=True), metadata(title=""),
               metadata(coverage="first\nsecond"), metadata(edit_ownership="automatic"),
               metadata(document_id="../escape"), metadata(scope="global")]
        missing = metadata()
        del missing["coverage"]
        for data in [*bad, missing]:
            with self.subTest(data=data), self.assertRaises(KaizenDenied) as denied:
                validate_document_metadata(data, "manual.md")
            self.assertIn("required_action", denied.exception.fields)

    def test_targets_name_all_alone_or_distinct_output_stems(self):
        for targets in (["all"], ["claude"], ["claude", "agents"]):
            data = metadata(targets=targets)
            with self.subTest(targets=targets):
                self.assertEqual(validate_document_metadata(data, "manual.md"), data)
        refused = (metadata(audience="all-models"), metadata(targets=["all", "claude"]), metadata(targets=["cursor"]),
                   metadata(targets=["claude", "claude"]))
        for data in refused:
            with self.subTest(data=data), self.assertRaises(KaizenDenied) as denied:
                validate_document_metadata(data, "manual.md")
            self.assertIn("required_action", denied.exception.fields)

    def test_malformed_field_types_refuse(self):
        for field in metadata():
            with self.subTest(field=field), self.assertRaises(KaizenDenied):
                validate_document_metadata(metadata(**{field: []}), "manual.md")

    def test_only_project_documents_may_omit_the_loading_condition(self):
        project = metadata()
        del project["load_when"]
        self.assertEqual(validate_document_metadata(project, "manual.md"), project)
        machine = metadata(scope="machine", machine_id="a" * 64)
        del machine["load_when"]
        for invalid in (machine, metadata(load_when=""), metadata(load_when="first\nsecond")):
            with self.subTest(invalid=invalid), self.assertRaises(KaizenDenied):
                validate_document_metadata(invalid, "manual.md")

    def test_file_formats_refuse_wrong_kinds(self):
        for kind, source in (("rules", "x.html"), ("definitions", "x.html"),
                             ("design-reference", "x.md"), ("rules", "x.txt")):
            with self.subTest(kind=kind, source=source), self.assertRaises(KaizenDenied):
                validate_document_metadata(metadata(kind=kind), source)

    def test_machine_identity_is_required_only_in_machine_documents(self):
        data = metadata(scope="machine", machine_id="a" * 64)
        self.assertEqual(validate_document_metadata(data, "machine_rules.md"), data)
        for bad in (metadata(machine_id="a" * 64), metadata(scope="machine"),
                    data | {"targets": ["claude"]}, data | {"kind": "definitions"},
                    data | {"machine_id": "not-a-digest"}):
            with self.subTest(data=bad), self.assertRaises(KaizenDenied):
                validate_document_metadata(bad, "machine_rules.md")

    def test_duplicate_identity_reports_both_paths(self):
        with self.assertRaises(KaizenDenied) as denied:
            unique_documents([("one.md", metadata()), ("nested/two.md", metadata())])
        self.assertEqual(denied.exception.fields["other_source"], "one.md")

    def test_html_is_only_parsed_and_never_executed(self):
        source = marker(metadata(kind="design-reference")) + '<html><script>throw new Error("must not run");</script></html>'
        self.assertEqual(document_metadata(source, "widget.html")["kind"], "design-reference")
        self.assertIsNone(document_metadata('<html><script>"<!-- kaizen-document"</script></html>', "widget.html"))

    def test_translated_page_declares_no_document(self):
        pack = '<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1} -->\n'
        self.assertIsNone(document_metadata(pack + "# Reglas\n\nTexto.\n", "docs/languages/spanish/guide.md"))
        with self.assertRaises(KaizenDenied):
            document_metadata('<!-- kaizen-unknown {"kind":"rules"} -->\n# Rules\n', "docs/guide.md")


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "pure",
    "subjects": ["kaizen_components.doctrine.portable_metadata", "kaizen_components.doctrine.document_metadata"],
}
