"""Conformance review fixes, with scripted model answers: each fix kind a rejection gives is checked in the review task
and applied by the record step, the next round verifying the result, a split's new file losing the heading its
filename repeats, a top fix taking the heading below a title the engine removed or below a first unit the engine
removes whole, two top fixes taking two stacked headings, and a folder fix applying with its item's other fixes and a
fix of a file in the area; an edit spanning two units, touching a link the engine rewrote or changing code, a heading
or a link destination, or overlapping an earlier fix of its item, is refused in the review task and the item alone is
asked again with the reasons; an item whose fixes bring a proposal finding, or a verification finding, is reverted and
asked again with what became of its fixes, each reverted item with the finding on its own file; an accepted decision
over unchanged operations carries over though a link in its file changed; and the review rounds stop at four."""

KAIZEN_TEST_DECLARATIONS = {"lane": "core", "effect": "filesystem", "subjects": [
    "kaizen_components.reprose_engine.conformance.fixes",
    "kaizen_components.reprose_engine.conformance.pipeline",
    "kaizen_components.reprose_engine.conformance.review"]}

import unittest
from unittest import mock

from kaizen_components.reprose_engine.conformance import model_contract
from kaizen_components.reprose_engine.conformance.deployment import STAGED
from tests.reprose import conformance_fixture as fx

ENTRY = "---\nname: fixture\ndescription: Use when working with the fixture queue.\n---\n\nRead the guides.\n"
GUIDES = "references/guides"
READING, WRITING = f"{GUIDES}/reading-items.md", f"{GUIDES}/writing-items.md"
STEPS = "## Steps\n\nThe worker reads each item.\n\n## Limits\n\nThe worker stops at ten items.\n"
ADDING = "## Adding\n\nThe writer adds each item.\n\n## Order\n\nThe writer keeps the order.\n"
FILES = {"SKILL.md": ENTRY, READING: STEPS, WRITING: ADDING}
WHY = "The source page says this, and the file should say it the same way."
REJECTED = "The item does not match its source pages; the fixes given make it match them."
PROFILE, AREA = "profile", f"area:{GUIDES}"
PATH, OTHER = f"path:{READING}", f"path:{WRITING}"


def fix(kind, *, edit=None, target=None, before=None, after=None, path=None, summary=None, text=None):
    return {"kind": kind, "type": edit, "target": target, "before": before, "after": after, "path": path,
            "summary": summary, "text": text, "reason": WHY}


def deciding(rounds, retry=None):
    """A review answer: in each round of ``rounds``, the items it maps rejected with their fixes and every other item
    accepted; ``retry`` answers a call that carries refused fixes, by item ID, or accepts the items asked again."""

    def answer(request):
        wanted = rounds.get(request["round"], {})
        if request["refused"]:
            wanted = retry or {}
        return {"decisions": [{"id": item["id"], "reviewer": fx.REVIEWER,
                               "result": "rejected" if item["id"] in wanted else "accepted",
                               "evidence": REJECTED if item["id"] in wanted else fx.EVIDENCE,
                               "fixes": wanted.get(item["id"], [])} for item in request["items"]]}

    return answer


def remembering(build):
    """A review answer from the rounds ``build`` gives for the facts of the first request's items, by item ID, such as
    a file's unit references a split names."""

    seen = {}

    def answer(request):
        if not seen:
            seen.update({item["id"]: item["context"] for item in request["items"]})
        return deciding(build(seen))(request)

    return answer


def steps(outcomes):
    return [(item["kind"], item["subject"], item["outcome"]) for item in outcomes]


def ids(items):
    return [item["id"] for item in items]


class Drive(unittest.TestCase):
    def setUp(self):
        # One review batch a round: the provider tests cover how review items are batched.
        patch = mock.patch.object(model_contract, "REVIEW_ITEMS", 25)
        patch.start()
        self.addCleanup(patch.stop)

    def drive(self, review, files=None, decompose=None):
        caller = fx.Scripted(review=review, decompose=decompose)
        campaign = fx.Campaign(self, files or FILES)
        campaign.start()
        outcomes = campaign.drive(caller)
        self.assertTrue(all(item["outcome"] == "done" for item in outcomes), steps(outcomes))
        return campaign, caller, outcomes

    def staged(self, campaign, path):
        file = campaign.folder / STAGED / path
        return file.read_text(encoding="utf-8") if file.is_file() else None

    def outcomes(self, campaign, number):
        return {key: [entry["outcome"] for entry in value]
                for key, value in campaign.read(f"review/round-{number}/fixes.json")["items"].items()}


class FixKinds(Drive):
    def test_each_fix_kind_applies_and_the_next_round_verifies_it(self):
        split = f"{GUIDES}/limits.md"
        renamed = f"{GUIDES}/adding-items.md"
        review = remembering(lambda seen: {1: {
            PATH: [fix("edit", edit="content", before="reads each item", after="reads every item"),
                   fix("summary", summary="Open when reading items one by one."),
                   fix("split", target=seen[PATH]["units"][1]["ref"], path=split,
                       summary="Open when you need limits.")],
            OTHER: [fix("path", path=renamed), fix("top")],
            AREA: [fix("topic", text="Item guides"), fix("summary", summary="Open when you handle items.")],
            PROFILE: [fix("description", text="Use when reading or writing fixture queue items."),
                      fix("documentation_url", text="https://example.com/docs/queue")]}})
        campaign, caller, outcomes = self.drive(review)
        self.assertEqual(steps(outcomes)[-5:], [
            ("review", "round-1/batch-01", "done"), ("prepare", "round-1/review", "done"),
            ("review", "round-2/batch-01", "done"), ("prepare", "round-2/review", "done"), ("stage", "stage", "done")])
        self.assertEqual(self.outcomes(campaign, 1), {PROFILE: ["applied", "applied"], AREA: ["applied", "applied"],
                                                      PATH: ["applied"] * 3, OTHER: ["applied", "applied"]})
        self.assertEqual(self.staged(campaign, READING), "## Steps\n\nThe worker reads every item.\n")
        # The split's new file began with the heading its filename repeats, which the engine removes.
        self.assertEqual(self.staged(campaign, split), "The worker stops at ten items.\n")
        self.assertEqual(self.staged(campaign, renamed), "The writer adds each item.\n\n## Order\n\n"
                                                          "The writer keeps the order.\n")
        self.assertIsNone(self.staged(campaign, WRITING))
        proposal = campaign.read("proposal.json")
        outputs = {item["path"]: item for item in proposal["outputs"]}
        self.assertEqual((outputs[READING]["summary"], outputs[split]["summary"]),
                         ("Open when reading items one by one.", "Open when you need limits."))
        area = next(item for item in proposal["areas"] if item["path"] == GUIDES)
        self.assertEqual((area["topic"], area["summary"]), ("Item guides", "Open when you handle items."))
        self.assertEqual((proposal["profile"]["description"], proposal["profile"]["documentation_url"]),
                         ("Use when reading or writing fixture queue items.", "https://example.com/docs/queue"))
        self.assertEqual([item["evidence"] for item in proposal["repairs"]], [["x1-1"]])
        self.assertEqual(sorted(ids(caller.requests("review")[1]["items"])),
                         sorted([PROFILE, AREA, PATH, f"path:{renamed}", f"path:{split}"]))
        self.assertEqual(ids(campaign.read("review/round-2/carried.json")["items"]), ["retirement:SKILL.md"])
        recorded = campaign.read("review.json")
        self.assertEqual((recorded["round"], recorded["condition"]), (2, "verified"))

    def test_a_restore_and_a_placement_apply(self):
        def retiring(request):
            value = fx.place()(request)
            source = next(item for item in request["sources"] if item["path"] == READING)
            limits = source["units"][1]["id"]
            outputs = [dict(item, units=[uid for uid in item["units"] if uid != limits])
                       for item in value["outputs"] if item["path"] != WRITING]
            retirements = value["retirements"] + [
                {"target": limits, "kind": "content", "reason": "The limits repeat the queue's settings."},
                {"target": WRITING, "kind": "content", "reason": "The writer's page repeats the reader's."}]
            return dict(value, outputs=outputs, retirements=retirements)

        review = remembering(lambda seen: {1: {
            PATH: [fix("restore", target=seen[PATH]["retired"][0]["target"])],
            f"retirement:{WRITING}": [fix("place", path=f"{GUIDES}/adding.md", summary="Open when adding items.")]}})
        campaign, _caller, _outcomes = self.drive(review, decompose=retiring)
        self.assertEqual(self.staged(campaign, READING), STEPS)
        # The placed page's new file began with the heading its filename repeats, which the engine removes.
        self.assertEqual(self.staged(campaign, f"{GUIDES}/adding.md"), ADDING.removeprefix("## Adding\n\n"))
        self.assertEqual(campaign.read("review.json")["condition"], "verified")

    def test_a_retirement_of_a_whole_unit_of_a_file_applies(self):
        review = remembering(lambda seen: {1: {PATH: [fix("retire", target=seen[PATH]["units"][1]["ref"])]}})
        campaign, _caller, _outcomes = self.drive(review)
        self.assertEqual(self.staged(campaign, READING), "## Steps\n\nThe worker reads each item.\n")
        retired = campaign.read("proposal.json")["retirements"][-1]
        self.assertEqual((retired["kind"], retired["reason"]), ("content", WHY))
        self.assertEqual(campaign.read("review.json")["condition"], "verified")

    def test_a_top_fix_on_a_file_that_lost_its_title_removes_the_heading_below_it(self):
        files = {"SKILL.md": ENTRY, READING: "# Reading guide\n\n## Steps\n\nThe worker reads each item.\n",
                 WRITING: ADDING}
        campaign, _caller, _outcomes = self.drive(deciding({1: {PATH: [fix("top")]}}), files=files)
        self.assertEqual(self.outcomes(campaign, 1), {PATH: ["applied"]})
        self.assertEqual(self.staged(campaign, READING), "The worker reads each item.\n")
        self.assertEqual([(item["kind"], item["at"]) for item in campaign.read("proposal.json")["removals"]
                          if item["line"] in ("# Reading guide", "## Steps")], [("title", 0), ("title", 2)])
        self.assertEqual(campaign.read("review.json")["condition"], "verified")

    def test_a_top_fix_passes_a_first_unit_the_engine_removes_whole(self):
        crumb = "[Fixture](../../SKILL.md) > [Guides](../INDEX.md)"
        files = {"SKILL.md": ENTRY, READING: f"{crumb}\n\n## Overview\n\nThe worker reads each item.\n",
                 WRITING: ADDING}
        campaign, _caller, _outcomes = self.drive(deciding({1: {PATH: [fix("top")]}}), files=files)
        self.assertEqual(self.outcomes(campaign, 1), {PATH: ["applied"]})
        self.assertEqual(self.staged(campaign, READING), "The worker reads each item.\n")
        self.assertEqual([(item["kind"], item["at"]) for item in campaign.read("proposal.json")["removals"]
                          if item["line"] in (crumb, "## Overview")], [("breadcrumb", 0), ("title", 2)])
        self.assertEqual(campaign.read("review.json")["condition"], "verified")

    def test_two_top_fixes_take_two_stacked_headings(self):
        files = {"SKILL.md": ENTRY, READING: "## Queue reader\n\n### Overview\n\nThe worker reads each item.\n",
                 WRITING: ADDING}
        campaign, _caller, _outcomes = self.drive(deciding({1: {PATH: [fix("top"), fix("top")]}}), files=files)
        self.assertEqual(self.outcomes(campaign, 1), {PATH: ["applied", "applied"]})
        self.assertEqual(self.staged(campaign, READING), "The worker reads each item.\n")
        self.assertEqual(campaign.read("review.json")["condition"], "verified")

    def test_a_folder_fix_moves_the_area_and_its_files(self):
        campaign, _caller, _outcomes = self.drive(deciding({1: {AREA: [fix("folder", path="references/queue")]}}))
        self.assertEqual(self.staged(campaign, "references/queue/reading-items.md"), STEPS)
        self.assertIsNone(self.staged(campaign, READING))
        self.assertIn("references/queue", [item["path"] for item in campaign.read("proposal.json")["areas"]])
        self.assertEqual(campaign.read("review.json")["condition"], "verified")

    def test_a_folder_fix_its_items_other_fixes_and_a_fix_of_a_file_in_the_area_all_apply(self):
        moved = "references/queue"
        review = deciding({1: {AREA: [fix("folder", path=moved), fix("topic", text="Queue guides"),
                                      fix("summary", summary="Open when you handle queue items.")],
                               PATH: [fix("summary", summary="Open when reading items one by one.")]}})
        campaign, _caller, _outcomes = self.drive(review)
        self.assertEqual(self.outcomes(campaign, 1), {AREA: ["applied"] * 3, PATH: ["applied"]})
        proposal = campaign.read("proposal.json")
        area = next(item for item in proposal["areas"] if item["path"] == moved)
        self.assertEqual((area["topic"], area["summary"]), ("Queue guides", "Open when you handle queue items."))
        summaries = {item["path"]: item["summary"] for item in proposal["outputs"]}
        self.assertEqual(summaries[f"{moved}/reading-items.md"], "Open when reading items one by one.")
        self.assertEqual(campaign.read("review.json")["condition"], "verified")


class Refusals(Drive):
    def test_bad_edits_are_refused_in_the_review_task_and_the_item_alone_is_asked_again(self):
        page = ("## Steps\n\nThe worker reads each item, as [adding](writing-items.md) shows:\n\n```python\n"
                "item = queue.get()\n```\n\n## Limits\n\nSee [the guide](https://example.com/guide) for limits.\n")
        files = {"SKILL.md": ENTRY, READING: page, WRITING: ADDING}
        bad = [fix("edit", edit="content", before="```\n\n## Limits", after="```\n\n## Item limits"),
               fix("edit", edit="content", before="queue.get()", after="queue.get_nowait()"),
               fix("edit", edit="content", before="## Limits", after="## Item limits"),
               fix("edit", edit="content", before="(https://example.com/guide)", after="(https://example.com/x)"),
               fix("edit", edit="content", before="(adding.md)", after="(adding-items.md)")]
        moved = fx.place(moves={WRITING: f"{GUIDES}/adding.md"})
        campaign, caller, _outcomes = self.drive(deciding({1: {PATH: bad}}), files=files, decompose=moved)
        first, second = caller.requests("review")[:2]
        self.assertEqual(second["round"], 1)
        self.assertEqual(ids(second["items"]), [PATH])
        reasons = [item["reason"] for item in second["refused"]]
        self.assertEqual([item["fix"] for item in second["refused"]], bad)
        self.assertIn("spans two units", reasons[0])
        self.assertIn("content edit keeps to prose", reasons[1])
        self.assertIn("content edit keeps to prose", reasons[2])
        self.assertIn("content edit keeps to prose", reasons[3])
        self.assertIn("link destination the engine rewrote", reasons[4])
        artifact = campaign.read("review/round-1/batch-01.json")
        decided = {item["id"]: item for item in artifact["answer"]["decisions"]}
        self.assertEqual((decided[PATH]["result"], decided[PATH]["fixes"], artifact["refused"]), ("accepted", [], []))
        self.assertEqual(len(caller.requests("review")), 2)
        self.assertGreater(len(first["items"]), 1)
        self.assertEqual(campaign.read("review.json")["condition"], "verified")

    def test_a_fix_overlapping_an_earlier_fix_of_its_item_is_refused_in_the_review_task(self):
        first = fix("edit", edit="content", before="reads each item", after="reads every item")
        overlapping = fix("edit", edit="content", before="each item.", after="each entry.")
        campaign, caller, _outcomes = self.drive(deciding({1: {PATH: [first, overlapping]}}, retry={PATH: [first]}))
        second = caller.requests("review")[1]
        self.assertEqual((second["round"], ids(second["items"])), (1, [PATH]))
        self.assertEqual([item["fix"] for item in second["refused"]], [overlapping])
        self.assertIn("overlap", second["refused"][0]["reason"])
        self.assertEqual(self.outcomes(campaign, 1), {PATH: ["applied"]})
        self.assertEqual(self.staged(campaign, READING), STEPS.replace("reads each item", "reads every item"))
        self.assertEqual(campaign.read("review.json")["condition"], "verified")

    def test_fixes_on_an_accepted_item_are_refused(self):
        def review(request):
            answer = deciding({})(request)
            if not request["refused"] and request["round"] == 1:
                for decision in answer["decisions"]:
                    if decision["id"] == PATH:
                        decision["fixes"] = [fix("summary", summary="Open when reading items.")]
            return answer

        campaign, caller, _outcomes = self.drive(review)
        self.assertIn("an accepted item takes no fixes", caller.requests("review")[1]["refused"][0]["reason"])
        self.assertEqual(campaign.read("review.json")["condition"], "verified")


class Reverts(Drive):
    def test_an_item_whose_fixes_bring_a_proposal_finding_is_reverted_and_asked_again(self):
        notes = f"{GUIDES}/notes.md"
        review = remembering(lambda seen: {1: {
            PATH: [fix("path", path=notes)],
            OTHER: [fix("split", target=seen[OTHER]["units"][1]["ref"], path=notes,
                        summary="Open when keeping the order.")]}})
        campaign, caller, _outcomes = self.drive(review)
        self.assertEqual(self.outcomes(campaign, 1), {PATH: ["applied"], OTHER: ["refused"]})
        refused = campaign.read("review/round-1/fixes.json")["items"][OTHER][0]
        self.assertTrue(refused["detail"].startswith("output_repeated"), refused["detail"])
        asked = {item["id"]: item for item in caller.requests("review")[1]["items"]}
        self.assertEqual(asked[OTHER]["previous"]["fixes"], campaign.read("review/round-1/fixes.json")["items"][OTHER])
        self.assertEqual(asked[OTHER]["previous"]["result"], "rejected")
        self.assertEqual(self.staged(campaign, notes), STEPS)
        self.assertEqual(self.staged(campaign, WRITING), ADDING)
        self.assertEqual(campaign.read("review.json")["condition"], "verified")

    def test_an_item_whose_fixes_bring_a_verification_finding_is_reverted(self):
        long_steps = "## Steps\n\n" + "".join(f"The worker reads item {number}.\n" for number in range(60)) + "\n"
        long_limits = "## Limits\n\n" + "".join(f"The worker stops at limit {number}.\n" for number in range(50))
        files = {"SKILL.md": ENTRY, READING: long_steps + long_limits, WRITING: ADDING}

        def retiring(request):
            value = fx.place()(request)
            source = next(item for item in request["sources"] if item["path"] == READING)
            limits = source["units"][1]["id"]
            outputs = [dict(item, units=[uid for uid in item["units"] if uid != limits]) for item in value["outputs"]]
            return dict(value, outputs=outputs, retirements=value["retirements"] + [
                {"target": limits, "kind": "content", "reason": "The limits repeat the queue's settings."}])

        review = remembering(lambda seen: {1: {PATH: [fix("restore", target=seen[PATH]["retired"][0]["target"])],
                                               OTHER: [fix("summary", summary="Open when adding items.")]}})
        campaign, _caller, _outcomes = self.drive(review, files=files, decompose=retiring)
        outcomes = campaign.read("review/round-1/fixes.json")["items"]
        self.assertEqual({key: [entry["outcome"] for entry in value] for key, value in outcomes.items()},
                         {PATH: ["refused"], OTHER: ["applied"]})
        self.assertTrue(outcomes[PATH][0]["detail"].startswith(f"line_limit {READING}"), outcomes[PATH][0]["detail"])
        self.assertEqual(self.staged(campaign, READING), long_steps.rstrip("\n") + "\n")
        summaries = {item["path"]: item["summary"] for item in campaign.read("proposal.json")["outputs"]}
        self.assertEqual(summaries[WRITING], "Open when adding items.")

    def test_items_reverted_for_verification_findings_each_carry_the_finding_on_their_own_file(self):
        def page(*names):
            return "\n".join(f"## {name}\n\n" + "".join(f"The worker keeps {name.lower()} {number}.\n"
                                                         for number in range(55)) for name in names)

        files = {"SKILL.md": ENTRY, READING: page("Steps", "Limits"), WRITING: page("Adding", "Order")}

        def retiring(request):
            value = fx.place()(request)
            gone = [source["units"][1]["id"] for source in request["sources"] if source["path"] in (READING, WRITING)]
            outputs = [dict(item, units=[uid for uid in item["units"] if uid not in gone]) for item in value["outputs"]]
            return dict(value, outputs=outputs, retirements=value["retirements"] + [
                {"target": uid, "kind": "content", "reason": "The section repeats the queue's settings."}
                for uid in gone])

        review = remembering(lambda seen: {1: {key: [fix("restore", target=seen[key]["retired"][0]["target"])]
                                               for key in (PATH, OTHER)}})
        campaign, _caller, _outcomes = self.drive(review, files=files, decompose=retiring)
        outcomes = campaign.read("review/round-1/fixes.json")["items"]
        self.assertEqual({key: [entry["outcome"] for entry in value] for key, value in outcomes.items()},
                         {PATH: ["refused"], OTHER: ["refused"]})
        self.assertTrue(outcomes[PATH][0]["detail"].startswith(f"line_limit {READING}"), outcomes[PATH][0]["detail"])
        self.assertTrue(outcomes[OTHER][0]["detail"].startswith(f"line_limit {WRITING}"), outcomes[OTHER][0]["detail"])
        self.assertEqual(campaign.read("review.json")["condition"], "verified")


class Carrying(Drive):
    def test_an_accepted_decision_carries_over_though_a_link_in_its_file_changed(self):
        page = "## Steps\n\nThe worker reads each item that [the writer](writing-items.md) adds.\n"
        files = {"SKILL.md": ENTRY, READING: page, WRITING: ADDING}
        renamed = f"{GUIDES}/adding.md"
        campaign, caller, _outcomes = self.drive(deciding({1: {OTHER: [fix("path", path=renamed)]}}), files=files)
        self.assertIn("(adding.md)", self.staged(campaign, READING) or "")
        second = caller.requests("review")[1]
        self.assertNotIn(PATH, ids(second["items"]))
        self.assertIn(PATH, ids(campaign.read("review/round-2/carried.json")["items"]))
        self.assertEqual(campaign.read("review.json")["condition"], "verified")


class Limit(Drive):
    def test_the_review_rounds_stop_at_four(self):
        def review(request):
            summary = f"Open when reading items, round {request['round']}."
            return deciding({request["round"]: {PATH: [fix("summary", summary=summary)]}})(request)

        campaign, caller, outcomes = self.drive(review)
        rounds = [item["subject"] for item in outcomes if item["kind"] == "review"]
        self.assertEqual(rounds, [f"round-{number}/batch-01" for number in range(1, 5)])
        self.assertEqual(steps(outcomes)[-1], ("stage", "stage", "done"))
        self.assertEqual(len(caller.requests("review")), 4)
        recorded = campaign.read("review.json")
        self.assertEqual((recorded["round"], recorded["condition"]), (4, "review_required"))
        self.assertEqual([item["id"] for item in recorded["decisions"] if item["result"] == "rejected"], [PATH])
        self.assertEqual(self.outcomes(campaign, 3), {PATH: ["applied"]})
        self.assertFalse((campaign.folder / "review" / "round-4" / "fixes.json").exists())


if __name__ == "__main__":
    unittest.main()
