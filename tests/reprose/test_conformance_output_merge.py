"""Fixed files keep their authority when a model repeats them, while conflicting placements remain errors."""

KAIZEN_TEST_DECLARATIONS = {"lane": "core", "effect": "filesystem", "subjects": [
    "kaizen_components.reprose_engine.conformance.assembly"]}

import unittest

from tests.reprose import conformance_fixture as fx
from tests.reprose.test_conformance_retirement_merge import FILES


class OutputMerge(unittest.TestCase):
    def drive(self, transform):
        campaign = fx.Campaign(self, {**FILES, "LICENSE": "Owner license bytes must remain exact.\n"})
        campaign.start()

        def answer(request):
            return transform(request, fx.place()(request))

        caller = fx.Scripted(decompose=answer)
        campaign.drive(caller)
        return campaign, caller

    def test_identical_fixed_units_keep_engine_authority_and_exact_bytes(self):
        def repeat(request, answer):
            answer["outputs"] += [{**item, "summary": "Open when reading a model-supplied summary."}
                                  for item in request["fixed"]["outputs"]]
            return answer

        campaign, caller = self.drive(repeat)
        self.assertEqual(len(caller.requests("decompose")), 1)
        self.assertEqual(campaign.read("review.json")["condition"], "verified")
        self.assertEqual((campaign.folder / "candidate/README.md").read_bytes(), FILES["README.md"].encode())
        self.assertEqual((campaign.folder / "candidate/LICENSE").read_bytes(),
                         b"Owner license bytes must remain exact.\n")
        fixed = [item for item in campaign.read("proposal.json")["outputs"]
                 if item["path"] in {"README.md", "LICENSE"}]
        self.assertEqual(len(fixed), 2)
        self.assertTrue(all(item["summary"] is None for item in fixed))

    def test_fixed_path_with_different_units_is_not_coalesced(self):
        def conflict(request, answer):
            fixed = request["fixed"]["outputs"][0]
            answer["outputs"].append({**fixed, "units": answer["outputs"][0]["units"]})
            return answer

        campaign, _caller = self.drive(conflict)
        result = campaign.read("verification.json")
        self.assertEqual(result["condition"], "structural_failure")
        self.assertIn("output_repeated", {item["code"] for item in result["findings"]})

    def test_repeated_model_owned_output_is_not_coalesced(self):
        def repeat(_request, answer):
            answer["outputs"].append(dict(answer["outputs"][0]))
            return answer

        campaign, _caller = self.drive(repeat)
        result = campaign.read("verification.json")
        self.assertEqual(result["condition"], "structural_failure")
        self.assertIn("output_repeated", {item["code"] for item in result["findings"]})


if __name__ == "__main__":
    unittest.main()
