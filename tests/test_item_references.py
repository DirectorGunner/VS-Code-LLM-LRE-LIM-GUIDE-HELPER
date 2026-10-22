"""Number reuse, historical pins and definition cycles retain exact target identities."""

import hashlib
import unittest

from kaizen_components.denials import KaizenDenied
from kaizen_components.doctrine.item_references import resolve_references, verify_reference_graph


def revision(identity, revision_id, label, references=(), kind="definition"):
    return {"entity_id": identity, "id": revision_id, "revision_sha256": hashlib.sha256(revision_id.encode()).hexdigest(),
            "kind": kind, "namespace_id": "project", "audience": "project", "body": "Identical body",
            "placement": {"display_id": label}, "metadata": {"references": list(references)}}


class ItemReferenceChecks(unittest.TestCase):
    def setUp(self):
        self.owner = revision("owner", "owner_revision", "R-1", kind="rule")
        self.revisions = {"target_old": revision("target", "target_old", "D-1"),
                          "target_new": revision("target", "target_new", "D-9"),
                          "other_new": revision("other", "other_new", "D-1")}
        self.heads = {"target": "target_new", "other": "other_new"}

    def test_renumber_and_reuse_do_not_redirect_references(self):
        edge, = resolve_references(self.owner, [{"entity_id": "target"}], self.revisions, self.heads)
        self.assertEqual((edge["entity_id"], edge["display_id"], edge["revision_id"]), ("target", "D-9", "target_new"))

    def test_historical_pin_keeps_the_original_subject_and_revision(self):
        selected = {"entity_id": "target", "revision_id": "target_old", "revision_sha256": self.revisions["target_old"]["revision_sha256"]}
        edge, = resolve_references(self.owner, [selected], self.revisions, self.heads)
        self.assertEqual((edge["entity_id"], edge["revision_id"], edge["display_id"]), ("target", "target_old", "D-1"))
        with self.assertRaises(KaizenDenied):
            resolve_references(self.owner, [selected | {"entity_id": "other"}], self.revisions, self.heads)

    def test_missing_identity_is_not_recovered_from_a_number_or_identical_text(self):
        for reference in ("D-1", {"entity_id": "D-1"}, {"entity_id": "absent"}):
            with self.subTest(reference=reference), self.assertRaises(KaizenDenied):
                resolve_references(self.owner, [reference], self.revisions, self.heads)

    def test_namespace_mismatch_refuses(self):
        with self.assertRaises(KaizenDenied):
            resolve_references(self.owner | {"audience": "machine"}, [{"entity_id": "target"}], self.revisions, self.heads)

    def test_definition_cycle_is_reported_and_historical_acyclic_path_is_allowed(self):
        revisions = {"a": revision("alpha", "a", "D-1", [{"entity_id": "beta"}]),
                     "b": revision("beta", "b", "D-2", [{"entity_id": "alpha"}])}
        with self.assertRaises(KaizenDenied) as denied:
            verify_reference_graph(revisions, {"alpha": "a", "beta": "b"})
        self.assertEqual(denied.exception.code, "DENIED_RULE_REFERENCE_CYCLE")
        revisions["a_old"] = revision("alpha", "a_old", "D-1")
        revisions["b"]["metadata"]["references"] = [{"entity_id": "alpha", "revision_id": "a_old", "revision_sha256": revisions["a_old"]["revision_sha256"]}]
        self.assertEqual(set(verify_reference_graph(revisions, {"alpha": "a", "beta": "b"})), {"a", "b", "a_old"})


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "pure",
    "subjects": ["kaizen_components.doctrine.item_references"],
}
