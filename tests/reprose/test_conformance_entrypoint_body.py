"""Entrypoint body prose may move into references without conflicting with generated title removal."""

KAIZEN_TEST_DECLARATIONS = {"lane": "core", "effect": "filesystem", "subjects": [
    "kaizen_components.reprose_engine.conformance.proposal"]}

import copy
import unittest

from kaizen_components.reprose_engine.conformance import proposal
from tests.reprose import conformance_fixture as fx

BODY = "Use queued operations when an item must survive a retry.\n"
OUTPUT = "references/guides/operating-queues.md"
FILES = {"SKILL.md": "---\nname: fixture\ndescription: Use when working with queues.\n---\n\n# Operations\n\n" + BODY,
         "README.md": "## Sources and license\n\nAGPL-3.0. [Source](https://example.com/docs).\n",
         "references/guides/reading-items.md": "The worker reads each item before release.\n"}


class EntrypointBody(unittest.TestCase):
    def prepared(self):
        def place(request):
            value = fx.place()(request)
            entry = next(source for source in request["sources"] if source["path"] == "SKILL.md")
            body = [unit["id"] for unit in entry["units"] if unit["kind"] != "front_matter"]
            value["retirements"] = [item for item in value["retirements"] if item["target"] not in body]
            value["outputs"].append({"path": OUTPUT, "units": body,
                                      "summary": "Open when deciding how to retain queued operations."})
            return value

        campaign = fx.Campaign(self, FILES)
        campaign.start()
        caller = fx.Scripted(decompose=place)
        campaign.drive(caller)
        return campaign, caller

    def test_entrypoint_prose_is_preserved_and_its_title_removal_reaches_review(self):
        campaign, caller = self.prepared()
        self.assertEqual(campaign.read("review.json")["condition"], "verified")
        self.assertEqual(len(caller.requests("decompose")), 1)
        text = (campaign.folder / "candidate" / OUTPUT).read_text(encoding="utf-8")
        self.assertIn(BODY, text)
        self.assertNotIn("# Operations", text)
        self.assertEqual((campaign.folder / "candidate/README.md").read_text(encoding="utf-8"), FILES["README.md"])

    def test_frontmatter_and_readme_removals_stay_refused(self):
        campaign, _caller = self.prepared()
        inventory, held = campaign.read("inventory.json"), campaign.read("proposal.json")
        for path in ("SKILL.md", "README.md"):
            with self.subTest(path=path):
                source = next(item for item in inventory["sources"] if item["path"] == path)
                unit = source["units"][0]
                value = copy.deepcopy({key: held[key] for key in ("round", *proposal.OPERATIONS, "profile")})
                value["removals"].append({"unit": unit["id"], "line": FILES[path].splitlines()[0], "kind": "title",
                                          "reason": "Fixture forbidden removal.", "at": 0})
                _proposal, findings = proposal.validate(inventory, value, {})
                self.assertIn("removal_unit", {item["code"] for item in findings})


if __name__ == "__main__":
    unittest.main()
