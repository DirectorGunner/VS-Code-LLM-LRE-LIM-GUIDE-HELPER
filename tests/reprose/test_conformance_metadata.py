"""Generated metadata conforms to the owner policy while keeping ordinary metadata and README license bytes."""

KAIZEN_TEST_DECLARATIONS = {"lane": "core", "effect": "filesystem", "subjects": [
    "kaizen_components.reprose_engine.conformance.skill_profile"]}

import unittest
from unittest import mock

from kaizen_components.reprose_engine.conformance import model_contract, model_requests, review_rounds, skill_profile
from tests.reprose import conformance_fixture as fx

README = "## Sources and license\n\nAGPL-3.0. [Official source](https://example.com/docs).\n"
FILES = {"SKILL.md": "---\nname: fixture\ndescription: Use when reading queues.\n---\n\nRead the guide.\n",
         "README.md": README, "references/guides/reading-items.md": "Read each queued item before release.\n"}


class Metadata(unittest.TestCase):
    def test_profile_review_can_reject_metadata_using_original_entrypoint_and_readme(self):
        entry = FILES["SKILL.md"].replace("---\n\n", "metadata:\n  owner: source-team\n  covers: queues\n---\n\n")
        campaign = fx.Campaign(self, {**FILES, "SKILL.md": entry})
        campaign.start()

        def review(request):
            answer = fx.accept(request)
            sources = {page["path"]: page["text"] for page in request["sources"]}
            for decision in answer["decisions"]:
                if decision["id"] == "profile" and sources.get("SKILL.md") == entry:
                    decision.update(result="rejected",
                                    evidence="The proposed owner changes source-team to another team.")
            return answer

        caller = fx.Scripted(decompose=fx.place(profile={"metadata": [{"key": "owner", "value": "another-team"}]}),
                             review=review)
        campaign.drive(caller)
        requests = [r for r in caller.requests("review") if any(i["kind"] == "profile" for i in r["items"])]
        self.assertTrue(requests)
        for request in requests:
            pages = {page["path"]: page["text"] for page in request["sources"]}
            self.assertEqual(pages.get("SKILL.md"), entry)
            self.assertEqual(pages.get("README.md"), README)
            context = next(i["context"] for i in request["items"] if i["kind"] == "profile")
            self.assertEqual(context["values_kind"], "proposal")
            self.assertEqual(context["values"]["metadata"], {"owner": "another-team"})
            self.assertIn("covers", context["retired_metadata"])
        self.assertNotEqual(campaign.read("review.json")["condition"], "verified")

    def test_each_product_root_review_gets_its_original_sources_and_counts_their_bytes(self):
        files = dict(FILES)
        for root in ("sending", "receiving"):
            files[f"{root}/SKILL.md"] = FILES["SKILL.md"] + (root + " source context.\n") * 30
            files[f"{root}/README.md"] = README.replace("example.com/docs", f"example.com/{root}")
        campaign = fx.Campaign(self, files)
        inventory = campaign.inventory()
        roots = [{"path": root, "metadata": {"owner": "proposed-team"}} for root in ("sending", "receiving")]
        items = [{"id": f"root:{root['path']}", "kind": "root", "path": f"{root['path']}/SKILL.md",
                  "operations": []} for root in roots]
        candidate = {"outputs": [{"path": i["path"], "size": 20} for i in items]}
        facts = model_requests.contexts(inventory, {"profile": {"product_roots": roots}}, candidate,
                                        {i["path"]: b"Generated entrypoint.\n" for i in items}, items,
                                        {"retirements": []})
        for item in items:
            root = item["id"].split(":")[1]
            pages = model_requests.pages(inventory, [item], facts)
            held = {page["path"]: page["text"] for page in pages}
            self.assertEqual(held[f"{root}/SKILL.md"], files[f"{root}/SKILL.md"])
            self.assertEqual(held[f"{root}/README.md"], files[f"{root}/README.md"])
            self.assertEqual(held["README.md"], README)
            self.assertNotIn(("receiving" if root == "sending" else "sending") + "/SKILL.md", held)
            self.assertEqual(len(held), len(pages))
        with mock.patch.object(model_contract, "REVIEW_BYTES", 500):
            self.assertEqual(review_rounds.batches(inventory, candidate, items), [[i["id"]] for i in items])

    def test_rendered_metadata_omits_retired_keys_and_keeps_ordinary_values(self):
        campaign = fx.Campaign(self, FILES)
        campaign.start()
        metadata = [{"key": "covers", "value": "queues"}, {"key": "owner", "value": "team"}]
        caller = fx.Scripted(decompose=fx.place(profile={"metadata": metadata}))
        campaign.drive(caller)
        self.assertEqual(campaign.read("review.json")["condition"], "verified")
        text = (campaign.folder / "candidate/SKILL.md").read_text(encoding="utf-8")
        self.assertNotIn("  covers:", text)
        self.assertIn('  owner: "team"', text)
        self.assertEqual((campaign.folder / "candidate/README.md").read_text(encoding="utf-8"), README)
        self.assertIn("covers", caller.requests("decompose")[0]["profile"]["retired_metadata"])
        self.assertTrue(caller.requests("review"))
        contexts = [item["context"] for request in caller.requests("review") for item in request["items"]
                    if item["kind"] == "profile"]
        self.assertEqual(contexts[0]["values"]["metadata"], {"owner": "team"})
        self.assertIn("covers", contexts[0]["retired_metadata"])

    def test_emitted_frontmatter_with_a_retired_key_is_a_verification_failure(self):
        held = {"name": "fixture", "description": "Use when reading queues.",
                "metadata": {"last-updated": "2026-10-21", "covers": "queues", "owner": "team"}}
        findings = skill_profile._front_findings("SKILL.md", held, "fixture", False)
        self.assertTrue(any("retired metadata" in item["detail"] for item in findings))

    def test_collection_flag_and_other_metadata_survive_the_same_policy(self):
        for collection in (True, False):
            with self.subTest(collection=collection):
                text = "\n".join(skill_profile._front("fixture", "Use when reading queues.", {},
                                                     {"covers": "queues", "owner": "team"},
                                                     "2026-10-21", collection))
                self.assertNotIn("  covers:", text)
                self.assertIn('  owner: "team"', text)
                self.assertEqual('  skill-type: "collection"' in text, collection)


if __name__ == "__main__":
    unittest.main()
