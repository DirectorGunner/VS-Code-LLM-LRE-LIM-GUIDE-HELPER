"""Automatic retirements are idempotent while competing model operations remain visible errors."""

KAIZEN_TEST_DECLARATIONS = {"lane": "core", "effect": "filesystem", "subjects": [
    "kaizen_components.reprose_engine.conformance.assembly"]}

import unittest

from tests.reprose import conformance_fixture as fx

FILES = {"SKILL.md": "---\nname: fixture\ndescription: Use when reading queues.\n---\n\nRead the queue guide.\n",
         "README.md": "## Sources and license\n\nAGPL-3.0. [Source](https://example.com/docs).\n",
         "references/guides/reading-items.md": "A worker reads each item before releasing it.\n"}


class RetirementMerge(unittest.TestCase):
    def drive(self, transform):
        def answer(request):
            return transform(request, fx.place()(request))

        campaign = fx.Campaign(self, FILES)
        campaign.start()
        caller = fx.Scripted(decompose=answer)
        campaign.drive(caller)
        return campaign, caller

    def test_repeated_automatic_retirement_reaches_review_in_one_decomposition(self):
        def repeat(request, answer):
            answer["retirements"] += request["fixed"]["retirements"]
            return answer

        campaign, caller = self.drive(repeat)
        self.assertEqual(campaign.stage(), "review")
        self.assertEqual(len(caller.requests("decompose")), 1)
        self.assertEqual(campaign.read("review.json")["condition"], "verified")
        self.assertEqual((campaign.folder / "candidate/README.md").read_text(encoding="utf-8"), FILES["README.md"])

    def test_whole_entrypoint_retirement_keeps_only_the_model_owned_residual_units(self):
        def whole(request, answer):
            entry = next(source for source in request["sources"] if source["path"] == "SKILL.md")
            units = {unit["id"] for unit in entry["units"]}
            answer["retirements"] = [item for item in answer["retirements"] if item["target"] not in units]
            answer["retirements"].append({"target": "SKILL.md", "kind": "navigation",
                                           "reason": "The profile renders the entrypoint and router."})
            return answer

        campaign, caller = self.drive(whole)
        self.assertEqual(campaign.stage(), "review")
        self.assertEqual(len(caller.requests("decompose")), 1)
        self.assertEqual(campaign.read("review.json")["condition"], "verified")

    def test_two_model_retirements_of_the_same_content_are_still_rejected(self):
        def repeated_model(_request, answer):
            answer["retirements"].append(dict(answer["retirements"][0]))
            return answer

        campaign, _caller = self.drive(repeated_model)
        self.assertIn("retirement_repeated", {item["code"] for item in campaign.read("verification.json")["findings"]})
        self.assertEqual(campaign.read("verification.json")["condition"], "structural_failure")


if __name__ == "__main__":
    unittest.main()
