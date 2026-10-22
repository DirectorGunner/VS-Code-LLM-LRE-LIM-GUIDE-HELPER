"""Annotation retrieval: an anchor naming no existing task, plan, or goal is an invalid work-axis
position, whatever its prefix, an existing position lists its levels, and a search without a query
lists every current note in creation order."""

import unittest
from unittest.mock import patch

from records_fixture import RecordsFixture, plan_payload
from kaizen_components import annotation_records as notes, db, plan_aggregate_records as plans
import kaizen_components.adapt.completion_authority as adapt_completion_authority
import kaizen_components.adapt.plan_lifecycle as adapt_plan_lifecycle
import kaizen_components.scope.plan_authoring as scope_plan_authoring
import kaizen_components.manage.annotation_records as manage_annotation_records
import kaizen_components.savmi.annotation_support as savmi_annotation_support
from kaizen_components.denials import KaizenDenied


class AnnotationRetrievalChecks(unittest.TestCase):
    def setUp(self):
        self.fixture = RecordsFixture(
                           db,
                           adapt_completion_authority,
                           adapt_plan_lifecycle,
                           plans,
                           scope_plan_authoring,
                           notes,
                           manage_annotation_records,
                           savmi_annotation_support,
                       )
        self.addCleanup(self.fixture.close)
        self.plan = scope_plan_authoring.create_plan(plan_payload())

    def assert_position_invalid(self, anchor):
        with self.assertRaises(KaizenDenied) as denied:
            notes.proximity_annotations(anchor, 10)
        self.assertEqual(denied.exception.code, "DENIED_ANNOTATION_POSITION_INVALID")
        self.assertEqual(denied.exception.fields["id"], anchor)
        self.assertNotIn("table", denied.exception.fields)

    def test_a_gotcha_id_is_an_invalid_position(self):
        self.assert_position_invalid("got_20260101000000_0000000000")

    def test_an_absent_goal_plan_or_task_is_an_invalid_position(self):
        for anchor in ("g_20260101000000_0000000000", "p_20260101000000_0000000000",
                       "t_20260101000000_0000000000"):
            self.assert_position_invalid(anchor)

    def test_an_existing_plan_lists_its_levels(self):
        result = notes.proximity_annotations(self.plan["id"], 10)
        self.assertEqual(result["status"], "OK")
        self.assertEqual([level["level"] for level in result["levels"]], ["plan", "goal"])
        self.assertEqual(result["levels"][0]["target_id"], self.plan["id"])
        self.assertIsNone(result["levels"][1]["target_id"])
        self.assertEqual(result["count"], 0)

    def note(self, body, **fields):
        return notes.write_annotation({"target_type": "plan", "target_id": self.plan["id"],
                                       "owning_layer": "scope", "body": body, **fields})

    def test_search_without_a_query_lists_every_current_note_in_creation_order(self):
        # Writes inside one clock tick share a timestamp, so each write gets its own.
        stamps = [f"2026-01-01T00:00:0{second}+00:00" for second in range(3)]
        with patch.object(notes, "now", side_effect=stamps):
            first = self.note("first")
            self.note("second")
            self.note("first, corrected", replaces_annotation_id=first["id"])
        listed = savmi_annotation_support.annotation_search({})
        self.assertEqual(listed["status"], "OK")
        self.assertEqual([record["body"] for record in listed["records"]], ["second", "first, corrected"])
        self.assertEqual((listed["count"], listed["archived_count"]), (2, 1))
        limited = savmi_annotation_support.annotation_search({"--limit": "1"})
        self.assertEqual([record["body"] for record in limited["records"]], ["second"])
        self.assertEqual(limited["count"], 2)


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core",
    "subjects": [
        'kaizen_components.annotation_records', 'kaizen_components.manage.annotation_records', 'kaizen_components.savmi.annotation_support',
        "kaizen_components.db",
        "kaizen_components.denials",
        'kaizen_components.adapt.completion_authority', 'kaizen_components.adapt.plan_lifecycle', 'kaizen_components.plan_aggregate_records', 'kaizen_components.scope.plan_authoring',
    ],
    "effect": "database",
}



if __name__ == "__main__":
    unittest.main()
