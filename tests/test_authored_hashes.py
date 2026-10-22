"""Independent byte checks for authored bodies and revision identity coverage."""

import hashlib
import json
import unittest

from kaizen_components.doctrine.authored_hashes import (
    authored_bytes, body_sha256, canonical_bytes, envelope_sha256, revision_envelope,
)


class AuthoredHashChecks(unittest.TestCase):
    def test_exact_utf8_known_vector(self):
        self.assertEqual(body_sha256("abc"),
                         "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad")
        self.assertEqual(authored_bytes("é\r\n  x\t"), b"\xc3\xa9\r\n  x\t")

    def test_every_authored_change_affects_body_hash(self):
        pairs = [
            ("word", " word"), ("word", "word "), ("word", "word\n"),
            ("a\nb", "a\r\nb"), ("é", "e\u0301"), ("é", "É"),
            ("a b", "a\n\nb"), ("    code", "  code"), ("a\tb", "a b"),
            ("*word*", "word"), ("`code`", "code"),
            ("[text](https://a.invalid)", "[text](https://b.invalid)"),
        ]
        for left, right in pairs:
            with self.subTest(left=left, right=right):
                self.assertNotEqual(body_sha256(left), body_sha256(right))
                self.assertEqual(body_sha256(left), hashlib.sha256(left.encode("utf-8")).hexdigest())

    def test_json_transport_decodes_before_hashing(self):
        self.assertEqual(body_sha256(json.loads('"\\u00e9\\r\\n"')), body_sha256("é\r\n"))

    def test_rejects_non_text_and_invalid_utf8_without_repair(self):
        with self.assertRaises(TypeError):
            authored_bytes(b"x")
        with self.assertRaises(UnicodeEncodeError):
            authored_bytes("\ud800")

    def base(self):
        return dict(entity_id="rule_alpha", kind="rule", body="Keep **exact**.\r\n", term="",
                    metadata={"categories": ["docs", "all"], "ownership": "model"},
                    placement={"document_id": "doc_alpha", "display_id": "EX-001", "order": 1},
                    predecessor={"revision_id": "rev_alpha", "sha256": "a" * 64})

    def test_envelope_matches_independent_canonical_serialization(self):
        data = self.base()
        expected = {"schema_version": 1, "entity_id": "rule_alpha", "kind": "rule", "term": "",
                    "body_sha256": hashlib.sha256(b"Keep **exact**.\r\n").hexdigest(),
                    "metadata": data["metadata"], "placement": data["placement"],
                    "predecessor": data["predecessor"]}
        expected_bytes = json.dumps(expected, sort_keys=True, ensure_ascii=False,
                                    separators=(",", ":")).encode("utf-8")
        actual = revision_envelope(**data)
        self.assertEqual(canonical_bytes(actual), expected_bytes)
        self.assertEqual(envelope_sha256(actual), hashlib.sha256(expected_bytes).hexdigest())
        self.assertNotIn("revision_sha256", actual)

    def test_identity_term_metadata_placement_and_lineage_are_bound(self):
        base = self.base()
        checksum = envelope_sha256(revision_envelope(**base))
        replacements = {"entity_id": "rule_beta", "kind": "definition", "body": "Changed",
                        "term": "Term", "metadata": {"categories": ["docs"]},
                        "placement": {"document_id": "doc_beta", "display_id": "EX-001", "order": 1},
                        "predecessor": None}
        for key, value in replacements.items():
            with self.subTest(field=key):
                self.assertNotEqual(checksum, envelope_sha256(revision_envelope(**(base | {key: value}))))

    def test_key_order_is_irrelevant_but_list_order_is_bound(self):
        first = {"z": ["a", "b"], "a": {"y": 2, "x": 1}}
        second = {"a": {"x": 1, "y": 2}, "z": ["a", "b"]}
        self.assertEqual(envelope_sha256(first), envelope_sha256(second))
        self.assertNotEqual(envelope_sha256(first), envelope_sha256(second | {"z": ["b", "a"]}))

    def test_envelope_is_detached_from_mutable_inputs(self):
        data = self.base()
        envelope = revision_envelope(**data)
        data["metadata"]["categories"].append("testing")
        self.assertEqual(envelope["metadata"]["categories"], ["docs", "all"])

    def test_ambiguous_metadata_and_self_hash_are_refused(self):
        for value in (float("nan"), 1.2, {1: "x"}, ("tuple",), {"set"}):
            with self.subTest(value=repr(value)), self.assertRaises(TypeError):
                canonical_bytes(value)
        with self.assertRaises(ValueError):
            envelope_sha256({"revision_sha256": "a" * 64})


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "pure",
    "subjects": ["kaizen_components.doctrine.authored_hashes"],
}
