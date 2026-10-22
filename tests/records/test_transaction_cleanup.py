"""Import cleanup executes under the writer lock on callback and commit failure."""

import unittest

from kaizen_components.db_retry import with_retry


class TransactionCleanupChecks(unittest.TestCase):
    def test_cleanup_precedes_rollback_and_close_on_operation_or_commit_error(self):
        for fail_commit in (False, True):
            with self.subTest(fail_commit=fail_commit):
                events = []

                class Connection:
                    in_transaction = False

                    def execute(self, sql):
                        events.append(sql)
                        if sql == "BEGIN IMMEDIATE":
                            self.in_transaction = True
                        elif sql == "COMMIT" and fail_commit:
                            raise ValueError("commit failure")
                        else:
                            self.in_transaction = False

                    def close(self):
                        events.append("close")

                def operation(conn, attempt):
                    if not fail_commit:
                        raise ValueError("operation failure")
                    return "ready"

                def cleanup(conn, error):
                    self.assertTrue(conn.in_transaction)
                    events.append("cleanup")

                with self.assertRaises(ValueError):
                    with_retry(Connection, operation, failure_cleanup=cleanup)
                self.assertEqual(events[-3:], ["cleanup", "ROLLBACK", "close"])


KAIZEN_TEST_DECLARATIONS = {"lane": "core", "effect": "pure",
                            "subjects": ["kaizen_components.db_retry"]}


if __name__ == "__main__":
    unittest.main()
