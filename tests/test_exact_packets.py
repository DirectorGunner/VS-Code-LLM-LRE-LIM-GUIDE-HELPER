"""Golden authored bytes and independent compact-publication integrity checks."""
import copy
import hashlib
import unittest

from kaizen_components.denials import KaizenDenied
from kaizen_components.doctrine.exact_packets import packet_fields, read_exact_packets, render_packet
from kaizen_components.doctrine.integrity_manifest import item_entry
from tests.test_portable_metadata import marker, metadata


def fields_for(body, *, kind="rule", entity="rule_widget", term="", order=1, status=None):
    flags = {"categories": ["docs"]} if kind == "rule" else {"semantic_key": "term", "category": "general"}
    if status:
        flags["status"] = status
    return packet_fields(entity_id=entity, kind=kind, body=body, term=term, metadata=flags,
        placement={"document_id": "widget_guidance", "display_id": f"W-{order:03d}", "order": order}, predecessor=None)


def packet(body, **options):
    return render_packet(options.get("kind", "rule"), fields_for(body, **options), body)


def source(body, *, kind="rule", term=""):
    return marker(metadata(kind="rules" if kind == "rule" else "definitions")).encode() + packet(body, kind=kind, term=term)


def integrity(body, **options):
    fields = fields_for(body, **options)
    return {fields["entity_id"]: item_entry(fields)}


class ExactPacketChecks(unittest.TestCase):
    def test_golden_bodies_roundtrip_and_independent_byte_extraction(self):
        bodies = ["No final newline", "One\n", "Two\n\n", "  Leading and trailing \t ", "\nLeading blank\n",
                  "Café e\u0301 🧭\r\nSecond\r\n", "a\rb", "a\u2028b",
                  "**Strong** *emphasis* `code` [link](https://example.invalid/target)",
                  "First.\n\nSecond.\n\n- one\n- two\n\n> quote\n\n    code\n",
                  "```python\nif True:\n    print('x')\n```\n\n| A | B |\n| - | - |\n| 1 | 2 |",
                  "```markdown\n<!-- kaizen-rule\n{}\n-->\n<!-- /kaizen-rule -->\n```"]
        for body in bodies:
            with self.subTest(body=body):
                raw, manifest = source(body), integrity(body)
                record, = read_exact_packets(raw, "different/name.md", manifest=manifest)
                self.assertEqual(record.body, body)
                self.assertEqual(raw[slice(*record.body_span)], body.encode())
                start = raw.index(b" -->\n", raw.index(b"<!-- kaizen-rule ")) + len(b" -->\n")
                extracted = raw[start:start + manifest[record.entity_id]["bytes"]]
                self.assertEqual(extracted, body.encode())
                self.assertEqual(hashlib.sha256(extracted).hexdigest(), record.fields["body_sha256"])

    def test_definition_term_is_exact_and_comment_delimiters_are_safe(self):
        term = "  Café <!--title--> *name* &amp; &#35;  "
        record, = read_exact_packets(source("Definition body.", kind="definition", term=term), "terms.md",
                                    manifest=integrity("Definition body.", kind="definition", term=term))
        self.assertEqual(record.fields["term"], term)

    def test_changed_prose_metadata_identity_heading_and_closing_refuse(self):
        body = "[text](https://one.invalid)"
        raw, manifest = source(body), integrity(body)
        variants = [raw.replace(b"one.invalid", b"two.invalid"),
                    raw.replace(b'"categories":["docs"]', b'"categories":["code"]'),
                    raw.replace(b'"rule_widget"', b'"rule_unknown"'), raw.replace(b"W-001", b"W-002"),
                    raw.replace(b"<!-- /kaizen-rule -->", b"<!-- /kaizen-definition -->")]
        for altered in variants:
            with self.subTest(altered=altered), self.assertRaises(KaizenDenied):
                read_exact_packets(altered, "rules.md", manifest=manifest)

    def test_missing_corrupt_and_extra_manifest_entries_refuse(self):
        original = integrity("é")
        variants = [None, {}, {"other": original["rule_widget"]}]
        for field, value in (("bytes", 1), ("revision", "0" * 64), ("order", 2), ("previous", "0" * 64)):
            altered = copy.deepcopy(original)
            altered["rule_widget"][field] = value
            variants.append(altered)
        variants.append(original | {"other": original["rule_widget"]})
        for altered in variants:
            with self.subTest(altered=altered), self.assertRaises(KaizenDenied):
                read_exact_packets(source("é"), "rules.md", manifest=altered)

    def test_multiple_records_retain_distinct_exact_spans(self):
        raw = marker(metadata()).encode() + packet("First\n") + b"\n" + packet("Second\r\n", entity="rule_other", order=2)
        manifest = integrity("First\n") | integrity("Second\r\n", entity="rule_other", order=2)
        records = read_exact_packets(raw, "rules.md", manifest=manifest)
        self.assertEqual([record.body for record in records], ["First\n", "Second\r\n"])
        self.assertLess(records[0].packet_span[1], records[1].packet_span[0])

    def test_duplicate_entity_and_extra_closing_marker_refuse(self):
        for tail in (b"\n" + packet("First"), b"\n<!-- /kaizen-rule -->\n"):
            with self.subTest(tail=tail), self.assertRaises(KaizenDenied):
                read_exact_packets(source("First") + tail, "rules.md", manifest=integrity("First"))

    def test_unsupported_syntax_is_rejected_without_silent_repair(self):
        for body in ("### Extra heading", "<div>HTML</div>", "![image](image.png)",
                     "[text][ref]\n\n[ref]: https://example.invalid", "```python\ncode", " \n\t"):
            with self.subTest(body=body), self.assertRaises(KaizenDenied):
                source(body)

    def test_only_draft_status_is_admitted_and_visible(self):
        for kind, term in (("rule", ""), ("definition", "Café term")):
            fields = fields_for("Body", kind=kind, term=term, status="draft")
            raw = marker(metadata(kind=kind + "s")).encode() + render_packet(kind, fields, "Body")
            manifest = {fields["entity_id"]: item_entry(fields)}
            self.assertIn(b"\\(draft\\)", raw)
            record, = read_exact_packets(raw, "rules.md", manifest=manifest)
            self.assertEqual(record.fields, fields)
            for altered in (raw.replace(b" \\(draft\\)", b""), raw.replace(b'"status":"draft"', b'"status":"Draft"')):
                with self.assertRaises(KaizenDenied):
                    read_exact_packets(altered, "rules.md", manifest=manifest)
        for refused in ({"status": "in-review"}, {"status": None}, {"approval": "pending"}, {"draft": True}):
            with self.subTest(metadata=refused), self.assertRaises(KaizenDenied):
                render_packet("rule", fields_for("Body") | {"metadata": refused}, "Body")

    def test_cosmetic_heading_and_outside_spacing_preserve_published_revision(self):
        raw, manifest = source("Body\n\n"), integrity("Body\n\n")
        variants = [raw.replace(b"### W-001", b"### W\\-001"), raw.replace(b"### W-001", b"\n\n###   W-001"),
                    raw.replace(b"<!-- /kaizen-rule -->", b"\n\n<!-- /kaizen-rule -->")]
        for altered in variants:
            with self.subTest(altered=altered):
                record, = read_exact_packets(altered, "rules.md", manifest=manifest)
                self.assertEqual(record.body, "Body\n\n")
                self.assertEqual(record.fields["revision_sha256"], manifest["rule_widget"]["revision"])

    def test_reading_surface_contains_no_revision_envelope_or_anchor(self):
        raw = source("A short rule.")
        for token in (b"<a ", b"revision_", b"body_bytes", b"body_sha256", b"kaizen-body", b"W\\-001"):
            self.assertNotIn(token, raw)
        self.assertEqual(raw.count(b"rule_widget"), 1)


KAIZEN_TEST_DECLARATIONS = {"lane": "core", "effect": "pure", "subjects": [
    "kaizen_components.doctrine.exact_packets", "kaizen_components.doctrine.compact_reader",
    "kaizen_components.doctrine.integrity_manifest", "kaizen_components.doctrine.document_metadata"]}
