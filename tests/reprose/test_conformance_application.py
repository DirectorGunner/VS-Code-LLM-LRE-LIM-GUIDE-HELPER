"""Conformance application: the owner's approval of a reviewed candidate for one target root, and the deployment it
creates. Approval needs the campaign at review, its candidate staged intact, the owner's words or a demonstration
mark, and a target that touches no campaign's files and holds no path differing from a candidate path only by case;
it plans one deploy task per file to create, edit or retire. Deploying writes and retires those files and completes
the campaign, skips and reports a file whose live bytes changed since approval while the others deploy, refuses when
an approved artifact changed, trusts the approved artifacts after an engine change, and continues where a stopped or
failed run left off when it runs again."""

KAIZEN_TEST_DECLARATIONS = {"lane": "core", "effect": "filesystem", "subjects": [
    "kaizen_components.reprose_engine.conformance.apply",
    "kaizen_components.reprose_engine.conformance.deployment",
    "kaizen_components.reprose_engine.conformance.source_guard",
    "kaizen_components.reprose_engine.conformance.tasks"]}

import hashlib
import unittest
from unittest import mock

from kaizen_components.reprose_engine.conformance import apply, deployment, identity
from kaizen_components.reprose_engine.conformance.contracts import Failure, checked, load_json, seal
from kaizen_components.reprose_engine.conformance.paths import write_json
from tests.reprose import conformance_fixture as fx

ENTRY = "---\nname: fixture\ndescription: Use when working with the fixture queue.\n---\n\nRead the guides.\n"
READING, WRITING = "references/guides/reading-items.md", "references/guides/writing-items.md"
FILES = {"SKILL.md": ENTRY, READING: "The worker reads each item.\n", WRITING: "The writer adds each item.\n"}
SEALED = ("schema_version", "kind", "implementation", "digest")


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


class Application(unittest.TestCase):
    def setUp(self):
        self.campaign = fx.Campaign(self, FILES)
        self.campaign.start()
        self.campaign.drive(fx.Scripted())
        self.assertEqual((self.campaign.stage(), self.campaign.read("review.json")["condition"]),
                         ("review", "verified"))
        self.candidate = self.campaign.read("candidate.json")
        self.staged = {record["path"]: (self.campaign.folder / deployment.STAGED / record["path"]).read_bytes()
                       for record in self.candidate["outputs"]}
        self.target = self.campaign.base / "target"

    def hold(self, files):
        """Write each file into the target root."""

        fx.write(self.target, files)

    def tree(self):
        """The target root's files and their bytes."""

        return {path.relative_to(self.target).as_posix(): path.read_bytes()
                for path in sorted(self.target.rglob("*")) if path.is_file()}

    def deploy_tasks(self):
        return [(row.subject, row.state) for row in self.campaign.tasks(kinds=("deploy",))]


class Deploying(Application):
    def test_an_approved_candidate_deploys_every_file_and_completes_the_campaign(self):
        self.hold({READING: "An older text.\n", WRITING: self.staged[WRITING], "references/old/notes.md": "Old.\n"})
        approved = self.campaign.approve(self.target)
        self.assertEqual((approved["approval"]["by"], approved["approval"]["words"]), ("demonstration", None))
        self.assertEqual(approved["tasks"], {"create": len(self.staged) - 2, "edit": 1, "retire": 1})
        self.assertEqual(self.campaign.stage(), "deploying")
        plan = checked(load_json(self.campaign.folder / deployment.PLAN), "deploy_plan")
        self.assertEqual([item["action"] for item in plan["tasks"]][-1], "retire")
        self.assertEqual([item["path"] for item in plan["tasks"][:-1]], sorted(set(self.staged) - {WRITING}))
        result = self.campaign.deploy()
        self.assertEqual([(item["path"], item["action"], item["outcome"]) for item in result["outcomes"]],
                         [(item["path"], item["action"], "retired" if item["action"] == "retire" else "written")
                          for item in plan["tasks"]])
        self.assertEqual((result["remaining"], result["error"], result["stopped"]), (0, None, False))
        self.assertEqual({key: result["deployment"][key] for key in ("condition", "skipped", "differences")},
                         {"condition": "matched", "skipped": [], "differences": []})
        self.assertEqual(self.tree(), self.staged)
        self.assertFalse((self.target / "references" / "old").exists())
        self.assertEqual(self.campaign.stage(), "complete")
        saved = checked(load_json(self.campaign.folder / deployment.DEPLOYMENT), "deployment")
        self.assertEqual((saved["plan_digest"], saved["condition"]), (plan["digest"], "matched"))

    def test_a_file_whose_live_bytes_changed_since_approval_is_skipped_and_reported(self):
        self.hold({"references/old/notes.md": "Old.\n"})
        self.campaign.approve(self.target)
        self.hold({READING: "The owner wrote this meanwhile.\n", "references/old/notes.md": "Changed too.\n"})
        result = self.campaign.deploy()
        skipped = [(item["path"], item["action"], item["found"]) for item in result["outcomes"]
                   if item["outcome"] == "skipped" and item["pass"] == 1]
        self.assertEqual(skipped, [(READING, "create", sha(b"The owner wrote this meanwhile.\n")),
                                   ("references/old/notes.md", "retire", sha(b"Changed too.\n"))])
        self.assertEqual({key: result["deployment"][key] for key in ("condition", "skipped", "differences")},
                         {"condition": "skipped", "skipped": [READING, "references/old/notes.md"], "differences": []})
        tree = self.tree()
        self.assertEqual((tree[READING], tree["references/old/notes.md"]),
                         (b"The owner wrote this meanwhile.\n", b"Changed too.\n"))
        self.assertEqual({path: raw for path, raw in tree.items() if path in self.staged and path != READING},
                         {path: raw for path, raw in self.staged.items() if path != READING})
        states = dict(self.deploy_tasks())
        self.assertEqual((states[READING], states["references/old/notes.md"]), ("skipped", "skipped"))
        self.assertEqual(self.campaign.stage(), "deploying")
        self.assertEqual(result["remaining"], 2)
        self.assertEqual([part["pass"] for part in result["passes"]], [1, 2])


class Approval(Application):
    def refused(self, code, **options):
        with self.assertRaises(Failure) as caught:
            deployment.approve(self.campaign.campaign_id, options.pop("target", self.target),
                               path=self.campaign.database, **options)
        self.assertEqual(caught.exception.code, code)

    def test_an_approval_needs_the_owners_words_or_a_demonstration_mark(self):
        self.refused("approval_words")
        self.refused("approval_words", words="  ")
        self.refused("approval_words", words="x" * 1001)
        self.refused("approval_words", words="Deploy it.", demonstration=True)
        self.refused("approval", demonstration="yes")
        approved = deployment.approve(self.campaign.campaign_id, self.target, words="Deploy it.",
                                      path=self.campaign.database)
        self.assertEqual((approved["approval"]["by"], approved["approval"]["words"]), ("owner", "Deploy it."))
        self.refused("stage", demonstration=True)

    def test_a_target_touching_a_campaigns_files_or_a_case_clash_is_refused(self):
        self.refused("target_protected", target=self.campaign.source / "deployed", demonstration=True)
        self.refused("target_protected", target=self.campaign.base, demonstration=True)
        self.hold({READING.replace("reading", "Reading"): "Another case.\n"})
        self.refused("target_case", demonstration=True)
        (self.campaign.folder / deployment.STAGED / WRITING).write_bytes(b"Changed after staging.\n")
        self.refused("staged_changed", target=self.campaign.base / "elsewhere", demonstration=True)
        self.assertEqual((self.campaign.stage(), self.deploy_tasks()), ("review", []))


class Changes(Application):
    def test_an_artifact_changed_after_approval_refuses_the_deployment(self):
        self.campaign.approve(self.target)
        folder = self.campaign.folder
        # A plan pointed at another target binds the same candidate and review, so only its digest refuses it.
        elsewhere = load_json(folder / deployment.PLAN)["target"] + "-elsewhere"
        for name, kind, change, code in (
                ("candidate.json", "candidate", {"required_reviews": []}, "changed_after_approval"),
                ("review.json", "review", {"decisions": []}, "changed_after_approval"),
                (deployment.PLAN, "deploy_plan", {"tasks": []}, "changed_after_approval"),
                (deployment.PLAN, "deploy_plan", {"target": elsewhere}, "changed_after_approval"),
                ("candidate.json", "candidate", None, "artifact_digest")):
            with self.subTest(name=name, code=code):
                original = (folder / name).read_bytes()
                value = load_json(folder / name)
                if change is None:
                    value["required_reviews"] = []
                    write_json(folder / name, value)
                else:
                    write_json(folder / name, seal(kind, **{key: item for key, item in {**value, **change}.items()
                                                            if key not in SEALED}))
                with self.assertRaises(Failure) as caught:
                    self.campaign.deploy()
                self.assertEqual(caught.exception.code, code)
                (folder / name).write_bytes(original)
        (folder / deployment.STAGED / WRITING).write_bytes(b"Changed after approval.\n")
        with self.assertRaises(Failure) as caught:
            self.campaign.deploy()
        self.assertEqual(caught.exception.code, "staged_changed")
        self.assertEqual([path for path in self.campaign.base.iterdir() if path.name.startswith("target")], [])
        self.assertEqual(self.campaign.stage(), "deploying")

    def test_a_stopped_or_failed_run_continues_when_run_again(self):
        self.campaign.approve(self.target)
        plan = [item["path"] for item in load_json(self.campaign.folder / deployment.PLAN)["tasks"]]
        asked = []
        result = self.campaign.deploy(should_stop=lambda: len(asked) > 0 or asked.append(True))
        self.assertEqual(([item["path"] for item in result["outcomes"]], result["stopped"], result["deployment"]),
                         (plan[:1], True, None))
        with mock.patch.object(apply, "apply", side_effect=OSError("the disk refused")):
            result = self.campaign.deploy()
        self.assertEqual((result["outcomes"], result["error"]["path"], result["deployment"]), ([], plan[1], None))
        self.assertEqual(self.deploy_tasks()[1], (plan[1], "ready"))
        self.hold({plan[1]: self.staged[plan[1]]})
        with mock.patch.object(identity, "current", return_value="0" * 64):
            result = self.campaign.deploy()
        self.assertEqual([(item["path"], item["outcome"], item["found"]) for item in result["outcomes"][:1]],
                         [(plan[1], "written", sha(self.staged[plan[1]]))])
        self.assertEqual((result["remaining"], result["deployment"]["condition"]), (0, "matched"))
        self.assertEqual(self.tree(), self.staged)
        self.assertEqual(self.campaign.stage(), "complete")


if __name__ == "__main__":
    unittest.main()
