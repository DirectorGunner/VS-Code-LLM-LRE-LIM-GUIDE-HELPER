"""Conformance session: the monitor's runner of one campaign's conformance operations. Each operation runs with exactly
its arguments and one at a time. A cancel stops a deployment of every file between files and an evidence capture
between pages, and a cancel that arrives while nothing runs refuses the next operation until it is reset; closing
refuses every later operation. Status and the candidate's files show artifacts another conformance implementation
made as stale, and a preview or approval refuses them."""

KAIZEN_TEST_DECLARATIONS = {"lane": "core", "effect": "filesystem", "subjects": [
    "kaizen_components.reprose_engine.conformance.identity",
    "kaizen_components.reprose_engine.conformance.service",
    "kaizen_components.reprose_engine.conformance.session"]}

import threading
import unittest
from unittest import mock

from kaizen_components.reprose_engine.conformance import apply, identity, service
from kaizen_components.reprose_engine.conformance.contracts import Failure
from kaizen_components.reprose_engine.conformance.session import OPERATIONS, Session
from tests.reprose import conformance_fixture as fx

ENTRY = "---\nname: fixture\ndescription: Use when working with the fixture queue.\n---\n\nRead the guides.\n"
READING, WRITING = "references/guides/reading-items.md", "references/guides/writing-items.md"
FILES = {"SKILL.md": ENTRY, READING: "The worker reads each item.\n", WRITING: "The writer adds each item.\n"}
PAGES = [f"https://example.com/docs/{name}" for name in ("queue", "items", "limits")]


def page(url):
    return f"<html><body><h1>{url}</h1><p>The worker reads each item.</p></body></html>".encode(), "text/html", "utf-8"


class Runner(unittest.TestCase):
    def campaign(self, reviewed=True, fetch=page):
        """A campaign over the fixture files, driven to review when ``reviewed``, and a session over it."""

        campaign = fx.Campaign(self, FILES)
        campaign.start()
        if reviewed:
            campaign.drive(fx.Scripted())
        session = Session(campaign.campaign_id, path=campaign.database, fetch=fetch)
        self.addCleanup(session.close)
        return campaign, session

    def refused(self, code, session, operation, **arguments):
        with self.assertRaises(Failure) as caught:
            session.run(operation, **arguments)
        self.assertEqual(caught.exception.code, code)


class Operations(Runner):
    def test_each_operation_runs_with_exactly_its_arguments(self):
        campaign, session = self.campaign()
        self.refused("operation", session, "verify")
        self.refused("contract", session, "status", rel=READING)
        self.refused("contract", session, "output")
        self.refused("contract", session, "approve", target=str(campaign.base / "target"))
        status = session.run("status")
        self.assertEqual((status["stage"], status["verification"]["condition"], status["review"]["condition"]),
                         ("review", "review_required", "verified"))
        self.assertEqual(status["tasks"]["audit"]["done"], 1)
        self.assertIn(READING, [item["path"] for item in session.run("outputs")["outputs"]])
        shown = session.run("output", rel=READING)
        self.assertEqual((shown["text"], shown["diff"], shown["findings"]), (FILES[READING], "", []))
        target = campaign.base / "target"
        preview = session.run("preview", target=target)
        self.assertEqual(preview["counts"], {"create": len(preview["tasks"]), "edit": 0, "retire": 0})
        approved = session.run("approve", target=target, words="Deploy the fixture.")
        self.assertEqual((approved["approval"]["by"], campaign.stage()), ("owner", "deploying"))
        self.assertEqual(len(session.run("deploy")["outcomes"]), 1)
        result = session.run("deploy_all")
        self.assertEqual((len(result["outcomes"]), result["deployment"]["condition"]),
                         (len(preview["tasks"]) - 1, "matched"))
        self.assertEqual(session.run("status")["deployment"], {"condition": "matched", "skipped": 0,
                                                               "differences": 0})
        self.assertEqual(set(OPERATIONS), {"start", "status", "outputs", "output", "evidence", "import_evidence",
                                           "capture_evidence", "preview", "approve", "deploy", "deploy_all"})

    def test_one_operation_runs_at_a_time(self):
        entered, release = threading.Event(), threading.Event()

        def waiting(url):
            entered.set()
            release.wait(30)
            return page(url)

        _campaign, session = self.campaign(reviewed=False, fetch=waiting)
        worker = threading.Thread(target=session.run, args=("capture_evidence",), kwargs={"urls": PAGES[:1]})
        worker.start()
        self.assertTrue(entered.wait(30))
        self.assertTrue(session.busy)
        self.refused("session_busy", session, "status")
        with self.assertRaises(Failure) as caught:
            session.reset_cancel()
        self.assertEqual(caught.exception.code, "session_busy")
        release.set()
        worker.join(30)
        self.assertFalse(session.busy)
        self.assertEqual(len(session.run("evidence")["items"]), 1)


class Cancelling(Runner):
    def test_a_cancel_stops_a_deployment_of_every_file_between_files(self):
        campaign, session = self.campaign()
        session.run("approve", target=campaign.base / "target", words="Deploy the fixture.")
        original = apply.apply

        def cancelling(*arguments):
            session.cancel()
            return original(*arguments)

        with mock.patch.object(apply, "apply", side_effect=cancelling):
            result = session.run("deploy_all")
        self.assertEqual((len(result["outcomes"]), result["stopped"], result["deployment"]), (1, True, None))
        self.assertGreater(result["remaining"], 0)
        self.refused("cancelled", session, "status")
        session.reset_cancel()
        result = session.run("deploy_all")
        self.assertEqual((result["remaining"], result["deployment"]["condition"]), (0, "matched"))

    def test_a_cancel_stops_an_evidence_capture_between_pages(self):
        fetched = []

        def cancelling(url):
            """A page, cancelling the session while the first one is fetched."""

            fetched.append(url)
            if len(fetched) == 1:
                session.cancel()
            return page(url)

        campaign, session = self.campaign(reviewed=False, fetch=cancelling)
        result = session.run("capture_evidence", urls=PAGES)
        self.assertEqual(([item["item"]["url"] for item in result["items"]], result["unfetched"], fetched),
                         (PAGES[:1], PAGES[1:], PAGES[:1]))
        session.reset_cancel()
        result = session.run("capture_evidence", urls=PAGES)
        self.assertEqual([item["added"] for item in result["items"]], [False, True, True])
        self.assertEqual(fetched, [PAGES[0], *PAGES])
        self.assertEqual([item["id"] for item in session.run("evidence")["items"]], ["e1", "e2", "e3"])
        self.assertTrue(campaign.stage() in service.EVIDENCE_STAGES)

    def test_a_cancel_while_nothing_runs_refuses_the_next_operation_until_reset(self):
        _campaign, session = self.campaign(reviewed=False)
        session.cancel()
        self.refused("cancelled", session, "status")
        self.refused("cancelled", session, "evidence")
        session.reset_cancel()
        self.assertEqual(session.run("evidence")["items"], [])

    def test_closing_cancels_and_refuses_every_later_operation(self):
        _campaign, session = self.campaign(reviewed=False)
        session.close()
        session.reset_cancel()
        self.refused("session_closed", session, "status")


class Staleness(Runner):
    def test_artifacts_another_implementation_made_show_stale_and_are_refused(self):
        campaign, session = self.campaign()
        status = session.run("status")
        self.assertEqual([status[name]["stale"] for name in ("audit", "verification", "review")], [False] * 3)
        self.assertFalse(session.run("outputs")["stale"])
        other = "0" * 64
        with mock.patch.object(service, "current", return_value=other):
            status = session.run("status")
            self.assertEqual([status[name]["stale"] for name in ("audit", "verification", "review")], [True] * 3)
            self.assertTrue(session.run("outputs")["stale"])
        with mock.patch.object(identity, "current", return_value=other):
            self.refused("stale", session, "preview", target=campaign.base / "target")
            self.refused("stale", session, "approve", target=campaign.base / "target", words="Deploy the fixture.")
        self.assertEqual(campaign.stage(), "review")


if __name__ == "__main__":
    unittest.main()
