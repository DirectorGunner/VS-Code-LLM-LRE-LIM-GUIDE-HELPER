"""Ungated query-only reads and honest integrity reporting."""

import sqlite3
import unittest
from unittest.mock import patch

from records_fixture import RecordsFixture, plan_payload
from kaizen_components import db, plan_aggregate_records as plans
import kaizen_components.adapt.completion_authority as adapt_completion_authority
import kaizen_components.adapt.plan_lifecycle as adapt_plan_lifecycle
import kaizen_components.scope.plan_authoring as scope_plan_authoring
from kaizen_components.database_lifecycle import queries_and_integrity as reads, schema_connections
from kaizen_components.denials import KaizenDenied


def connection(value):
    result = sqlite3.connect(":memory:")
    result.execute("CREATE TABLE test_records(value INTEGER)")
    result.execute("INSERT INTO test_records VALUES(?)", (value,))
    result.commit()
    result.execute("PRAGMA query_only=ON")
    return result


class ReadChecks(unittest.TestCase):
    def test_two_catalogs_with_same_schema_version_read_independently(self):
        connections = [connection(12), connection(34)]
        self.assertEqual(*(conn.execute("PRAGMA schema_version").fetchone() for conn in connections))
        with patch.object(schema_connections, "connect_readonly", side_effect=connections), \
                patch.object(reads.schema_difference, "classify", side_effect=AssertionError("global gate")):
            for expected in (12, 34):
                result = reads.read_retry(lambda conn: conn.execute("SELECT value FROM test_records").fetchone())
                self.assertEqual(result, (expected,))
        for conn in connections:
            with self.assertRaises(sqlite3.ProgrammingError):
                conn.execute("SELECT 1")

    def test_query_only_is_still_enforced(self):
        conn = connection(12)
        with patch.object(schema_connections, "connect_readonly", return_value=conn):
            with self.assertRaises(KaizenDenied) as denied:
                reads.read_retry(lambda handle: handle.execute("INSERT INTO test_records VALUES(99)"))
        self.assertIn("readonly", denied.exception.payload()["reason"])

    def test_link_check_is_not_reported_as_content_verification(self):
        fixture = RecordsFixture(db, adapt_completion_authority, adapt_plan_lifecycle, plans, scope_plan_authoring)
        self.addCleanup(fixture.close)
        created = scope_plan_authoring.create_plan(plan_payload())
        fixture.execute("UPDATE plans SET title='Altered without changing hash' WHERE id=?", (created["id"],))
        result = plans.inspect_plan(created["id"])
        self.assertTrue(result["links_ok"])
        self.assertFalse(result["content_hash_verified"])
        self.assertNotIn("chain_ok", result)


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core",
    "subjects": [
        "kaizen_components.database_lifecycle.queries_and_integrity",
        "kaizen_components.database_lifecycle.schema_connections",
        "kaizen_components.db",
        "kaizen_components.denials",
        'kaizen_components.adapt.completion_authority', 'kaizen_components.adapt.plan_lifecycle', 'kaizen_components.plan_aggregate_records', 'kaizen_components.scope.plan_authoring',
    ],
    "effect": "database",
}



if __name__ == "__main__":
    unittest.main(verbosity=2)
