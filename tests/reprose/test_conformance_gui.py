"""Conformance page: the monitor's page for the conformance of the campaign the window shows, driven through its real
widgets offscreen. Each operation runs on the page's one worker thread through the shown campaign's session with the
inputs it takes, and its result shows within bounds. The page says when the window shows no single campaign and
refuses its operations then, makes a new session when the window shows another campaign, creates a campaign from a
folder without launching anything, and cancels the operation in hand. The window builds the page only when it is
chosen, and closing the window cancels the running operation, stops the page's worker and closes its session."""

KAIZEN_TEST_DECLARATIONS = {"lane": "core", "effect": "subprocess", "subjects": [
    "kaizen_components.reprose_engine.conformance.panel",
    "kaizen_components.reprose_engine.conformance.panel_actions",
    "kaizen_components.reprose_engine.conformance.panel_forms",
    "kaizen_components.reprose_engine.conformance.texts"]}

import json
import os
from pathlib import Path
import subprocess
import threading
import time
from types import SimpleNamespace
from typing import Any
from unittest.mock import Mock, patch
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtWidgets import QApplication

from kaizen_components.reprose_engine.conformance import panel_actions
from kaizen_components.reprose_engine.conformance.panel import ConformancePanel, shown_campaign
from kaizen_components.reprose_engine.conformance.session import Session
from kaizen_components.reprose_engine.conformance.texts import text
from kaizen_components.reprose_engine.database import campaigns, controllers, tasks
from kaizen_components.reprose_engine.monitor.controller_bounds import PYTHON
from kaizen_components.reprose_engine.monitor.monitor_window import ProgressWindow
from tests.reprose import campaign_fixture
from tests.reprose import conformance_fixture as fx

ENTRY = "---\nname: fixture\ndescription: Use when working with the fixture queue.\n---\n\nRead the guides.\n"
READING, WRITING = "references/guides/reading-items.md", "references/guides/writing-items.md"
FILES = {"SKILL.md": ENTRY, READING: "The worker reads each item.\n", WRITING: "The writer adds each item.\n"}
PAGES = [f"{fx.URL}/{name}" for name in ("queue", "missing", "items")]


def page(url):
    if url.endswith("/missing"):
        raise OSError("the server refused")
    return f"<html><body><p>{url} holds each item.</p></body></html>".encode(), "text/html", "utf-8"


class Page(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def panel(self, shown, session_factory=None):
        """A conformance page showing what ``shown`` answers, stopped and deleted when the test ends."""

        panel = ConformancePanel(campaign=shown, session_factory=session_factory or (
            lambda campaign_id, path: Session(campaign_id, path=path, fetch=page)))

        def remove():
            self.assertTrue(panel.stop(10))
            panel.deleteLater()
            self.app.processEvents()

        self.addCleanup(remove)
        return panel

    def settle(self, panel, timeout=30):
        """Run the event loop until the page's worker is idle and its result has been shown."""

        deadline = time.monotonic() + timeout
        while panel.worker.busy or not panel.buttons["status"].isEnabled():
            self.app.processEvents()
            if time.monotonic() >= deadline:
                self.fail("the page's worker did not settle")
            time.sleep(0.005)
        self.app.processEvents()

    def click(self, panel, key):
        panel.buttons[key].click()
        self.settle(panel)
        return panel.status.text()

    def shows(self, operation, condition):
        return text("result", operation=text(operation), condition=condition)


class Operations(Page):
    def test_each_operation_runs_on_the_shown_campaign_through_the_page(self):
        campaign = fx.Campaign(self, FILES)
        panel = self.panel(lambda: (campaign.campaign_id, campaign.database))
        self.assertEqual(panel.campaign_label.text(), f"{text('campaign')}: {campaign.campaign_id}")
        self.assertEqual(self.click(panel, "start"), self.shows("start", text("conforming")))
        self.assertEqual(json.loads(panel.details.toPlainText())["skipped"], 3)
        notes = campaign.base / "notes.txt"
        notes.write_text("The worker reads each item.\n", encoding="utf-8")
        panel.lines["evidence_file"].setText(str(notes))
        self.assertEqual(self.click(panel, "import_evidence"), self.shows("import_evidence", text("added")))
        self.assertEqual(self.click(panel, "import_evidence"), self.shows("import_evidence", text("kept")))
        panel.texts["evidence_urls"].setPlainText("\n".join(PAGES) + "\n\n")
        self.assertEqual(self.click(panel, "capture_evidence"),
                         self.shows("capture_evidence", text("capture_counts", kept=2, failed=1, unfetched=0)))
        self.assertEqual(self.click(panel, "evidence"), self.shows("evidence", text("items_count", count=3)))
        campaign.drive(fx.Scripted())
        self.assertEqual(self.click(panel, "status"), self.shows("status", text("review")))
        candidate = campaign.read("candidate.json")["outputs"]
        self.assertEqual(self.click(panel, "outputs"), self.shows("outputs", text("files_count", count=len(candidate))))
        rows = [row for index in range(panel.outputs.topLevelItemCount())
                if (row := panel.outputs.topLevelItem(index)) is not None]
        self.assertEqual([(row.text(0), row.text(1), row.text(2)) for row in rows],
                         [(item["path"], ", ".join(item["changes"]), str(item["lines"])) for item in candidate])
        panel.outputs.setCurrentItem(next(row for row in rows if row.text(0) == READING))
        self.settle(panel)
        self.assertEqual(panel.status.text(), self.shows("output", READING))
        self.assertTrue(panel.details.toPlainText().startswith(FILES[READING]), panel.details.toPlainText()[:200])
        panel.buttons["preview"].click()
        self.assertEqual(panel.status.text(), text("error", code="target", detail=text("select_target")))
        panel.lines["target"].setText(str(campaign.base / "target"))
        panel.texts["words"].setPlainText("Deploy the fixture.")
        counts = text("deploy_counts", create=len(candidate), edit=0, retire=0)
        self.assertEqual(self.click(panel, "preview"), self.shows("preview", counts))
        self.assertEqual(campaign.stage(), "review")
        self.assertEqual(self.click(panel, "approve"), self.shows("approve", counts))
        self.assertEqual(json.loads(panel.details.toPlainText())["approval"]["words"], "Deploy the fixture.")
        self.assertEqual(self.click(panel, "deploy"),
                         self.shows("deploy", text("remaining", remaining=len(candidate) - 1)))
        self.assertEqual(self.click(panel, "deploy_all"), self.shows("deploy_all", text("matched")))
        self.assertEqual(campaign.stage(), "complete")

    def test_without_one_shown_campaign_the_page_says_so_and_refuses_operations(self):
        panel = self.panel(lambda: None, session_factory=Mock(side_effect=AssertionError("a session was made")))
        self.assertEqual(panel.campaign_label.text(), text("no_campaign"))
        panel.buttons["status"].click()
        self.assertEqual(panel.status.text(), text("error", code="campaign", detail=text("no_campaign")))
        self.assertEqual((panel.session, panel.worker.busy), (None, False))
        campaign = fx.Campaign(self, FILES)
        pair = campaign.pair
        self.assertIsNone(shown_campaign(SimpleNamespace(reader=None)))
        self.assertEqual(shown_campaign(SimpleNamespace(reader=SimpleNamespace(
            roots=[pair.campaign_folder, pair.work_folder], database=campaign.database))),
            (campaign.campaign_id, campaign.database))
        for other in (pair.work_folder.with_name("202610150000_other_campaign"), campaign.base / "elsewhere"):
            with self.subTest(other=other):
                self.assertIsNone(shown_campaign(SimpleNamespace(reader=SimpleNamespace(
                    roots=[pair.work_folder, other], database=campaign.database))))

    def test_a_newly_shown_campaign_gets_its_own_session(self):
        shown, made = ["first"], []

        def session(campaign_id, path):
            made.append(Mock(campaign_id=campaign_id, path=path))
            made[-1].run.return_value = {"stage": "review"}
            return made[-1]

        panel = self.panel(lambda: (shown[0], None), session_factory=session)
        self.click(panel, "status")
        self.click(panel, "status")
        shown[0] = "second"
        self.assertEqual(self.click(panel, "status"), self.shows("status", text("review")))
        self.assertEqual([item.campaign_id for item in made], ["first", "second"])
        made[0].close.assert_called_once_with()
        self.assertEqual(made[0].run.call_count, 2)
        self.assertEqual(panel.campaign_label.text(), f"{text('campaign')}: second")

    def test_creating_a_campaign_registers_its_author_tasks_and_launches_nothing(self):
        base = fx.scratch(self, "page-create-")
        campaign_fixture.anchor_campaigns(self, base)
        (base / "work").mkdir()
        source = base / "fixture"
        fx.write(source, FILES)
        panel = self.panel(lambda: None)
        panel.buttons["create"].click()
        self.assertEqual(panel.status.text(), text("error", code="source", detail=text("select_source")))
        panel.lines["source"].setText(str(source))
        panel.lines["name"].setText("page_created_campaign")
        status = self.click(panel, "create")
        [(campaign_id, row)] = campaigns.registered().items()
        self.assertEqual(status, self.shows("create", text("created", campaign=campaign_id)))
        self.assertEqual((row["name"], row["skill"], row["stage"]), ("page_created_campaign", "fixture", "authoring"))
        self.assertEqual({(task.kind, task.state) for task in tasks.listing(campaign_id)}, {("author", "ready")})
        self.assertEqual(len(tasks.listing(campaign_id)), len(FILES))
        self.assertEqual(controllers.listing(), [])

    def test_cancel_stops_the_operation_in_hand_and_the_next_one_runs(self):
        entered, release = threading.Event(), threading.Event()

        def holding(url):
            entered.set()
            release.wait(30)
            return page(url)

        campaign = fx.Campaign(self, FILES)
        panel = self.panel(lambda: (campaign.campaign_id, campaign.database),
                           lambda campaign_id, path: Session(campaign_id, path=path, fetch=holding))
        # Released before the page stops, so a failed check never leaves the worker holding a page.
        self.addCleanup(release.set)
        panel.texts["evidence_urls"].setPlainText("\n".join(PAGES[::2]))
        panel.buttons["capture_evidence"].click()
        deadline = time.monotonic() + 30
        while not entered.is_set():
            self.app.processEvents()
            self.assertLess(time.monotonic(), deadline)
            time.sleep(0.005)
        self.assertEqual(panel.status.text(), text("busy", operation=text("capture_evidence")))
        self.assertEqual({key for key, button in panel.buttons.items() if button.isEnabled()}, {"cancel"})
        self.assertFalse(any(item.isEnabled() for item in (*panel.lines.values(), *panel.texts.values())))
        panel.buttons["cancel"].click()
        self.assertEqual(panel.status.text(), text("cancelled"))
        release.set()
        self.settle(panel)
        self.assertEqual(panel.status.text(),
                         self.shows("capture_evidence", text("capture_counts", kept=1, failed=0, unfetched=1)))
        self.assertNotIn("cancel", {key for key, button in panel.buttons.items() if button.isEnabled()})
        self.assertEqual(self.click(panel, "evidence"), self.shows("evidence", text("items_count", count=1)))

    def test_results_are_bounded_where_the_worker_makes_them(self):
        outputs = [{"path": f"references/area/file-{n}.md", "changes": ["moved", "split"], "lines": n}
                   for n in range(panel_actions.FILES + 5)]
        shown = panel_actions._shown("outputs", {"outputs": outputs})
        self.assertEqual(len(shown["rows"]), panel_actions.FILES)
        self.assertEqual(shown["rows"][1], ("references/area/file-1.md", "moved, split", 1))
        self.assertEqual(len(panel_actions._shown("evidence", {"items": ["x" * 1000] * 100})["details"]),
                         panel_actions.DETAILS)
        value = {"path": READING, "text": "x" * (panel_actions.PREVIEW + 10), "diff": "", "lines": 1}
        details = panel_actions._shown("output", value)["details"]
        self.assertEqual(details, "x" * panel_actions.PREVIEW + "\n" + text("preview_bound"))


class Window(Page):
    def test_the_window_builds_the_page_only_when_it_is_chosen(self):
        with patch.object(ProgressWindow, "_load_found_campaigns"), patch.object(ProgressWindow, "_validate_runner"), \
                patch.object(ProgressWindow, "refresh"):
            # The selector, its pages and the page are attributes the page's installation adds to the window.
            window: Any = ProgressWindow(None, None, 1000, Mock(side_effect=AssertionError("rewrite controller")))
        try:
            self.assertIsNone(window.conformance_panel)
            window.operation_selector.setCurrentIndex(1)
            self.assertIsInstance(window.conformance_panel, ConformancePanel)
            self.assertEqual(window.conformance_panel.campaign_label.text(), text("no_campaign"))
            self.assertIsNone(window.controller)
            window.operation_selector.setCurrentIndex(0)
            self.assertEqual(window.operation_pages.currentIndex(), 0)
        finally:
            window.shutdown_after_event_loop()
            window.deleteLater()
            self.app.processEvents()

    def test_the_english_and_spanish_page_wording_have_the_same_keys(self):
        from kaizen_components.language_pack_data import read_topic
        owner = "kaizen_components.reprose_engine"
        english = read_topic(owner, "english", "english_conformance")
        spanish = read_topic(owner, "spanish", "spanish_conformance")
        self.assertEqual(set(english), set(spanish))
        self.assertNotEqual(text("title", language="english"), text("title", language="spanish"))

    def test_closing_the_window_cancels_the_operation_and_stops_the_pages_worker(self):
        folder = fx.scratch(self, "page-close-")
        fixture = Path(__file__).with_name("conformance_gui_fixture.py")
        environment = dict(os.environ, QT_QPA_PLATFORM="offscreen", PYTHONDONTWRITEBYTECODE="1")
        result = subprocess.run([str(PYTHON), "-B", str(fixture), str(folder)], env=environment,
                                cwd=Path(__file__).resolve().parents[2], capture_output=True, text=True,
                                encoding="utf-8", timeout=30, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads((folder / "gui_exit.json").read_text(encoding="utf-8")),
                         {"cancelled": True, "closed": True, "worker_alive": False})


if __name__ == "__main__":
    unittest.main()
