"""A GOTCHA purge deletes the named GOTCHAs whole with their revisions and session attachments, and leaves the
LEARNED and LEARNING beneath them as they are. A retrospective purge deletes the named versions and refuses one whose
replacement is left in place. A record purge confirms the saved plan's own hash, so the keys apply adds to the payload
file do not disturb it while any change to what the plan deletes still refuses."""

import unittest

from records_fixture import RecordsFixture
from kaizen_components import db
from kaizen_components.manage import gotcha_purge
from kaizen_components import planning_support
from kaizen_components.manage import record_purge_apply, record_purge_planning, record_purge_tables
from kaizen_components.improve import retrospective_records
from kaizen_components.denials import KaizenDenied

HASH = "a" * 64
STAMP = "2026-09-01T00:00:00+00:00"
PROVENANCE = ("me_1", HASH, "model")


class GotchaPurgeChecks(unittest.TestCase):
    def setUp(self):
        self.fixture = RecordsFixture(db, planning_support, gotcha_purge)
        self.addCleanup(self.fixture.close)
        self.fixture.execute(
            "INSERT INTO learning (id, created_at, updated_at, scope, status, title, summary, body, source_command, "
            "writer_role, artifact_ids_json, content_hash, current_revision_id, category, priority) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            ("l_1", STAMP, STAMP, "kaizen", "active", "Problem", "Summary.", "Body.", "adapt learning create",
             "agent", "[]", HASH, "lr_1", "behavior", "normal"))
        self.fixture.execute(
            "INSERT INTO learned (id, created_at, updated_at, scope, status, title, summary, body, source_command, "
            "writer_role, artifact_ids_json, source_learning_id, content_hash, current_revision_id) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            ("ld_1", STAMP, STAMP, "kaizen", "active", "Lesson", "Summary.", "Body.", "verify learned create",
             "agent", "[]", "l_1", HASH, "ldr_1"))
        self.fixture.db.commit()

    def count(self, table):
        return self.fixture.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]

    def gotcha(self, number):
        gotcha_id, revision_id = f"got_{number}", f"gotr_{number}"
        self.fixture.execute(
            "INSERT INTO gotcha (id, created_at, updated_at, scope, status, title, summary, body, source_command, "
            "writer_role, artifact_ids_json, source_learned_id, content_hash, current_revision_id) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (gotcha_id, STAMP, STAMP, "kaizen", "active", f"Title {number}", "Summary.", "Body.",
             "manage gotcha create", "agent", "[]", "ld_1", HASH, revision_id))
        self.fixture.execute(
            "INSERT INTO gotcha_revision (id, gotcha_id, created_at, revision_number, summary, body, status, "
            "content_hash, previous_hash, source_command) VALUES (?,?,?,?,?,?,?,?,?,?)",
            (revision_id, gotcha_id, STAMP, 1, "Summary.", "Body.", "active", HASH, None, "manage gotcha create"))
        self.fixture.execute(
            "INSERT INTO session_gotcha (id, session_id, gotcha_revision_id, role, attached_at, content_hash, "
            "model_execution_id, machine_id_hash, creator_kind) VALUES (?,?,?,?,?,?,?,?,?)",
            (f"sg_{number}", "ses_1", revision_id, "context", STAMP, HASH, *PROVENANCE))
        self.fixture.db.commit()
        return gotcha_id

    def test_purge_deletes_the_named_gotchas_whole(self):
        first, second, kept = self.gotcha(1), self.gotcha(2), self.gotcha(3)
        result = gotcha_purge.purge_gotchas({"gotcha_ids": [first, second, first]})
        self.assertEqual((result["purged"], result["count"], result["remaining"]), ([first, second], 2, 1))
        self.assertEqual(result["deleted"], {"session_gotcha": 2, "gotcha_revision": 2, "gotcha": 2})
        self.assertEqual([row[0] for row in self.fixture.execute("SELECT id FROM gotcha")], [kept])
        self.assertEqual((self.count("gotcha_revision"), self.count("session_gotcha"), self.count("learned"),
                          self.count("learning")), (1, 1, 1, 1))

    def test_purge_refuses_a_missing_id_an_empty_list_and_an_extra_field(self):
        present = self.gotcha(1)
        with self.assertRaises(KaizenDenied) as missing:
            gotcha_purge.purge_gotchas({"gotcha_ids": [present, "got_9"]})
        self.assertEqual(missing.exception.code, "DENIED_RECORD_NOT_FOUND")
        with self.assertRaises(KaizenDenied) as empty:
            gotcha_purge.purge_gotchas({"gotcha_ids": []})
        self.assertEqual(empty.exception.code, "DENIED_GOTCHA_PURGE_EMPTY")
        with self.assertRaises(KaizenDenied) as extra:
            gotcha_purge.purge_gotchas({"gotcha_ids": [present], "backup": False})
        self.assertEqual(extra.exception.code, "DENIED_PAYLOAD_FIELDS")
        self.assertEqual(self.count("gotcha"), 1)


class RetrospectivePurgeChecks(unittest.TestCase):
    def setUp(self):
        self.fixture = RecordsFixture(db, planning_support, retrospective_records)
        self.addCleanup(self.fixture.close)

    def retrospective(self, number, replaces=None):
        retrospective_id = f"ret_{number}"
        self.fixture.execute(
            "INSERT INTO retrospective (id, anchor, notes, hypotheses, proposed_changes, replaces_retrospective_id, "
            "created_at, content_hash, model_execution_id, machine_id_hash, creator_kind) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (retrospective_id, "p_1", "Notes.", "[]", "[]", replaces, STAMP, HASH, *PROVENANCE))
        self.fixture.db.commit()
        return retrospective_id

    def test_purge_deletes_named_versions_and_refuses_a_replaced_one_left_alone(self):
        first = self.retrospective(1)
        second = self.retrospective(2, replaces=first)
        third = self.retrospective(3)
        with self.assertRaises(KaizenDenied) as replaced:
            retrospective_records.purge_retrospectives({"retrospective_ids": [first]})
        self.assertEqual(replaced.exception.code, "DENIED_RETROSPECTIVE_PURGE_REPLACED")
        payload = {"retrospective_ids": [first, second]}
        result = retrospective_records.purge_retrospectives(payload)
        self.assertEqual((result["purged"], result["count"], result["remaining"]), ([first, second], 2, 1))
        self.assertEqual([row[0] for row in self.fixture.execute("SELECT id FROM retrospective")], [third])
        with self.assertRaises(KaizenDenied) as empty:
            retrospective_records.purge_retrospectives({"retrospective_ids": ""})
        self.assertEqual(empty.exception.code, "DENIED_RETROSPECTIVE_PURGE_EMPTY")


class RecordPurgePlanIdentityChecks(unittest.TestCase):
    """Apply names its action and confirmation in the file that also carries the saved plan, with no
    backup, so the hash it confirms is taken from the plan's own identity rather than from the file
    as delivered. The identity still covers everything the plan says it will delete."""

    def saved_plan(self):
        plan = {
            "status": "OK",
            "operation": "record-purge",
            "action": "plan",
            "plan_version": record_purge_tables.PLAN_VERSION,
            "planned_at": STAMP,
            "targets": [{"table": "plans", "record_ids": ["p_1"]}],
            "delete_order": ["tasks", "plans"],
            "counts": {"plans": 1, "tasks": 2},
            "total_count": 3,
        }
        plan["plan_sha256"] = record_purge_planning._plan_sha256(plan)
        return plan

    def apply_payload(self, plan):
        return {
            **plan,
            "action": "apply",
            "confirm_plan": plan["plan_sha256"],
        }

    def test_apply_payload_keeps_the_planned_hash(self):
        plan = self.saved_plan()
        payload = self.apply_payload(plan)
        identity = record_purge_planning._saved_plan_identity(payload)
        self.assertEqual(record_purge_planning._plan_sha256(identity), plan["plan_sha256"])
        self.assertEqual(identity["action"], "plan")
        self.assertNotIn("confirm_plan", identity)
        self.assertIs(record_purge_apply._validate_saved_plan(payload, plan["plan_sha256"]), payload)

    def test_a_changed_plan_body_is_refused(self):
        plan = self.saved_plan()
        for field, value in (
            ("targets", [{"table": "plans", "record_ids": ["p_1", "p_2"]}]),
            ("counts", {"plans": 9, "tasks": 2}),
            ("total_count", 99),
            ("delete_order", ["plans"]),
            ("planned_at", "2026-01-01T00:00:00+00:00"),
        ):
            payload = self.apply_payload(plan)
            payload[field] = value
            with self.subTest(field=field), self.assertRaises(KaizenDenied) as refused:
                record_purge_apply._validate_saved_plan(payload, plan["plan_sha256"])
            self.assertEqual(refused.exception.code, "DENIED_PURGE_PLAN_STALE")

    def test_confirmation_must_be_present_and_match(self):
        plan = self.saved_plan()
        with self.assertRaises(KaizenDenied) as missing:
            record_purge_apply._validate_saved_plan(self.apply_payload(plan), None)
        self.assertEqual(missing.exception.code, "DENIED_PURGE_CONFIRM_REQUIRED")
        with self.assertRaises(KaizenDenied) as mismatched:
            record_purge_apply._validate_saved_plan(self.apply_payload(plan), "b" * 64)
        self.assertEqual(mismatched.exception.code, "DENIED_PURGE_PLAN_STALE")

    def test_a_payload_that_is_not_a_saved_plan_is_refused(self):
        plan = self.saved_plan()
        for field, value in (("operation", "something-else"), ("plan_version", 99), ("action", "rehearse")):
            payload = self.apply_payload(plan)
            payload[field] = value
            payload["plan_sha256"] = record_purge_planning._plan_sha256(
                record_purge_planning._saved_plan_identity(payload))
            with self.subTest(field=field), self.assertRaises(KaizenDenied) as refused:
                record_purge_apply._validate_saved_plan(payload, payload["plan_sha256"])
            self.assertEqual(refused.exception.code, "DENIED_PURGE_PLAN_INVALID")


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core",
    "subjects": [
        "kaizen_components.manage.gotcha_purge",
        "kaizen_components.manage.record_purge",
        "kaizen_components.manage.record_purge_apply",
        "kaizen_components.manage.record_purge_planning",
        "kaizen_components.improve.retrospective_records",
    ],
    "effect": "database",
}

if __name__ == "__main__":
    unittest.main()
