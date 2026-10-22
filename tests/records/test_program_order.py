"""Program order from position: execution_order is assigned from list position on every program write and refused
as an input, a plan or research record created into a group joins its program as the last member, `scope program
reorder` moves the members and refuses a set change, every program revision keeps its own manifest, and `adapt
program discover` lists the group in the program's order."""

import unittest
from unittest.mock import patch

from records_fixture import RecordsFixture, plan_payload
from kaizen_components import db
from kaizen_components import plan_aggregate_records as plans
from kaizen_components import program_records
from kaizen_components.adapt import program_resume
import kaizen_components.adapt.completion_authority as adapt_completion_authority
import kaizen_components.adapt.plan_lifecycle as adapt_plan_lifecycle
import kaizen_components.scope.plan_authoring as scope_plan_authoring
import kaizen_components.adapt.program_lifecycle as adapt_program_lifecycle
import kaizen_components.scope.program_authoring as scope_program_authoring
from kaizen_components import plan_owned_task_records as tasks
import kaizen_components.adapt.task_lifecycle as adapt_task_lifecycle
import kaizen_components.scope.task_revision as scope_task_revision
import kaizen_components.scope.task_creation as scope_task_creation
from kaizen_components.denials import KaizenDenied
from kaizen_components.savmi import help_text
from kaizen_components.savmi import parser
from kaizen_components.scope import service as scope_service

GROUP = "group-order"


class ProgramOrderChecks(unittest.TestCase):
    def setUp(self):
        self.fixture = RecordsFixture(
                           db,
                           adapt_completion_authority,
                           adapt_plan_lifecycle,
                           plans,
                           scope_plan_authoring,
                           adapt_task_lifecycle,
                           scope_task_revision,
                           tasks,
                           scope_task_creation,
                           scope_task_revision,
                           adapt_program_lifecycle,
                           program_records,
                           scope_program_authoring,
                           program_resume,
                       )
        self.addCleanup(self.fixture.close)

    def _member(self, group=GROUP):
        return scope_plan_authoring.create_plan({**plan_payload(), "plan_group_id": group})

    def _program(self, members=(), group=GROUP):
        return scope_program_authoring.create_program({
            "plan_group_id": group, "title": "Program", "summary": "A program.",
            "members": [{"plan_id": member["id"], "plan_revision_id": member["revision_id"]} for member in members],
        })

    def _manifest(self, program_id):
        """The program's current revision id and its member plan ids in execution order, after checking that the
        order counts 1 to n."""

        record = program_records.inspect_program(program_id)["record"]
        members = record["members"]
        self.assertEqual([item["execution_order"] for item in members], list(range(1, len(members) + 1)))
        return record["current_revision_id"], [item["plan_id"] for item in members]

    def _pinned(self, program_id):
        return {item["plan_id"]: item["plan_revision_id"]
                for item in program_records.inspect_program(program_id)["record"]["members"]}

    def _revisions(self, program_id):
        """The member plan ids of every revision of the program, oldest first."""

        revisions = program_records.inspect_program(program_id)["revisions"]
        return [[item["plan_id"] for item in revision["members"]]
                for revision in sorted(revisions, key=lambda revision: revision["revision_number"])]

    def _reorder(self, program_id, revision_id, plan_ids):
        return scope_program_authoring.reorder_members(program_id, {"expected_revision_id": revision_id,
                                                            "plan_ids": plan_ids})

    def _revise(self, program_id, revision_id, **payload):
        return scope_program_authoring.revise_program(program_id, {"expected_revision_id": revision_id, **payload})

    def _grouped(self):
        """A program over three plans: the first listed at creation, the other two joined on creation."""

        first = self._member()
        program = self._program([first])
        second, third = self._member(), self._member()
        return program["id"], first["id"], second["id"], third["id"]

    def test_a_program_orders_its_members_by_list_position_and_every_revision_keeps_its_manifest(self):
        first = self._member()
        program = self._program([first])
        self.assertEqual(self._manifest(program["id"]), (program["revision_id"], [first["id"]]))
        second, third = self._member(), self._member()
        current = self._manifest(program["id"])
        self.assertEqual(current[1], [first["id"], second["id"], third["id"]])
        pinned = self._pinned(program["id"])
        revised = self._revise(program["id"], current[0], members=[
            {"plan_id": plan_id, "plan_revision_id": pinned[plan_id]}
            for plan_id in (third["id"], first["id"], second["id"])])
        self.assertEqual(self._manifest(program["id"]),
                         (revised["revision_id"], [third["id"], first["id"], second["id"]]))
        self.assertEqual(self._pinned(program["id"]), pinned)
        self.assertEqual(self._revisions(program["id"]), [
            [first["id"]], [first["id"], second["id"]], [first["id"], second["id"], third["id"]],
            [third["id"], first["id"], second["id"]]])

    def test_a_plan_created_into_a_group_joins_its_program_last(self):
        alone = self._member("group-alone")
        self.assertNotIn("program_admission", alone)
        program = self._program()
        self.assertEqual(self._manifest(program["id"])[1], [])
        first = self._member()
        self.assertEqual((first["program_admission"]["action"], first["program_admission"]["member_count"]),
                         ("revised", 1))
        second = scope_plan_authoring.create_plan({**plan_payload(), "plan_group_id": GROUP}, "research")
        self.assertEqual(second["program_admission"]["member_count"], 2)
        third = self._member()
        self.assertEqual(self._manifest(program["id"])[1], [first["id"], second["id"], third["id"]])
        self.assertEqual(self._pinned(program["id"]),
                         {item["id"]: item["revision_id"] for item in (first, second, third)})

    def test_reorder_moves_the_members_and_keeps_each_pinned_revision(self):
        program_id, first, second, third = self._grouped()
        revision, pinned = self._manifest(program_id)[0], self._pinned(program_id)
        result = self._reorder(program_id, revision, [third, first, second])
        self.assertNotEqual(result["revision_id"], revision)
        self.assertEqual(result["moved_member_count"], 3)
        self.assertEqual(result["members"], [
            {"execution_order": order, "plan_id": plan_id, "plan_revision_id": pinned[plan_id]}
            for order, plan_id in enumerate((third, first, second), start=1)])
        self.assertEqual(self._manifest(program_id), (result["revision_id"], [third, first, second]))
        self.assertEqual(self._pinned(program_id), pinned)
        same = self._reorder(program_id, result["revision_id"], [third, first, second])
        self.assertEqual((same["unchanged"], same["revision_id"]), (True, result["revision_id"]))
        self.assertEqual(self._manifest(program_id)[0], result["revision_id"])
        listed = program_resume.discover_plan_group({"plan_group_id": GROUP})
        self.assertEqual([(item["execution_order"], item["plan_id"]) for item in listed["members"]],
                         [(1, third), (2, first), (3, second)])

    def test_reorder_refuses_a_set_change_and_names_its_required_action(self):
        program_id, first, second, third = self._grouped()
        revision = self._manifest(program_id)[0]
        mismatches = (
            ([second, first], {"missing": [third], "unknown": [], "repeated": []}),
            ([third, first, first], {"missing": [second], "unknown": [], "repeated": [first]}),
            ([third, first, second, "p_unknown"], {"missing": [], "unknown": ["p_unknown"], "repeated": []}),
        )
        for plan_ids, expected in mismatches:
            with self.assertRaises(KaizenDenied) as denied:
                self._reorder(program_id, revision, plan_ids)
            self.assertEqual(denied.exception.code, "DENIED_MEMBER_ORDER_MISMATCH")
            self.assertEqual({key: denied.exception.fields[key] for key in expected}, expected)
            self.assertIn("required_action", denied.exception.fields)
        for plan_ids in ([], first, [first, 7]):
            with self.assertRaises(KaizenDenied) as denied:
                self._reorder(program_id, revision, plan_ids)
            self.assertEqual((denied.exception.code, denied.exception.fields["field"]),
                             ("DENIED_FIELD_VALUE", "plan_ids"))
        with self.assertRaises(KaizenDenied) as denied:
            self._reorder(first, self._pinned(program_id)[first], [first])
        self.assertEqual((denied.exception.code, denied.exception.fields["id"]), ("DENIED_RECORD_NOT_FOUND", first))
        moved = self._reorder(program_id, revision, [third, first, second])
        with self.assertRaises(KaizenDenied) as denied:
            self._reorder(program_id, revision, [first, second, third])
        self.assertEqual(denied.exception.code, "DENIED_STALE_REVISION")
        self.assertIn("required_action", denied.exception.fields)
        adapt_program_lifecycle.transition_program(
            program_id,
            {"expected_revision_id": moved["revision_id"],
                                                     "reason": "Stopped."},
            "abandon",
        )
        with self.assertRaises(KaizenDenied) as denied:
            self._reorder(program_id, self._manifest(program_id)[0], [first, second, third])
        self.assertEqual(denied.exception.code, "DENIED_RECORD_ABANDONED")
        self.assertIn("revise the abandoned program", denied.exception.fields["required_action"])
        self.assertEqual(self._manifest(program_id)[1], [third, first, second])

    def test_an_order_field_in_any_payload_is_refused(self):
        program_id, first, second, third = self._grouped()
        revision, pinned = self._manifest(program_id)[0], self._pinned(program_id)
        member = plans.inspect_plan(first)["record"]
        cases = (
            ("execution_order", lambda: scope_plan_authoring.create_plan({**plan_payload(), "plan_group_id": "group-new",
                                                           "execution_order": 1})),
            ("execution_order", lambda: scope_plan_authoring.revise_plan(
                                            first,
                                            {
                "expected_revision_id": member["current_revision_id"], "execution_order": 2},
                                        )),
            ("execution_order", lambda: self._revise(program_id, revision, members=[
                {"execution_order": order, "plan_id": plan_id, "plan_revision_id": pinned[plan_id]}
                for order, plan_id in enumerate((first, second, third), start=1)])),
            ("members", lambda: scope_program_authoring.reorder_members(program_id, {
                "expected_revision_id": revision,
                "members": [{"plan_id": third, "plan_revision_id": pinned[third]}]})),
        )
        for field, attempt in cases:
            with self.subTest(field=field):
                with self.assertRaises(KaizenDenied) as denied:
                    attempt()
                self.assertEqual((denied.exception.code, denied.exception.fields["unknown_fields"]),
                                 ("DENIED_PAYLOAD_FIELDS", [field]))
                self.assertIn("required_action", denied.exception.fields)
        self.assertEqual(self._manifest(program_id), (revision, [first, second, third]))

    def test_discover_lists_the_group_in_its_program_order(self):
        alone = self._member("group-alone")
        solo = program_resume.discover_plan_group({"plan_group_id": "group-alone"})
        self.assertNotIn("program", solo)
        self.assertEqual([(item["execution_order"], item["plan_id"], item["plan_revision_id"], item["state"])
                          for item in solo["members"]], [(1, alone["id"], alone["revision_id"], "ready")])
        program_id, first, second, third = self._grouped()
        revision = self._manifest(program_id)[0]
        self._reorder(program_id, revision, [second, third, first])
        listed = program_resume.discover_plan_group({"plan_group_id": GROUP})
        self.assertEqual((listed["program"]["program_id"], listed["member_count"]), (program_id, 3))
        self.assertEqual([(item["execution_order"], item["plan_id"]) for item in listed["members"]],
                         [(1, second), (2, third), (3, first)])
        self.assertEqual(listed["program"]["program_revision_id"], self._manifest(program_id)[0])
        pinned = self._pinned(program_id)
        self._revise(program_id, self._manifest(program_id)[0], members=[
            {"plan_id": plan_id, "plan_revision_id": pinned[plan_id]} for plan_id in (second, first)])
        with self.assertRaises(KaizenDenied) as denied:
            program_resume.discover_plan_group({"plan_group_id": GROUP})
        self.assertEqual((denied.exception.code, denied.exception.fields["not_in_program"]),
                         ("DENIED_PLAN_NOT_IN_PROGRAM", [third]))
        self.assertIn("scope program revise", denied.exception.fields["required_action"])

    def test_the_reorder_leaf_parses_and_help_states_position_order(self):
        program_id, first, second, third = self._grouped()
        revision = self._manifest(program_id)[0]
        invocation = parser.parse(["scope", "program", "reorder", "--id", program_id])
        payload = {"expected_revision_id": revision, "plan_ids": [third, second, first]}
        with patch.object(scope_service, '_payload', return_value=payload):
            result = scope_service.execute(invocation.leaf, invocation.options)
        self.assertEqual(self._manifest(program_id), (result["revision_id"], [third, second, first]))
        reorder_help = " ".join(help_text.render_leaf("scope", "program", "reorder").split())
        self.assertIn("plan_ids", reorder_help)
        self.assertIn("list position", reorder_help)
        for verb in ("create", "revise"):
            page = " ".join(help_text.render_leaf("scope", "program", verb).split())
            self.assertIn("list position", page)
            self.assertNotIn("subplan", page)
        self.assertNotIn("subplan", help_text.render_leaf("scope", "plan", "create"))


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core",
    "subjects": [
        "kaizen_components.db",
        "kaizen_components.denials",
        'kaizen_components.adapt.completion_authority', 'kaizen_components.adapt.plan_lifecycle', 'kaizen_components.plan_aggregate_records', 'kaizen_components.scope.plan_authoring',
        'kaizen_components.adapt.task_lifecycle', 'kaizen_components.scope.task_revision', 'kaizen_components.plan_owned_task_records', 'kaizen_components.scope.task_creation', 'kaizen_components.scope.task_revision',
        'kaizen_components.adapt.program_lifecycle', 'kaizen_components.program_records', 'kaizen_components.scope.program_authoring',
        "kaizen_components.adapt.program_resume",
        "kaizen_components.program_support",
        "kaizen_components.savmi.help_text",
        "kaizen_components.savmi.parser",
        'kaizen_components.savmi.annotation_support', 'kaizen_components.savmi.request', 'kaizen_components.savmi.service_errors', 'kaizen_components.scope.service',
    ],
    "effect": "database",
}


if __name__ == "__main__":
    unittest.main()
