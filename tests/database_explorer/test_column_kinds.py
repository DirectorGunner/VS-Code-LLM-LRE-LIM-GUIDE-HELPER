"""Focused checks for the column kinds, without the toolkit: every inference rule over the records fixture and over
hand-built schemas, the sampling bounds on enumeration size and JSON length, the CHECK IN parser on nested
parentheses and quoted values, the cell wording per kind, and the tone word table."""

from __future__ import annotations

import unittest

from kaizen_components.database_explorer import column_kinds
from kaizen_components.database_explorer.column_kinds import (
    ENUMERATION_LIMIT, JSON_PARSE_LENGTH, KIND_BLOB, KIND_BOOLEAN, KIND_ENUMERATION, KIND_HASH, KIND_IDENTIFIER,
    KIND_JSON, KIND_LONG_TEXT, KIND_NUMBER, KIND_PATH, KIND_TEXT, KIND_TIMESTAMP, TONE_DANGER, TONE_NEUTRAL,
    TONE_SUCCESS, TONE_WARNING, ColumnKind, check_choices, infer_kinds, is_key_like, json_valid_columns,
    kind_display, kind_tone, parse_json,
)
from kaizen_components.database_explorer.engine_sqlite import SqliteEngine
from kaizen_components.database_explorer.read_contract import ColumnInfo, PageRequest, TableSchema, TableSummary
from tests.database_explorer.explorer_fixture import (
    CREATOR_KINDS, RECORD_COLUMNS, RECORD_COUNT, RECORD_STATES, build_records_fixture, build_sqlite_fixture,
    record_digest, scratch_directory,
)

EXPECTED_RECORD_KINDS = {
    "id": KIND_IDENTIFIER, "plan_id": KIND_IDENTIFIER, "content_hash": KIND_HASH, "created_at": KIND_TIMESTAMP,
    "updated_at": KIND_TIMESTAMP, "state": KIND_ENUMERATION, "creator_kind": KIND_ENUMERATION,
    "completed": KIND_BOOLEAN, "is_current": KIND_BOOLEAN, "payload_json": KIND_JSON, "summary": KIND_LONG_TEXT,
    "body": KIND_LONG_TEXT, "source_path": KIND_PATH, "byte_count": KIND_NUMBER, "score": KIND_NUMBER,
    "attachment": KIND_BLOB, "note": KIND_TEXT,
}


def schema_of(*columns: tuple[str, str], sql: str = "") -> TableSchema:
    infos = tuple(ColumnInfo(position=position, name=name, declared_type=declared, not_null=False, default_value=None,
                             primary_key_position=0) for position, (name, declared) in enumerate(columns))
    return TableSchema(TableSummary("probe", "table", None, False, sql), infos, (), (), (), ())


def kind_of(name: str, declared: str, rows=(), sql: str = "") -> ColumnKind:
    return infer_kinds(schema_of((name, declared), sql=sql), [(value,) for value in rows])[0]


class RecordsFixtureKinds(unittest.TestCase):
    def setUp(self):
        self.directory = scratch_directory(self)
        self.engine = SqliteEngine.open(build_records_fixture(self.directory / "records.db"))
        self.addCleanup(self.engine.close)

    def test_every_records_column_infers_its_kind_from_the_first_page(self):
        schema = self.engine.table_schema("records")
        page = self.engine.read_page(PageRequest("records", page_size=RECORD_COUNT))
        kinds = infer_kinds(schema, page.rows)
        self.assertEqual([kind.name for kind in kinds], list(RECORD_COLUMNS))
        self.assertEqual({kind.name: kind.kind for kind in kinds}, EXPECTED_RECORD_KINDS)
        by_name = {kind.name: kind for kind in kinds}
        self.assertEqual(by_name["state"].choices, RECORD_STATES)
        self.assertEqual(by_name["creator_kind"].choices, tuple(sorted(CREATOR_KINDS)))
        self.assertEqual((by_name["id"].declared_type, by_name["byte_count"].declared_type), ("TEXT", "INTEGER"))
        self.assertEqual(by_name["completed"].choices, ())

    def test_schema_alone_keeps_the_declared_rules_and_defers_the_sampled_ones(self):
        kinds = {kind.name: kind.kind for kind in infer_kinds(self.engine.table_schema("records"))}
        self.assertEqual(kinds["state"], KIND_ENUMERATION)
        self.assertEqual(kinds["completed"], KIND_BOOLEAN)
        self.assertEqual(kinds["payload_json"], KIND_JSON)
        self.assertEqual(kinds["creator_kind"], KIND_TEXT)
        self.assertEqual(kinds["attachment"], KIND_BLOB)

    def test_the_children_fixture_reads_ids_amount_and_json_payload(self):
        engine = SqliteEngine.open(build_sqlite_fixture(self.directory / "fixture.db"))
        self.addCleanup(engine.close)
        page = engine.read_page(PageRequest("children", page_size=30))
        kinds = infer_kinds(engine.table_schema("children"), page.rows)
        self.assertEqual([kind.kind for kind in kinds], [KIND_IDENTIFIER, KIND_IDENTIFIER, KIND_TEXT, KIND_NUMBER, KIND_JSON])


class RuleChecks(unittest.TestCase):
    def test_names_and_types_decide_the_declared_kinds(self):
        self.assertEqual(kind_of("session_id", "INTEGER").kind, KIND_IDENTIFIER)
        self.assertEqual(kind_of("machine_id_hash", "TEXT").kind, KIND_HASH)
        self.assertEqual(kind_of("digest", "TEXT").kind, KIND_HASH)
        self.assertEqual(kind_of("occurred_at", "TEXT").kind, KIND_TIMESTAMP)
        self.assertEqual(kind_of("birthday", "DATE").kind, KIND_TIMESTAMP)
        self.assertEqual(kind_of("is_blank", "INTEGER").kind, KIND_BOOLEAN)
        self.assertEqual(kind_of("sync_enabled", "INTEGER").kind, KIND_BOOLEAN)
        self.assertEqual(kind_of("data_json", "TEXT").kind, KIND_JSON)
        self.assertEqual(kind_of("amount", "REAL").kind, KIND_NUMBER)
        self.assertEqual(kind_of("total_count", "TEXT").kind, KIND_NUMBER)
        self.assertEqual(kind_of("elapsed_ms", "INTEGER").kind, KIND_NUMBER)
        self.assertEqual(kind_of("home_url", "TEXT").kind, KIND_PATH)
        self.assertEqual(kind_of("cwd", "TEXT").kind, KIND_PATH)
        self.assertEqual(kind_of("title", "TEXT").kind, KIND_LONG_TEXT)
        self.assertEqual(kind_of("abandon_reason_text", "TEXT").kind, KIND_LONG_TEXT)
        self.assertEqual(kind_of("picture", "BLOB").kind, KIND_BLOB)
        self.assertEqual(kind_of("label", "TEXT").kind, KIND_TEXT)
        self.assertEqual(kind_of("label", "").kind, KIND_TEXT)

    def test_check_constraints_decide_booleans_and_enumerations(self):
        flag = "CREATE TABLE probe(flag INTEGER CHECK (flag IN (1, 0)), level INTEGER CHECK (level IN (0, 1, 2)))"
        self.assertEqual(kind_of("flag", "INTEGER", sql=flag).kind, KIND_BOOLEAN)
        self.assertEqual(kind_of("level", "INTEGER", sql=flag).kind, KIND_NUMBER)
        mode = "CREATE TABLE probe(mode TEXT CHECK (mode IN ('a,b', 'c(d)', 'e''f', 'plain')))"
        self.assertEqual(kind_of("mode", "TEXT", sql=mode), ColumnKind("mode", KIND_ENUMERATION, "TEXT",
                                                                      ("a,b", "c(d)", "e'f", "plain")))
        self.assertEqual(kind_of("payload", "TEXT", sql="CHECK (payload IS NULL OR json_valid(payload))").kind, KIND_JSON)

    def test_samples_decide_timestamps_json_enumerations_long_text_and_blobs(self):
        self.assertEqual(kind_of("stamp", "TEXT", ["2026-09-14 20:31:36", "2026-09-14T20:31:36.250Z"]).kind, KIND_TIMESTAMP)
        self.assertEqual(kind_of("stamp", "TEXT", ["2026-09-14", "2026-09-15 08:00", "2026-09-15T08:00+02:00"]).kind,
                         KIND_TIMESTAMP)
        self.assertEqual(kind_of("stamp", "TEXT", ["2026-09-14", "yesterday"]).kind, KIND_TEXT)
        self.assertEqual(kind_of("doc", "TEXT", ['{"a": 1}', "[1, 2]"]).kind, KIND_JSON)
        self.assertEqual(kind_of("doc", "TEXT", ['{"a": 1}', "plain"]).kind, KIND_TEXT)
        self.assertEqual(kind_of("kind", "TEXT", ["b", "a", "b"]), ColumnKind("kind", KIND_ENUMERATION, "TEXT", ("a", "b")))
        self.assertEqual(kind_of("kind", "TEXT", [f"value {index}" for index in range(20)]).kind, KIND_TEXT)
        self.assertEqual(kind_of("kind", "TEXT", ["x" * 60]).kind, KIND_TEXT)
        self.assertEqual(kind_of("kind", "TEXT").kind, KIND_TEXT)
        self.assertEqual(kind_of("comment", "TEXT", ["short", "y" * 121]).kind, KIND_LONG_TEXT)
        self.assertEqual(kind_of("comment", "TEXT", ["short\n" + "y" * 200]).kind, KIND_TEXT)
        self.assertEqual(kind_of("raw", "TEXT", [b"\x00\x01"]).kind, KIND_BLOB)
        self.assertEqual(kind_of("raw", "TEXT", [None, None]).kind, KIND_TEXT)

    def test_sampling_bounds_cap_enumerations_and_skip_long_json(self):
        within = [f"v{index}" for index in range(ENUMERATION_LIMIT)]
        self.assertEqual(kind_of("kind", "TEXT", within).choices, tuple(sorted(within)))
        self.assertEqual(kind_of("kind", "TEXT", within + ["one more"]).kind, KIND_TEXT)
        at_bound = '["' + "x" * (JSON_PARSE_LENGTH - 4) + '"]'
        over_bound = '["' + "x" * (JSON_PARSE_LENGTH - 3) + '"]'
        self.assertEqual((len(at_bound), len(over_bound)), (JSON_PARSE_LENGTH, JSON_PARSE_LENGTH + 1))
        self.assertEqual(parse_json(at_bound), ["x" * (JSON_PARSE_LENGTH - 4)])
        self.assertIsNone(parse_json(over_bound))
        self.assertEqual(kind_of("doc", "TEXT", [at_bound]).kind, KIND_JSON)
        self.assertEqual(kind_of("doc", "TEXT", [over_bound]).kind, KIND_LONG_TEXT)
        self.assertEqual(kind_display(KIND_JSON, at_bound), "[…] 1 items")
        self.assertEqual(kind_display(KIND_JSON, over_bound), over_bound[:119] + "…")

    def test_check_parser_reads_every_list_and_json_valid_reads_every_column(self):
        sql = ('CREATE TABLE t(a TEXT CHECK ("a" IN (\'x\', \'y\')), b INTEGER CHECK (b IN (0,1)), '
               "c TEXT CHECK (c IN ('p(q)', 'r,s', 'it''s')), d TEXT CHECK (json_valid(d)), e TEXT CHECK (length(e) > 0))")
        self.assertEqual(check_choices(sql), {"a": ("x", "y"), "b": ("0", "1"), "c": ("p(q)", "r,s", "it's")})
        self.assertEqual(json_valid_columns(sql), frozenset({"d"}))
        self.assertEqual(check_choices("CREATE VIEW v AS SELECT 1"), {})
        self.assertEqual(check_choices("CHECK (state IN ()"), {"state": ()})

    def test_key_like_names(self):
        self.assertTrue(is_key_like("id") and is_key_like("plan_id") and is_key_like("content_hash"))
        self.assertTrue(is_key_like("api_key") and is_key_like("session_token") and is_key_like("hashed"))
        self.assertFalse(is_key_like("label") or is_key_like("identity"))


class WordingChecks(unittest.TestCase):
    def test_kind_display_per_kind(self):
        digest = record_digest(1)
        self.assertEqual(kind_display(KIND_NUMBER, 1234567), "1,234,567")
        self.assertEqual(kind_display(KIND_NUMBER, 1234.5), "1,234.5")
        self.assertEqual(kind_display(KIND_NUMBER, True), "1")
        self.assertEqual(kind_display(KIND_NUMBER, "12"), "12")
        self.assertEqual((kind_display(KIND_BOOLEAN, 1), kind_display(KIND_BOOLEAN, 0)), ("yes", "no"))
        self.assertEqual((kind_display(KIND_BOOLEAN, "true"), kind_display(KIND_BOOLEAN, "maybe")), ("yes", "maybe"))
        self.assertEqual(kind_display(KIND_HASH, digest), digest[:12] + "…")
        self.assertEqual(kind_display(KIND_HASH, "abc"), "abc")
        self.assertEqual(kind_display(KIND_JSON, '{"a": 1, "b": [2]}'), "{…} 2 keys")
        self.assertEqual(kind_display(KIND_JSON, "[1, 2, 3]"), "[…] 3 items")
        self.assertEqual(kind_display(KIND_JSON, "not json"), "not json")
        self.assertEqual(kind_display(KIND_TIMESTAMP, "2026-09-14T20:31:36Z"), "2026-09-14 20:31:36 UTC")
        self.assertEqual(kind_display(KIND_TIMESTAMP, "2026-09-14T20:31:36+02:00"), "2026-09-14 20:31:36+02:00")
        self.assertEqual(kind_display(KIND_TIMESTAMP, "2026-09-14"), "2026-09-14")
        self.assertEqual(kind_display(KIND_TIMESTAMP, "soon"), "soon")
        self.assertEqual(kind_display(KIND_TEXT, None), "NULL")
        self.assertEqual(kind_display(KIND_BLOB, b"\x00\x01\x02"), "binary, 3 bytes")
        self.assertEqual(kind_display(KIND_LONG_TEXT, "first line\nsecond"), "first line")
        long_line = "x" * 300
        self.assertEqual(len(kind_display(KIND_TEXT, long_line)), column_kinds.DISPLAY_LENGTH)
        self.assertEqual(kind_display(KIND_IDENTIFIER, "p_1"), "p_1")

    def test_kind_tone_word_table(self):
        self.assertEqual([kind_tone(word) for word in ("completed", "Active", "approved", 1, "yes")], [TONE_SUCCESS] * 5)
        self.assertEqual([kind_tone(word) for word in ("failed", "canceled", "invalid", "error")], [TONE_DANGER] * 4)
        self.assertEqual([kind_tone(word) for word in ("running", "draft", "in-review", "unknown")], [TONE_WARNING] * 4)
        self.assertEqual([kind_tone(word) for word in ("purple", 0, "", None)], [TONE_NEUTRAL] * 4)


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core",
    "subjects": [
        "kaizen_components.database_explorer.column_kinds",
    ],
    "effect": "database",
}

if __name__ == "__main__":
    unittest.main()
