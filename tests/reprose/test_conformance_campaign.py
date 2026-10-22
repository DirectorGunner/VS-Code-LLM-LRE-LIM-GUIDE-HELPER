"""Conformance campaign: conformance as part of every campaign. The transaction that finishes or skips a campaign's
last author task queues its audit and moves it to conforming. Each step's tasks are queued by the transaction that
finishes the step before them, so the steps run in order whichever controller claims them, and a controller's workers
with a model caller run them through the scheduler while a step is held elsewhere, while a controller without one
leaves them. A conformance start skips the author tasks no worker holds, a held one finishes first and queues the
audit, and the campaign conforms the authored bytes of the files authored and the source bytes of the rest. The
service keeps evidence while conformance can cite it, shows the candidate and previews a deployment, and the engine's
campaign command starts conformance, shows its status, approves with the owner's words and deploys."""

KAIZEN_TEST_DECLARATIONS = {"lane": "core", "effect": "filesystem", "subjects": [
    "kaizen_components.reprose_engine.campaign.campaign_commands",
    "kaizen_components.reprose_engine.conformance.service",
    "kaizen_components.reprose_engine.coordination.scheduler_run",
    "kaizen_components.reprose_engine.database.tasks"]}

import hashlib
import io
import json
import sys
import threading
import unittest
from contextlib import redirect_stderr, redirect_stdout
from typing import Any
from unittest import mock

from kaizen_components.reprose_engine.campaign import campaign_commands
from kaizen_components.reprose_engine.campaign.configuration import EXIT_ERROR, EXIT_INCOMPLETE, EXIT_USAGE
from kaizen_components.reprose_engine.conformance import apply, deployment, model_contract, pipeline, service
from kaizen_components.reprose_engine.conformance.contracts import Failure
from kaizen_components.reprose_engine.coordination import scheduler as scheduling
from kaizen_components.reprose_engine.coordination.scheduler_settings import SchedulerSettings
from kaizen_components.reprose_engine.database import records, tasks
from tests.reprose import conformance_fixture as fx

ENTRY = "---\nname: fixture\ndescription: Use when working with the fixture queue.\n---\n\nRead the guides.\n"
READING, WRITING = "references/guides/reading-items.md", "references/guides/writing-items.md"
FILES = {"SKILL.md": ENTRY, READING: "The worker reads each item.\n", WRITING: "The writer adds each item.\n"}
REWRITE = "Each item is read by the worker.\n"
STEPS = [("audit", "audit"), ("prepare", "round-1/repairs"), ("decompose", "round-1/batch-01"),
         ("prepare", "round-1"), ("review", "round-1/batch-01"), ("prepare", "round-1/review"), ("stage", "stage")]


def subject(rel):
    return f"{fx.SKILL}/{rel}"


def staged(campaign, rel):
    return (campaign.folder / deployment.STAGED / rel).read_text(encoding="utf-8")


def events(campaign, kinds=None):
    """The campaign's events, oldest first."""

    return list(reversed(records.recent_events(campaign.campaign_id, kinds=kinds, limit=200, path=campaign.database)))


def step_event(event):
    """A steps-queued event as its kind and the tasks it queued, and a task-done event as its kind, its holder and
    the one task it finished, each task as [kind, subject]."""

    detail = event["detail"]
    if event["kind"] == "steps-queued":
        return event["kind"], None, detail["tasks"]
    return event["kind"], detail["holder"], [[detail["kind"], detail["subject"]]]


class Idle:
    """A runner client that is ready at once and is never sent a file, since every author task is finished."""

    failure = None

    def __init__(self, *arguments, **options):
        self.cleanup_proven = False

    def wait_ready(self, timeout):
        return frozenset()

    def call_activity(self):
        return {"active_calls": 0, "active_workers": 0}

    def close(self):
        self.cleanup_proven = True


class Authoring(unittest.TestCase):
    def test_the_transaction_finishing_the_last_author_task_queues_the_audit(self):
        campaign = fx.Campaign(self, FILES, authored={READING: REWRITE, "SKILL.md": ENTRY})
        self.assertEqual(([task.kind for task in campaign.tasks()], campaign.stage()), (["author"] * 3, "authoring"))
        last = campaign.author(WRITING, FILES[WRITING])
        self.assertEqual([(task.kind, task.state) for task in campaign.tasks(kinds=("audit",))], [("audit", "ready")])
        self.assertEqual(campaign.stage(), "conforming")
        found = events(campaign)
        done = next(index for index, event in enumerate(found) if event["task_id"] == last.task_id)
        self.assertEqual([(event["kind"], event["detail"]) for event in found[done + 1:]],
                         [("stage-changed", {"previous_stage": "authoring", "stage": "conforming"}),
                          ("steps-queued", {"tasks": [["audit", "audit"]]})])
        self.assertEqual([event["event_id"] for event in found[done:]],
                         list(range(found[done]["event_id"], found[done]["event_id"] + 3)))
        campaign.drive(fx.Scripted())
        self.assertEqual((staged(campaign, READING), staged(campaign, WRITING)), (REWRITE, FILES[WRITING]))

    def test_skipping_the_last_author_task_queues_the_audit_too(self):
        campaign = fx.Campaign(self, FILES, authored={READING: REWRITE, "SKILL.md": ENTRY})
        tasks.skip_subject(campaign.campaign_id, subject(WRITING), reason="the owner kept its source",
                           path=campaign.database)
        self.assertEqual(([task.state for task in campaign.tasks(kinds=("audit",))], campaign.stage()),
                         (["ready"], "conforming"))


class Starting(unittest.TestCase):
    def test_a_start_skips_every_author_task_and_conforms_the_source_bytes(self):
        campaign = fx.Campaign(self, FILES)
        self.assertEqual(campaign.start(), {"campaign_id": campaign.campaign_id, "skipped": 3, "claimed": 0,
                                            "audit": True, "stage": "conforming"})
        self.assertEqual({task.state for task in campaign.tasks(kinds=("author",))}, {"skipped"})
        self.assertEqual(campaign.start(), {"campaign_id": campaign.campaign_id, "skipped": 0, "claimed": 0,
                                            "audit": True, "stage": "conforming"})
        self.assertEqual(len(campaign.tasks(kinds=("audit",))), 1)
        campaign.drive(fx.Scripted())
        self.assertEqual(campaign.stage(), "review")
        self.assertEqual((staged(campaign, READING), staged(campaign, WRITING)), (FILES[READING], FILES[WRITING]))
        with self.assertRaises(Failure) as caught:
            service.start("202610150000_unknown_campaign", path=campaign.database)
        self.assertEqual(caught.exception.code, "campaign")

    def test_a_held_author_task_finishes_first_and_its_finish_queues_the_audit(self):
        campaign = fx.Campaign(self, FILES)
        holder = tasks.holder_for("fixture-a", 0)
        held = tasks.claim(campaign.campaign_id, holder, lease_seconds=fx.LEASE, path=campaign.database)
        assert held is not None
        self.assertEqual(held.subject, subject(READING))
        self.assertEqual(campaign.start(), {"campaign_id": campaign.campaign_id, "skipped": 2, "claimed": 1,
                                            "audit": False, "stage": "authoring"})
        self.assertIsNone(tasks.claim(campaign.campaign_id, tasks.holder_for("fixture-b", 0), lease_seconds=fx.LEASE,
                                      kinds=pipeline.STEP_KINDS, path=campaign.database))
        raw = REWRITE.encode("utf-8")
        record = {"rel": held.subject, "state": "completed", "working_path": f"working/{READING}",
                  "rendered_sha256": hashlib.sha256(raw).hexdigest(), "rendered_bytes": len(raw)}
        tasks.finish(held.task_id, holder, record, output=(campaign.pair.work_folder / "working" / READING, raw),
                     path=campaign.database)
        self.assertEqual(([task.state for task in campaign.tasks(kinds=("audit",))], campaign.stage()),
                         (["ready"], "conforming"))
        campaign.drive(fx.Scripted())
        self.assertEqual((staged(campaign, READING), staged(campaign, WRITING)), (REWRITE, FILES[WRITING]))


class Steps(unittest.TestCase):
    def setUp(self):
        # One review batch a round keeps the step lists and claim counts fixed; the provider tests cover batching.
        patch = mock.patch.object(model_contract, "REVIEW_ITEMS", 25)
        patch.start()
        self.addCleanup(patch.stop)

    def test_each_steps_tasks_are_queued_when_the_step_before_finishes_across_two_controllers(self):
        campaign = fx.Campaign(self, FILES)
        campaign.author_all()
        controllers = ("fixture-a", "fixture-b")
        outcomes = campaign.drive(fx.Scripted(), controllers=controllers)
        holders = [tasks.holder_for(name, 0) for name in controllers]
        self.assertEqual([(item["holder"], item["kind"], item["subject"], item["outcome"]) for item in outcomes],
                         [(holders[index % 2], kind, name, "done") for index, (kind, name) in enumerate(STEPS)])
        steps = [event for event in events(campaign, kinds=("task-done", "steps-queued"))
                 if event["kind"] == "steps-queued" or event["detail"]["kind"] != "author"]
        expected = []
        for index, (kind, name) in enumerate(STEPS):
            expected += [("steps-queued", None, [[kind, name]]), ("task-done", holders[index % 2], [[kind, name]])]
        self.assertEqual([step_event(event) for event in steps], expected)
        self.assertEqual(campaign.stage(), "review")

    def scheduler(self, campaign, caller_factory):
        """The scheduler of controller fixture-b with one worker, its runner client an idle one."""

        client_factory: Any = Idle
        return scheduling.ReproseScheduler(
            campaign.pair.work_folder, [sys.executable], controller_id="fixture-b",
            settings=SchedulerSettings(workers=1), client_factory=client_factory, database=campaign.database,
            caller_factory=caller_factory)

    def test_a_controllers_workers_run_the_steps_while_one_is_held_elsewhere(self):
        campaign = fx.Campaign(self, FILES)
        campaign.author_all()
        holder = tasks.holder_for("fixture-a", 0)
        audit = tasks.claim(campaign.campaign_id, holder, lease_seconds=fx.LEASE, kinds=pipeline.STEP_KINDS,
                            path=campaign.database)
        caller = fx.Scripted()
        worker = self.scheduler(campaign, lambda: caller)
        polled, seen = threading.Event(), []
        original = worker._scope_finished

        def watching(steps):
            finished = original(steps)
            seen.append((steps, finished))
            polled.set()
            return finished

        worker._scope_finished = watching
        result = {}
        thread = threading.Thread(target=lambda: result.update(worker.run()))
        with mock.patch.object(scheduling, "IDLE_POLL_SECONDS", 0.05):
            thread.start()
            self.addCleanup(thread.join, 60)
            self.addCleanup(worker.drain)
            self.assertTrue(polled.wait(30))
            self.assertEqual((seen[0], thread.is_alive()), ((True, False), True))
            self.assertEqual(pipeline.run(audit, holder, fx.Scripted(), path=campaign.database)["outcome"], "done")
            thread.join(60)
        self.assertFalse(thread.is_alive())
        self.assertEqual((result["stop_reason"], result["claimed"], result["completed"]), ("complete", 6, 6))
        self.assertEqual([(row["rel"], row["outcome"]) for row in result["results"]],
                         [(f"{kind}:{name}", "completed") for kind, name in STEPS[1:]])
        self.assertEqual([call["role"] for call in caller.calls], ["decompose", "review"])
        self.assertTrue(worker.cleanup_proven)
        done = [event["detail"] for event in events(campaign, ("task-done",)) if event["detail"]["kind"] != "author"]
        self.assertEqual([(item["kind"], item["holder"]) for item in done],
                         [("audit", holder)] + [(kind, tasks.holder_for("fixture-b", 0)) for kind, _ in STEPS[1:]])
        self.assertEqual(campaign.stage(), "review")

    def test_a_controller_without_a_model_caller_leaves_the_steps(self):
        campaign = fx.Campaign(self, FILES)
        campaign.author_all()
        result = self.scheduler(campaign, None).run()
        self.assertEqual((result["stop_reason"], result["claimed"]), ("complete", 0))
        self.assertEqual([task.state for task in campaign.tasks(kinds=("audit",))], ["ready"])


def page(url):
    if url.endswith("/missing"):
        raise OSError("the server refused")
    if url.endswith("/image"):
        return b"\x89PNG", "image/png", None
    return b"<html><body><h1>Queue</h1><p>The worker reads each item.</p></body></html>", "text/html", "utf-8"


class Service(unittest.TestCase):
    def refused(self, code, operation, *arguments, **options):
        with self.assertRaises(Failure) as caught:
            operation(*arguments, **options)
        self.assertEqual(caught.exception.code, code)

    def test_evidence_is_kept_once_while_conformance_can_cite_it(self):
        campaign = fx.Campaign(self, FILES)
        notes = campaign.base / "notes.html"
        notes.write_bytes(b"<html><body><h1>Queue</h1><script>skip()</script><p>The worker reads each item.</p>"
                          b"</body></html>")
        first = service.import_evidence(campaign.campaign_id, notes, path=campaign.database)
        again = service.import_evidence(campaign.campaign_id, notes, path=campaign.database)
        self.assertEqual((first["added"], again["added"], again["item"]), (True, False, first["item"]))
        self.assertEqual((first["item"]["id"], first["item"]["media_type"]), ("e1", "text/html"))
        (campaign.base / "binary.txt").write_bytes(b"\xff\xfe\x00")
        self.refused("evidence_text", service.import_evidence, campaign.campaign_id, campaign.base / "binary.txt",
                     path=campaign.database)
        self.refused("evidence_url", service.capture_evidence, campaign.campaign_id, ["ftp://example.com/docs"],
                     path=campaign.database, fetch=page)
        urls = [f"{fx.URL}/{name}" for name in ("queue", "missing", "image")]
        captured = service.capture_evidence(campaign.campaign_id, urls, path=campaign.database, fetch=page)
        self.assertEqual([(item["added"], item["item"]["id"], item["item"]["url"]) for item in captured["items"]],
                         [(True, "e2", urls[0])])
        self.assertEqual([item["url"] for item in captured["failed"]], urls[1:])
        self.assertIn("the server refused", captured["failed"][0]["error"])
        self.assertIn("image/png", captured["failed"][1]["error"])
        self.assertEqual([item["excerpt"] for item in service.evidence(campaign.campaign_id)],
                         ["Queue\n\nThe worker reads each item.\n"] * 2)
        campaign.start()
        campaign.drive(fx.Scripted())
        self.refused("stage", service.import_evidence, campaign.campaign_id, notes, path=campaign.database)

    def test_the_candidate_and_a_preview_show_what_an_approval_would_deploy(self):
        # A heading whose words are the filename's words leaves through the engine's title removal; the answer names
        # its output in titles too.
        title = "## Reading items\n\n" + FILES[READING]
        campaign = fx.Campaign(self, {**FILES, READING: title})
        campaign.start()
        self.refused("artifact_missing", service.outputs, campaign.campaign_id, path=campaign.database)
        campaign.drive(fx.Scripted(decompose=fx.place(titles=[READING])))
        status = service.status(campaign.campaign_id, path=campaign.database)
        self.assertEqual((status["stage"], status["round"], status["tasks"]["stage"]["done"]), ("review", 1, 1))
        outputs = {item["path"]: item for item in service.outputs(campaign.campaign_id,
                                                                 path=campaign.database)["outputs"]}
        self.assertEqual((outputs[READING]["changes"], outputs[READING]["sources"]), (["navigation"], [READING]))
        self.assertEqual((outputs["SKILL.md"]["role"], outputs["SKILL.md"]["sources"]), ("generated", []))
        shown = service.output(campaign.campaign_id, READING, path=campaign.database)
        self.assertEqual(shown["text"], FILES[READING])
        self.assertIn("-## Reading items\n", shown["diff"])
        self.refused("output", service.output, campaign.campaign_id, "references/guides/absent.md",
                     path=campaign.database)
        target = campaign.base / "target"
        fx.write(target, {WRITING: FILES[WRITING], "references/old/notes.md": "Old.\n"})
        preview = service.preview(campaign.campaign_id, target, path=campaign.database)
        self.assertEqual(preview["counts"], {"create": len(outputs) - 1, "edit": 0, "retire": 1})
        self.assertNotIn(WRITING, [item["path"] for item in preview["tasks"]])
        self.assertEqual((campaign.stage(), (campaign.folder / deployment.PLAN).exists()), ("review", False))


class Command(unittest.TestCase):
    def command(self, *arguments):
        """The campaign command's exit code, its stdout read as JSON when it wrote any, and its stderr."""

        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = campaign_commands.main(["--campaign", str(self.campaign.pair.work_folder), "conformance",
                                           *arguments])
        return code, json.loads(out.getvalue() or "null"), err.getvalue()

    def test_the_campaign_command_starts_shows_approves_and_deploys(self):
        self.campaign = fx.Campaign(self, FILES)
        code, started, _ = self.command("start")
        self.assertEqual((code, started["kind"], started["operation"], started["skipped"], started["stage"]),
                         (0, "reprose-campaign-conformance", "start", 3, "conforming"))
        code, shown, _ = self.command("status")
        self.assertEqual((code, shown["tasks"]["audit"]["ready"], shown["audit"]), (0, 1, None))
        target = str(self.campaign.base / "target")
        code, refused, error = self.command("approve", "--target", target, "--words", "Deploy it.")
        self.assertEqual((code, refused["kind"]), (EXIT_ERROR, "reprose-lean-error"))
        self.assertTrue(refused["error"].startswith("stage: "), refused["error"])
        self.assertTrue(error.startswith("reprose: stage: "), error)
        for arguments, diagnostic in ((("approve", "--target", target), "approve needs --target and --words"),
                                      (("deploy", "--words", "Deploy it."), "deploy does not take --words"),
                                      (("start", "--all"), "start does not take --all"),
                                      (("verify",), "unknown operation verify")):
            with self.subTest(arguments=arguments):
                code, output, error = self.command(*arguments)
                self.assertEqual((code, output), (EXIT_USAGE, None))
                self.assertIn("DENIED_CAMPAIGN_USAGE", error)
                self.assertIn(diagnostic, error)
        self.campaign.drive(fx.Scripted())
        code, approved, _ = self.command("approve", "--target", target, "--words", "Deploy the fixture.")
        self.assertEqual((code, approved["approval"]["by"], approved["approval"]["words"]),
                         (0, "owner", "Deploy the fixture."))
        total = sum(approved["tasks"].values())
        with mock.patch.object(apply, "apply", side_effect=OSError("the disk refused")):
            code, failed, _ = self.command("deploy")
        self.assertEqual((code, failed["outcomes"], failed["remaining"]), (EXIT_INCOMPLETE, [], total))
        code, one, _ = self.command("deploy")
        self.assertEqual((code, len(one["outcomes"]), one["remaining"], one["deployment"]), (0, 1, total - 1, None))
        code, rest, _ = self.command("deploy", "--all")
        self.assertEqual((code, len(rest["outcomes"]), rest["remaining"], rest["deployment"]["condition"]),
                         (0, total - 1, 0, "matched"))
        code, shown, _ = self.command("status")
        self.assertEqual((code, shown["stage"], shown["tasks"]["deploy"]["done"]), (0, "complete", total))


if __name__ == "__main__":
    unittest.main()
