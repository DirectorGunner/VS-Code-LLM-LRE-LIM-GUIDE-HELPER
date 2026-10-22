"""Configuration pruning retains the newest recorded generation and its settings."""

import unittest

from records_fixture import RecordsFixture
from kaizen_components import db, planning_support
from kaizen_components.denials import KaizenDenied
from kaizen_components.manage import configuration_service as configuration

HASH = "a" * 64
STAMP = "2026-09-01T00:00:00+00:00"


class GenerationPruneChecks(unittest.TestCase):
    def setUp(self):
        self.fixture = RecordsFixture(db, planning_support)
        self.addCleanup(self.fixture.close)

    def count(self, table):
        return self.fixture.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]


    def test_configuration_prune_keeps_the_newest_generation_with_its_settings(self):
        for number in (1, 2, 3):
            sync_id, created_at = f"cfs_{number}", f"2026-09-0{number}T00:00:00+00:00"
            self.fixture.execute(
                "INSERT INTO config_sync (id, created_at, source_document, source_sha256, setting_count, "
                "source_command) VALUES (?,?,?,?,?,?)",
                (sync_id, created_at, "configuration.toml", HASH, 2, "manage configuration sync"))
            for key in ("audit.limit", "audit.target"):
                self.fixture.execute(
                    "INSERT INTO config_settings (sync_id, semantic_key, value_type, integer_value, source_document, "
                    "source_sha256, synced_at, content_hash) VALUES (?,?,?,?,?,?,?,?)",
                    (sync_id, key, "integer", number, "configuration.toml", HASH, created_at, HASH))
        self.fixture.db.commit()
        first = configuration._configuration_prune({})
        self.assertEqual(
            (first["pruned_generations"], first["pruned_count"], first["pruned_rows"], first["remaining"],
             first["current"]), (["cfs_2", "cfs_1"], 2, 4, 1, "cfs_3"))
        self.assertEqual((self.count("config_sync"), self.count("config_settings")), (1, 2))
        self.assertEqual({row[0] for row in self.fixture.execute("SELECT integer_value FROM config_settings")}, {3})
        with self.assertRaises(KaizenDenied):
            configuration._configuration_prune({"retained": 1})
        self.assertEqual(self.count("config_sync"), 1)


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core",
    "subjects": [
        "kaizen_components.manage.configuration_service",
    ],
    "effect": "database",
}

if __name__ == "__main__":
    unittest.main()
