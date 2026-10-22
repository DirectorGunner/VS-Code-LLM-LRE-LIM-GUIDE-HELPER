"""Isolated record handlers backed exclusively by test-prefixed in-memory tables."""

from contextlib import ExitStack
import re
import sqlite3
import sys
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from kaizen_components import db_schema, planning_support


class RecordsFixture:
    def __init__(self, *modules):
        self.db = sqlite3.connect(":memory:")
        self.patches = ExitStack()
        declarations = (*db_schema.DDL, *db_schema.INDEXES)
        self.names = set()
        for sql in declarations:
            match = re.search(
                r"CREATE\s+(?:UNIQUE\s+)?(?:TABLE|INDEX|TRIGGER)\s+"
                r"(?:IF\s+NOT\s+EXISTS\s+)?[\"`]?([A-Za-z_]\w*)", sql, re.I)
            if match:
                self.names.add(match[1])
        for sql in declarations:
            self.execute(sql)
        for table, column, definition in db_schema.ADDITIVE_COLUMNS:
            if table not in self.names:
                continue
            columns = {row[1] for row in self.execute(f'PRAGMA table_info("{table}")')}
            if column not in columns:
                self.execute(f'ALTER TABLE "{table}" ADD COLUMN "{column}" {definition}')
        if any(getattr(module, "__name__", "") == "kaizen_components.scope.plan_authoring" for module in modules):
            seed_doctrine(self.execute)
        self.db.commit()
        tables = [row[0] for row in self.db.execute(
            "SELECT name FROM sqlite_master WHERE type='table'")]
        assert all(name.startswith(("test_", "sqlite_")) for name in tables), tables
        provenance = planning_support.CreatorProvenance(machine_id_hash="a" * 64)
        for module in modules:
            replacements = {
                "write_tx": self.write,
                "read_retry": lambda fn, **kwargs: fn(self),
                "fetch_one": lambda sql, params=(): self.execute(sql, params).fetchone(),
                "fetch_all": lambda sql, params=(): self.execute(sql, params).fetchall(),
                "creator_provenance": lambda: provenance,
                "_REVISION_DELETE_GUARD": "test_trg_task_revision_no_delete",
            }
            for name, value in replacements.items():
                if hasattr(module, name):
                    self.patches.enter_context(patch.object(module, name, value))

    def execute(self, sql, parameters=()):
        def translate(match):
            token = match[0]
            if token in self.names and not token.startswith("test_"):
                return "test_" + token
            return token

        # A line comment is skipped whole, so an apostrophe in one cannot open a string that swallows
        # the names after it.
        translated = re.sub(r"--[^\n]*|'(?:''|[^'])*'|[A-Za-z_]\w*", translate, sql)
        return self.db.execute(translated, parameters)

    def write(self, operation, **kwargs):
        assert not self.db.in_transaction, "nested transaction"
        try:
            self.db.execute("BEGIN IMMEDIATE")
            result = operation(self, 1)
            self.db.commit()
            return result
        except BaseException:
            self.db.rollback()
            raise

    def close(self):
        self.patches.close()
        self.db.close()


FIXTURE_RULE = {"display_id": "FXT-001", "entity_id": "rule_records_fixture"}


def seed_doctrine(execute):
    """Publish the one rule plan_payload names: its entity, its first revision, then the published pointer."""

    stamp, revision = "2026-01-01T00:00:00+00:00", "rev_records_fixture"
    execute("INSERT INTO doctrine_entity (id,namespace_id,audience,kind,created_at) VALUES (?,?,?,?,?)",
            (FIXTURE_RULE["entity_id"], "records_fixture", "project", "rule", stamp))
    execute(
        "INSERT INTO doctrine_revision (id,entity_id,revision_number,body,term,metadata_json,placement_json,"
        "body_sha256,revision_sha256,created_at) VALUES (?,?,1,?,?,?,?,?,?,?)",
        (revision, FIXTURE_RULE["entity_id"], "Record tests follow this rule.", "",
         '{"categories":["process"]}',
         '{"document_id":"records_fixture","display_id":"' + FIXTURE_RULE["display_id"] + '","order":1}',
         "b" * 64, "c" * 64, stamp))
    execute("UPDATE doctrine_entity SET published_revision_id=? WHERE id=?", (revision, FIXTURE_RULE["entity_id"]))


def plan_payload():
    return {
        "title": "Records fixture", "summary": "Exercise exact record targets.",
        "body": "Isolated deterministic fixture.", "doctrine_ids": [FIXTURE_RULE["display_id"]],
        "tasks": [{"title": "Fixture task", "summary": "Check record writes."}],
    }


def owner_completes(**switches):
    """Read the declared settings with the named owner_completes switches set as given.

    `owner_completes(plan=True, research=False)` sets adapt.owner_completes_plan and
    adapt.owner_completes_research; every other declared value reads as configuration.toml declares it.
    """

    from kaizen_components import configuration_settings

    values = {**configuration_settings.snapshot(),
              **{f"adapt.owner_completes_{key}": value for key, value in switches.items()}}
    return patch.object(configuration_settings, "snapshot", return_value=values)
