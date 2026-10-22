"""Exact text, immutable history and namespace separation in managed test tables."""

import sqlite3
import unittest

from records_fixture import RecordsFixture
from kaizen_components import db_schema
from kaizen_components.doctrine.authoring_schema import AUTHORING_DDL, AUTHORING_REFERENCES, AUTHORING_TABLES
from kaizen_components.database_lifecycle.integrity_report import REFERENCE_DOMAINS


class DoctrineAuthoringSchemaChecks(unittest.TestCase):
    def setUp(self):
        self.fixture = RecordsFixture()
        self.addCleanup(self.fixture.close)

    def entity(self, identity="item", namespace="project_a", kind="rule", audience="project"):
        self.fixture.execute(
            "INSERT INTO doctrine_entity (id,namespace_id,audience,kind,created_at) VALUES (?,?,?,?,?)",
            (identity, namespace, audience, kind, "stamp"))

    def revision(self, identity="revision", entity="item", number=1, previous=None, body="Exact.\r\n", previous_hash=None):
        self.fixture.execute(
            "INSERT INTO doctrine_revision VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            (identity, entity, number, body, "Térm", '{}', '{}', "a" * 64, "b" * 64,
             previous, previous_hash, "stamp"))

    def document(self, identity="document", namespace="project_a", kind="rules", audience="project"):
        self.fixture.execute(
            "INSERT INTO doctrine_document (id,namespace_id,audience,kind,created_at) VALUES (?,?,?,?,?)",
            (identity, namespace, audience, kind, "stamp"))
        self.fixture.execute(
            "INSERT INTO doctrine_document_revision VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (identity + "_revision", identity, 1, "docs/rules.md", '{}', '["framing\\r\\n"]',
             "a" * 64, "b" * 64, None, None, "stamp"))

    def test_declarations_are_managed_and_references_have_a_domain(self):
        self.assertTrue(set(AUTHORING_TABLES) <= set(db_schema.schema_manifest()["tables"]))
        self.assertTrue(set(AUTHORING_REFERENCES) <= set(db_schema.REFERENCES))
        for reference in AUTHORING_REFERENCES:
            self.assertEqual(REFERENCE_DOMAINS[reference], "record_reads")

    def test_schema_admission_is_additive_and_idempotent(self):
        self.entity()
        self.revision()
        before = list(self.fixture.db.iterdump())
        for statement in AUTHORING_DDL:
            self.fixture.execute(statement)
        self.assertEqual(list(self.fixture.db.iterdump()), before)

    def test_exact_bodies_roundtrip_and_heads_remain_independent(self):
        self.entity()
        raw = " \t**Café** e\u0301\r\n\r\n[link](https://example.invalid/path)\n    code\n "
        self.revision(body=raw)
        self.fixture.execute("UPDATE doctrine_entity SET published_revision_id='revision' WHERE id='item'")
        self.revision("revision_next", number=2, previous="revision", previous_hash="b" * 64, body="Draft")
        self.fixture.execute("UPDATE doctrine_entity SET draft_revision_id='revision_next' WHERE id='item'")
        row = self.fixture.execute("SELECT body FROM doctrine_revision WHERE id='revision'").fetchone()
        self.assertEqual(row[0].encode("utf-8"), raw.encode("utf-8"))
        self.assertEqual(self.fixture.execute(
            "SELECT draft_revision_id,published_revision_id FROM doctrine_entity").fetchone(),
            ("revision_next", "revision"))

    def test_history_and_identity_cannot_be_rewritten_or_deleted(self):
        self.entity()
        self.revision()
        self.document()
        self.fixture.execute("INSERT INTO doctrine_membership VALUES ('document_revision',1,'item','revision')")
        for statement in (
            "UPDATE doctrine_revision SET body='changed'", "DELETE FROM doctrine_revision",
            "UPDATE doctrine_document_revision SET framing_json='[]'", "DELETE FROM doctrine_document_revision",
            "UPDATE doctrine_membership SET position=2", "DELETE FROM doctrine_membership",
            "UPDATE doctrine_entity SET namespace_id='elsewhere'", "DELETE FROM doctrine_entity",
            "UPDATE doctrine_document SET kind='definitions'", "DELETE FROM doctrine_document",
        ):
            with self.subTest(statement=statement), self.assertRaises(sqlite3.IntegrityError):
                self.fixture.execute(statement)

    def test_invalid_predecessors_and_heads_refuse(self):
        self.entity()
        self.entity("other")
        self.revision()
        for kwargs in ({"entity": "missing"}, {"number": 2},
                       {"number": 2, "previous": "revision", "previous_hash": "c" * 64},
                       {"entity": "other", "number": 2, "previous": "revision", "previous_hash": "b" * 64}):
            with self.subTest(kwargs=kwargs), self.assertRaises(sqlite3.IntegrityError):
                self.revision("invalid", **kwargs)
        for target in ("revision", "absent"):
            with self.subTest(target=target), self.assertRaises(sqlite3.IntegrityError):
                self.fixture.execute("UPDATE doctrine_entity SET draft_revision_id=? WHERE id='other'", (target,))

    def test_membership_refuses_wrong_namespace_audience_kind_or_revision(self):
        self.entity()
        self.revision()
        for identity, namespace, audience, kind in (
            ("other_project", "project_b", "project", "rules"),
            ("machine", "project_a", "machine", "rules"),
            ("definitions", "project_a", "project", "definitions"),
            ("design", "project_a", "project", "design-reference"),
        ):
            self.document(identity, namespace, kind, audience)
            with self.subTest(identity=identity), self.assertRaises(sqlite3.IntegrityError):
                self.fixture.execute("INSERT INTO doctrine_membership VALUES (?,1,'item','revision')",
                                     (identity + "_revision",))
        self.document()
        with self.assertRaises(sqlite3.IntegrityError):
            self.fixture.execute("INSERT INTO doctrine_membership VALUES ('document_revision',1,'item','absent')")

    def test_documents_have_published_heads_without_draft_entities(self):
        self.document()
        columns = {row[1] for row in self.fixture.execute("PRAGMA table_info(doctrine_document)")}
        self.assertNotIn("draft_revision_id", columns)
        self.fixture.execute("UPDATE doctrine_document SET published_revision_id='document_revision'")
        self.assertEqual(self.fixture.execute("SELECT published_revision_id FROM doctrine_document").fetchone()[0],
                         "document_revision")

    def test_reference_edges_are_immutable_and_bind_target_revision_ownership(self):
        self.entity()
        self.revision()
        self.entity("definition", kind="definition")
        self.revision("definition_revision", entity="definition")
        self.fixture.execute("INSERT INTO doctrine_reference VALUES (?,?,?,?,?)",
                             ("revision", 1, "definition", "definition_revision", "b" * 64))
        for values in (("revision", 2, "absent", None, None),
                       ("revision", 2, "definition", "revision", "b" * 64),
                       ("revision", 2, "definition", "definition_revision", "c" * 64)):
            with self.subTest(values=values), self.assertRaises(sqlite3.IntegrityError):
                self.fixture.execute("INSERT INTO doctrine_reference VALUES (?,?,?,?,?)", values)
        with self.assertRaises(sqlite3.IntegrityError):
            self.fixture.execute("DELETE FROM doctrine_reference")


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "database",
    "subjects": ["kaizen_components.doctrine.authoring_schema", "kaizen_components.doctrine.schema"],
}
