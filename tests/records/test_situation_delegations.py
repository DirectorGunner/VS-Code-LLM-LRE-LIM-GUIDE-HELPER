"""Open delegations follow all descendants without returning source prose."""

import json
import unittest
from unittest.mock import patch

from records_fixture import RecordsFixture, plan_payload
from delegation_conversion_fixture import convert, original_rows
from kaizen_components import db
from kaizen_components import goal_records
from kaizen_components import plan_aggregate_records as plans
from kaizen_components import program_records
from kaizen_components.adapt import situation_report
import kaizen_components.adapt.completion_authority as adapt_completion_authority
import kaizen_components.adapt.plan_lifecycle as adapt_plan_lifecycle
import kaizen_components.scope.plan_authoring as scope_plan_authoring
import kaizen_components.adapt.goal_lifecycle as adapt_goal_lifecycle
import kaizen_components.scope.goal_authoring as scope_goal_authoring
import kaizen_components.adapt.program_lifecycle as adapt_program_lifecycle
import kaizen_components.scope.program_authoring as scope_program_authoring
from kaizen_components.delegation_hashes import packet_hash


class SituationDelegationChecks(unittest.TestCase):
    def setUp(self):
        self.fixture = RecordsFixture(
                           db,
                           adapt_completion_authority,
                           adapt_plan_lifecycle,
                           plans,
                           scope_plan_authoring,
                           adapt_goal_lifecycle,
                           goal_records,
                           scope_goal_authoring,
                           adapt_program_lifecycle,
                           program_records,
                           scope_program_authoring,
                           situation_report,
                       )
        self.addCleanup(self.fixture.close)

    def _plan(self, **extra):
        return scope_plan_authoring.create_plan({**plan_payload(), **extra})

    def _packet(self, ident, target, *, request=None, task_ids=None):
        row = dict(id=ident, created_at="2026-09-20T00:00:00Z", packet_type="ingest" if request else "request",
                   target_id=target, request_id=request, title="Assignment", summary="Bounded assignment.",
                   body="SECRET CONDITIONAL PROSE", payload_json=json.dumps({"delegation": {"task_ids": task_ids or []}}))
        row["content_hash"] = packet_hash(row)
        self.fixture.execute("INSERT INTO subagent_packets (" + ",".join(row) + ") VALUES (" +
                             ",".join("?" for _ in row) + ")", tuple(row.values()))
        self.fixture.db.commit()

    def test_full_hierarchy_deduplicates_and_excludes_siblings_and_ancestors(self):
        first = self._plan(plan_group_id="delegation-group")
        sibling = self._plan()
        program = scope_program_authoring.create_program({"title": "Program", "summary": "Both members.",
            "plan_group_id": "delegation-group", "members": [
                {"plan_id": row["id"], "plan_revision_id": row["revision_id"]} for row in (first,)]})
        second = self._plan(plan_group_id="delegation-group")
        goal = scope_goal_authoring.create_goal({"title": "Goal", "summary": "Program and repeated member.",
            "goal_text": "Finish both.", "work_ids": [program["id"], second["id"]]})
        task = plans.inspect_plan(second["id"])["record"]["tasks"][0]["task_id"]
        self._packet("sp_program", program["id"])
        self._packet("sp_second", second["id"], task_ids=[task])
        self._packet("sp_task", task)
        self._packet("sp_sibling", sibling["id"])
        self._packet("sp_answered", first["id"])
        self._packet("sp_result", first["id"], request="sp_answered")
        for anchor, expected in ((program["id"], {"sp_program", "sp_second", "sp_task"}),
                                 (goal["id"], {"sp_program", "sp_second", "sp_task"}),
                                 (second["id"], {"sp_second", "sp_task"})):
            with self.subTest(anchor=anchor):
                queries = []
                execute = self.fixture.execute

                def inspect_sql(sql, parameters=()):
                    if sql.lstrip().upper().startswith("SELECT"):
                        self.assertTrue(self.fixture.db.in_transaction, "report query escaped its snapshot")
                    if "subagent_packets" in sql and sql.lstrip().upper().startswith("SELECT"):
                        queries.append(sql.split("FROM", 1)[0])
                    return execute(sql, parameters)

                with patch.object(self.fixture, "execute", side_effect=inspect_sql):
                    report = situation_report.situation_report(anchor)
                self.assertEqual({row["id"] for row in report["delegations"]}, expected)
                self.assertEqual(len(report["delegations"]), len(expected))
                self.assertNotIn("SECRET CONDITIONAL PROSE", json.dumps(report))
                self.assertTrue(queries)
                self.assertTrue(all("body" not in query for query in queries))
        self.assertNotIn("delegations", situation_report.situation_report(first["id"]))
        self._packet("sp_task_result", task, request="sp_task")
        self._packet("sp_second_result", second["id"], request="sp_second")
        self.assertNotIn("delegations", situation_report.situation_report(second["id"]))

    def test_converted_request_reports_historical_evidence_on_its_descendant(self):
        plan = self._plan()
        task_id = plans.inspect_plan(plan["id"])["record"]["tasks"][0]["task_id"]
        rows = original_rows()
        original = rows[0]
        original["task_id"] = task_id
        convert(self.fixture, rows)
        report = situation_report.situation_report(plan["id"])
        self.assertEqual(len(report["delegations"]), 1)
        request = report["delegations"][0]
        self.assertEqual(request["target_id"], task_id)
        self.assertTrue(request["historical_unlinked"])
        self.assertEqual(request["historical_evidence"]["original_content_hash"], original["content_hash"])
        self.assertNotIn("body", request)


if __name__ == "__main__":
    unittest.main()

KAIZEN_TEST_DECLARATIONS = {
    "lane": "core",
    "subjects": [
        'kaizen_components.adapt.situation_report',
        'kaizen_components.delegation_conversion',
    ],
    "effect": "database",
}
