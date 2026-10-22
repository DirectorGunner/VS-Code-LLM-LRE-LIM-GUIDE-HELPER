"""Focused checks for the inspector projection over the scratch fixtures: a value alone classifies as null, number,
text, JSON, long text, or blob, a row projects under its column kinds with tones, the groups keep their order and
membership, the JSON document of a row hexes binary values, the reference index reads every foreign key of the file
plus declared pairs without duplicates, a child row reaches its parent and a parent row counts its children through
the column each goes by, and the declared control-database pairs apply only to the control database path."""

from __future__ import annotations

import unittest

from kaizen_components import paths
from kaizen_components.database_explorer import record_projection
from kaizen_components.database_explorer.column_kinds import (
    KIND_BLOB, KIND_BOOLEAN, KIND_ENUMERATION, KIND_HASH, KIND_IDENTIFIER, KIND_JSON, KIND_LONG_TEXT, KIND_NUMBER,
    KIND_PATH, KIND_TEXT, KIND_TIMESTAMP, TONE_DANGER, TONE_NEUTRAL, TONE_SUCCESS, infer_kinds,
)
from kaizen_components.database_explorer.engine_sqlite import SqliteEngine
from kaizen_components.database_explorer.read_contract import PageRequest
from kaizen_components.database_explorer.record_projection import (
    DIRECTION_IN, DIRECTION_OUT, KIND_NULL, FieldEntry, ReferenceEntry, ReferenceIndex, ReferencePair, classify,
    group_entries, project_row, references_for, row_document,
)
from tests.database_explorer.explorer_fixture import (
    RECORD_COUNT, build_records_fixture, build_sqlite_fixture, child_rows, record_digest, scratch_directory,
)


class ProjectionChecks(unittest.TestCase):
    def setUp(self):
        self.directory = scratch_directory(self)
        self.path = build_sqlite_fixture(self.directory / "fixture.db")
        self.engine = SqliteEngine.open(self.path)
        self.addCleanup(self.engine.close)

    def records_entries(self, position: int) -> tuple[FieldEntry, ...]:
        if not hasattr(self, "records_page"):
            engine = SqliteEngine.open(build_records_fixture(self.directory / "records.db"))
            self.addCleanup(engine.close)
            self.records_page = engine.read_page(PageRequest("records", page_size=RECORD_COUNT))
            self.records_kinds = infer_kinds(engine.table_schema("records"), self.records_page.rows)
        return project_row(self.records_page.columns, self.records_page.rows[position], self.records_kinds)

    def test_values_classify_by_kind(self):
        long_text = "x" * (record_projection.LONG_TEXT_LENGTH + 1)
        self.assertEqual(classify(None), (KIND_NULL, ""))
        self.assertEqual(classify(7), (KIND_NUMBER, "7"))
        self.assertEqual(classify(2.5), (KIND_NUMBER, "2.5"))
        self.assertEqual(classify(True), (KIND_NUMBER, "1"))
        self.assertEqual(classify("plain"), (KIND_TEXT, "plain"))
        self.assertEqual(classify(long_text), (KIND_LONG_TEXT, long_text))
        self.assertEqual(classify(b"\x01\xff" * 10), (KIND_BLOB, "01ff" * 8))
        kind, display = classify('{"index": 6, "even": true}')
        self.assertEqual((kind, display), (KIND_JSON, '{\n  "index": 6,\n  "even": true\n}'))
        self.assertEqual(classify("[1, 2]")[0], KIND_JSON)
        self.assertEqual(classify("42 apples")[0], KIND_TEXT)
        self.assertEqual(classify("{not json")[0], KIND_TEXT)
        self.assertEqual(classify("123")[0], KIND_TEXT)

    def test_a_row_projects_in_column_order_with_or_without_kinds(self):
        page = self.engine.read_page(PageRequest("children", page_size=6))
        entries = project_row(page.columns, page.rows[5])
        self.assertEqual([entry.name for entry in entries], list(page.columns))
        self.assertEqual([entry.kind for entry in entries], [KIND_NUMBER, KIND_NUMBER, KIND_TEXT, KIND_NUMBER, KIND_JSON])
        self.assertEqual(entries[2].display, "label 00006")
        self.assertEqual(entries[4].value, '{"index": 6, "even": true}')
        kinds = infer_kinds(self.engine.table_schema("children"), page.rows)
        typed = project_row(page.columns, page.rows[5], kinds)
        self.assertEqual([entry.kind for entry in typed],
                         [KIND_IDENTIFIER, KIND_IDENTIFIER, KIND_TEXT, KIND_NUMBER, KIND_JSON])
        self.assertEqual([entry.display for entry in typed][:2], ["6", "1"])
        self.assertEqual(typed[4].display, '{\n  "index": 6,\n  "even": true\n}')
        self.assertEqual([entry.tone for entry in typed], [TONE_NEUTRAL] * 5)

    def test_records_row_carries_kinds_tones_and_displays(self):
        entries = {entry.name: entry for entry in self.records_entries(1)}
        digest = record_digest(2)
        self.assertEqual((entries["id"].kind, entries["id"].display), (KIND_IDENTIFIER, f"rec_20260914000002_{digest[:10]}"))
        self.assertEqual((entries["content_hash"].kind, entries["content_hash"].display), (KIND_HASH, digest))
        self.assertEqual((entries["created_at"].kind, entries["created_at"].display),
                         (KIND_TIMESTAMP, "2026-09-03 02:14:26 UTC"))
        self.assertEqual((entries["state"].kind, entries["state"].display, entries["state"].tone),
                         (KIND_ENUMERATION, "completed", TONE_SUCCESS))
        self.assertEqual((entries["completed"].kind, entries["completed"].display, entries["completed"].tone),
                         (KIND_BOOLEAN, "yes", TONE_SUCCESS))
        self.assertEqual((entries["is_current"].display, entries["is_current"].tone), ("yes", TONE_SUCCESS))
        self.assertEqual(entries["payload_json"].kind, KIND_JSON)
        self.assertTrue(entries["payload_json"].display.startswith('{\n  "index": 2,'))
        self.assertEqual((entries["summary"].kind, entries["source_path"].kind), (KIND_LONG_TEXT, KIND_PATH))
        self.assertEqual((entries["byte_count"].kind, entries["byte_count"].display), (KIND_NUMBER, "2,048"))
        self.assertEqual(entries["body"].kind, KIND_NULL)
        self.assertEqual((entries["attachment"].kind, entries["attachment"].display), (KIND_NULL, ""))
        failed = {entry.name: entry for entry in self.records_entries(2)}
        self.assertEqual((failed["state"].display, failed["state"].tone), ("failed", TONE_DANGER))
        self.assertEqual((failed["completed"].display, failed["completed"].tone), ("no", TONE_NEUTRAL))
        blob = {entry.name: entry for entry in self.records_entries(9)}
        self.assertEqual((blob["attachment"].kind, blob["attachment"].display), (KIND_BLOB, "0a" * 8))

    def test_groups_keep_their_order_and_membership(self):
        groups = group_entries(self.records_entries(1))
        self.assertEqual([name for name, _ in groups], ["identity", "state", "time", "content", "numbers", "empty"])
        members = {name: [entry.name for entry in entries] for name, entries in groups}
        self.assertEqual(members["identity"], ["id", "plan_id", "content_hash"])
        self.assertEqual(members["state"], ["state", "creator_kind", "completed", "is_current"])
        self.assertEqual(members["time"], ["created_at", "updated_at"])
        self.assertEqual(members["content"], ["payload_json", "summary", "source_path"])
        self.assertEqual(members["numbers"], ["byte_count", "score"])
        self.assertEqual(members["empty"], ["body", "attachment", "note"])
        self.assertEqual(group_entries(()), ())
        self.assertEqual([name for name, _ in group_entries((FieldEntry("x", 1, KIND_NUMBER, "1"),))], ["numbers"])

    def test_row_document_hexes_binary_and_keeps_the_rest(self):
        entries = (FieldEntry("id", "a", KIND_IDENTIFIER, "a"), FieldEntry("raw", b"\x00\xff", KIND_BLOB, "00ff"),
                   FieldEntry("gone", None, KIND_NULL, ""), FieldEntry("n", 2.5, KIND_NUMBER, "2.5"))
        self.assertEqual(row_document(entries), {"id": "a", "raw": "00ff", "gone": None, "n": 2.5})

    def test_reference_index_reads_foreign_keys_and_declared_pairs_once(self):
        declared = (ReferencePair("children", "parent_id", "parents", "id"),
                    ReferencePair("pairs", "weight", "children", "id"))
        index = ReferenceIndex.build(self.engine, declared)
        self.assertEqual(index.pairs, (ReferencePair("children", "parent_id", "parents", "id"),
                                       ReferencePair("pairs", "weight", "children", "id")))
        self.assertEqual(index.outgoing("children"), (ReferencePair("children", "parent_id", "parents", "id"),))
        self.assertEqual(index.incoming("children"), (ReferencePair("pairs", "weight", "children", "id"),))
        self.assertEqual(index.incoming("parents"), (ReferencePair("children", "parent_id", "parents", "id"),))
        self.assertEqual(index.outgoing("parents"), ())

    def test_child_reaches_its_parent_and_parent_counts_its_children(self):
        index = ReferenceIndex.build(self.engine)
        children = self.engine.table_schema("children")
        child = self.engine.read_page(PageRequest("children", page_size=1)).rows[0]
        outgoing = references_for(self.engine, index, children, dict(zip(children_columns(children), child)))
        self.assertEqual(outgoing, (ReferenceEntry(DIRECTION_OUT, "parents", "id", 2, 1, "parent_id"),))
        parents = self.engine.table_schema("parents")
        incoming = references_for(self.engine, index, parents, {"id": 2, "name": "parent 2", "note": None})
        expected = sum(1 for row in child_rows() if row[1] == 2)
        self.assertEqual(incoming, (ReferenceEntry(DIRECTION_IN, "children", "parent_id", 2, expected, "id"),))
        self.assertEqual(references_for(self.engine, index, parents, {"id": None, "name": "x", "note": None}), ())

    def test_missing_reference_target_counts_as_none(self):
        index = ReferenceIndex((ReferencePair("children", "parent_id", "absent_table", "id"),))
        children = self.engine.table_schema("children")
        entries = references_for(self.engine, index, children, {"id": 1, "parent_id": 2})
        self.assertEqual(entries, (ReferenceEntry(DIRECTION_OUT, "absent_table", "id", 2, 0, "parent_id"),))

    def test_declared_pairs_apply_only_to_the_control_database_path(self):
        self.assertEqual(record_projection.control_database_pairs(self.path), ())
        control = record_projection.control_database_pairs(paths.DB_PATH)
        self.assertGreater(len(control), 10)
        self.assertIn(ReferencePair("gotcha_revision", "gotcha_id", "gotcha", "id"), control)
        self.assertEqual(len(set(control)), len(control))


def children_columns(schema) -> list[str]:
    return [column.name for column in schema.columns]


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core",
    "subjects": [
        "kaizen_components.database_explorer.record_projection",
    ],
    "effect": "database",
}

if __name__ == "__main__":
    unittest.main()
