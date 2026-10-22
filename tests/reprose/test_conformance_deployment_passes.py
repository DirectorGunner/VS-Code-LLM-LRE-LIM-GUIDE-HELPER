"""Deployment conflicts stay in the same campaign for a measured, preserving second pass."""

KAIZEN_TEST_DECLARATIONS = {"lane": "core", "effect": "filesystem", "subjects": [
    "kaizen_components.reprose_engine.conformance.deployment"]}

from unittest import mock

from kaizen_components.reprose_engine.conformance import deployment, identity
from tests.reprose import conformance_fixture as fx
from tests.reprose.test_conformance_application import Application, READING, WRITING


class DeploymentPasses(Application):
    def refreshed(self):
        self.campaign.approve(self.target)
        self.campaign.deploy()
        identifiers = {row.subject: row.task_id for row in self.campaign.tasks(kinds=("deploy",))}
        with mock.patch.object(identity, "current", return_value="b" * 64):
            self.campaign.start()
            self.campaign.drive(fx.Scripted())
        return identifiers

    def test_reapproval_of_unchanged_target_finishes_without_stale_deploy_rows(self):
        self.refreshed()
        with mock.patch.object(identity, "current", return_value="b" * 64):
            approved = self.campaign.approve(self.target)
            result = self.campaign.deploy()
        self.assertEqual(sum(approved["tasks"].values()), 0)
        self.assertEqual(result["remaining"], 0)
        self.assertEqual(result["deployment"]["condition"], "matched")

    def test_reapproval_reuses_task_id_with_the_new_live_precondition(self):
        identifiers = self.refreshed()
        self.hold({READING: "A newly reviewed target baseline.\n"})
        with mock.patch.object(identity, "current", return_value="b" * 64):
            self.campaign.approve(self.target)
            current = next(row for row in self.campaign.tasks(kinds=("deploy",)) if row.subject == READING)
            self.assertEqual(current.task_id, identifiers[READING])
            result = self.campaign.deploy()
        self.assertEqual(result["remaining"], 0)
        self.assertEqual((self.target / READING).read_bytes(), self.staged[READING])

    def test_reapproval_for_another_scratch_target_uses_the_current_plan(self):
        identifiers = self.refreshed()
        target = self.target.parent / "another-target"
        with mock.patch.object(identity, "current", return_value="b" * 64):
            self.campaign.approve(target)
            result = self.campaign.deploy()
        self.assertEqual(result["deployment"]["condition"], "matched")
        self.assertEqual((target / READING).read_bytes(), self.staged[READING])
        current = next(row for row in self.campaign.tasks(kinds=("deploy",)) if row.subject == READING)
        self.assertEqual(current.task_id, identifiers[READING])

    def conflicted(self):
        self.campaign.approve(self.target)
        self.hold({READING: "The owner added this live text.\n"})
        return self.campaign.deploy()

    def test_pass_one_continues_and_pass_two_keeps_conflicts_outstanding(self):
        result = self.conflicted()
        self.assertEqual(self.campaign.stage(), "deploying")
        self.assertEqual(result["remaining"], 1)
        self.assertEqual((self.target / READING).read_text(encoding="utf-8"), "The owner added this live text.\n")
        self.assertEqual((self.target / WRITING).read_bytes(), self.staged[WRITING])
        self.assertEqual([part["pass"] for part in result["passes"]], [1, 2])
        self.assertEqual(result["passes"][1]["attempted"], 1)
        self.assertEqual(result["passes"][1]["skipped"], 1)
        self.assertTrue(all(part["seconds"] >= 0 for part in result["passes"]))

    def test_pass_two_finishes_when_the_live_file_already_matches_the_candidate(self):
        self.conflicted()
        identifier = self.campaign.campaign_id
        self.hold({READING: self.staged[READING]})
        result = self.campaign.deploy()
        self.assertEqual(self.campaign.campaign_id, identifier)
        self.assertEqual((result["remaining"], self.campaign.stage()), (0, "complete"))
        self.assertEqual(result["deployment"]["condition"], "matched")
        self.assertEqual([part["pass"] for part in result["passes"]], [2])
        self.assertEqual(result["outcomes"][0]["pass"], 2)

    def test_pass_two_applies_only_after_the_original_precondition_is_restored(self):
        self.hold({READING: "The approved baseline.\n"})
        self.campaign.approve(self.target)
        self.hold({READING: "An intervening edit.\n"})
        first = self.campaign.deploy()
        self.assertEqual(first["remaining"], 1)
        self.hold({READING: "The approved baseline.\n"})
        result = self.campaign.deploy()
        self.assertEqual((self.target / READING).read_bytes(), self.staged[READING])
        self.assertEqual(result["deployment"]["condition"], "matched")

    def test_unchanged_conflicts_never_become_success_on_repeated_invocation(self):
        self.conflicted()
        first = (self.target / READING).read_bytes()
        result = self.campaign.deploy()
        self.assertEqual(self.campaign.stage(), "deploying")
        self.assertEqual(result["remaining"], 1)
        self.assertEqual((self.target / READING).read_bytes(), first)
        self.assertEqual(result["passes"][0]["pass"], 2)

    def test_a_stop_before_pass_two_preserves_pending_work(self):
        self.campaign.approve(self.target)
        self.hold({READING: "The owner added this live text.\n"})

        def stop():
            return not self.campaign.tasks(kinds=("deploy",), states=("ready",))

        result = self.campaign.deploy(should_stop=stop)
        self.assertTrue(result["stopped"])
        self.assertEqual(result["remaining"], 1)
        self.assertEqual(self.campaign.stage(), "deploying")
        self.hold({READING: self.staged[READING]})
        self.assertEqual(self.campaign.deploy()["remaining"], 0)

    def test_unplanned_live_additions_prevent_false_completion(self):
        self.campaign.approve(self.target)
        extra = "references/live-notes.md"
        self.hold({extra: "The owner added this file.\n"})
        result = self.campaign.deploy()
        self.assertEqual(self.campaign.stage(), "deploying")
        self.assertEqual(result["deployment"]["condition"], "differs")
        self.assertEqual([item["path"] for item in result["deployment"]["differences"]], [extra])
        self.assertEqual((self.target / extra).read_text(encoding="utf-8"), "The owner added this file.\n")
