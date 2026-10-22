"""Bounded Qt actions of the conformance page: each operation on the shown campaign runs on one worker thread.

The page acts on the one campaign the monitor shows, asked again before every operation, through one ``Session`` per
campaign. What a result shows is made on the worker thread and bounded there: a status line, the details and, for
the candidate's files, the list rows. Creating a campaign from a folder registers its author tasks and launches
nothing.
"""

from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFileDialog, QTreeWidgetItem

from kaizen_components.json_text import json_text
from .contracts import Failure
from .texts import text

if TYPE_CHECKING:
    from kaizen_components.reprose_engine.conformance.panel_shared import ConformancePanelShared
else:
    ConformancePanelShared = object

# The most characters the details show, the most files the list shows, and the most characters of one candidate
# file's text, difference and record.
DETAILS = 65536
FILES = 2000
PREVIEW = 262144


def _condition(operation, value):
    """The short condition the status line shows for one operation's result."""

    if operation in ("start", "status"):
        return text(value["stage"])
    if operation == "outputs":
        return text("files_count", count=len(value["outputs"]))
    if operation == "output":
        return value["path"]
    if operation == "evidence":
        return text("items_count", count=len(value["items"]))
    if operation == "import_evidence":
        return text("added" if value["added"] else "kept")
    if operation == "capture_evidence":
        return text("capture_counts", kept=len(value["items"]), failed=len(value["failed"]),
                    unfetched=len(value["unfetched"]))
    if operation == "preview":
        return text("deploy_counts", **value["counts"])
    if operation == "approve":
        return text("deploy_counts", **value["tasks"])
    if operation in ("deploy", "deploy_all"):
        deployed = value["deployment"]
        return text(deployed["condition"]) if deployed else text("remaining", remaining=value["remaining"])
    return text("created", campaign=value["campaign_id"])


def _shown(operation, value):
    """What the page shows of one result, made on the worker thread: the status line's condition, the details within
    their bound and, for the candidate's files, the list rows."""

    rows = None
    if operation == "outputs":
        rows = [(item["path"], ", ".join(item["changes"]), item["lines"]) for item in value["outputs"][:FILES]]
    if operation == "output":
        record = {key: item for key, item in value.items() if key not in ("text", "diff")}
        body = "\n\n".join(part for part in (value["text"], value["diff"], json_text(record, indent=2)) if part)
        details = body[:PREVIEW] + ("\n" + text("preview_bound") if len(body) > PREVIEW else "")
    else:
        details = json_text(value, indent=2)[:DETAILS]
    return {"condition": _condition(operation, value), "details": details, "rows": rows}


class PanelActions(ConformancePanelShared):
    def set_busy(self, busy):
        for key, button in self.buttons.items():
            button.setEnabled(not self._closing and (busy if key == "cancel" else not busy))
        for item in (*self.lines.values(), *self.texts.values(), *self.input_buttons):
            item.setEnabled(not busy and not self._closing)

    def refresh_campaign(self):
        """Show the campaign the monitor shows, or that it shows none."""

        shown = self.campaign()
        self.campaign_label.setText(text("no_campaign") if shown is None else f"{text('campaign')}: {shown[0]}")

    def choose_source(self):
        selected = QFileDialog.getExistingDirectory(self, text("select_source"))
        if selected:
            from .. import campaign_init
            self.lines["source"].setText(selected)
            if not self.lines["name"].text().strip():
                self.lines["name"].setText(Path(selected).name)
            if not self.lines["skill"].text().strip():
                self.lines["skill"].setText(campaign_init.declared_skill(Path(selected)))

    def choose_target(self):
        selected = QFileDialog.getExistingDirectory(self, text("select_target"))
        if selected:
            self.lines["target"].setText(selected)

    def choose_evidence(self):
        selected, _ = QFileDialog.getOpenFileName(self, text("select_evidence"), "", text("evidence_filter"))
        if selected:
            self.lines["evidence_file"].setText(selected)

    def get_session(self):
        """The session of the campaign the monitor shows, made again when the monitor shows another one."""

        shown = self.campaign()
        if shown is None:
            raise Failure("campaign", text("no_campaign"))
        campaign_id, database = shown
        session = self.session
        if session is None or session.campaign_id != campaign_id or session.path != database:
            if session is not None:
                session.close()
            session = self.session_factory(campaign_id, path=database)
            self.session = session
            self.outputs.clear()
        return session

    def dispatch(self, operation):
        try:
            self._dispatch(operation)
        except Exception as exc:
            self.show_error(exc)

    def _dispatch(self, operation):
        self.refresh_campaign()
        if operation == "cancel":
            self.cancel()
            self.status.setText(text("cancelled"))
            return
        if operation == "create":
            self._create()
            return
        if self._closing or self.worker.busy:
            return
        session = self.get_session()
        arguments = self._arguments(operation)
        session.reset_cancel()
        self.submit(operation, lambda: session.run(operation, **arguments))

    def _arguments(self, operation):
        """The arguments an operation takes from the page's inputs."""

        if operation == "import_evidence":
            return {"file": self.lines["evidence_file"].text().strip()}
        if operation == "capture_evidence":
            lines = self.texts["evidence_urls"].toPlainText().splitlines()
            return {"urls": [line.strip() for line in lines if line.strip()]}
        if operation in ("preview", "approve"):
            target = self.lines["target"].text().strip()
            if not target:
                raise Failure("target", text("select_target"))
            return {"target": target} if operation == "preview" else {
                "target": target, "words": self.texts["words"].toPlainText()}
        return {}

    def _create(self):
        """Create a campaign from the source folder and register its author tasks; nothing is launched."""

        from .. import campaign_init
        source, name, skill = (self.lines[key].text().strip() for key in ("source", "name", "skill"))
        if not source:
            raise Failure("source", text("select_source"))
        folder = Path(source)
        self.submit("create", lambda: campaign_init.create_campaign(
            name, folder, skill or campaign_init.declared_skill(folder)))

    def submit(self, operation, action):
        if self._closing or self.worker.busy:
            return
        self.set_busy(True)
        self.status.setText(text("busy", operation=text(operation)))
        if self.worker.request(operation, lambda: _shown(operation, action())) is None:
            self.set_busy(False)

    def finished(self, result):
        if self._closing:
            return
        self.set_busy(False)
        if result.error is not None:
            self.show_error(result.error)
            return
        shown = result.value
        self.status.setText(text("result", operation=text(result.kind), condition=shown["condition"]))
        self.details.setPlainText(shown["details"])
        if shown["rows"] is not None:
            self.outputs.clear()
            for path, changes, lines in shown["rows"]:
                item = QTreeWidgetItem([path, changes, str(lines)])
                item.setData(0, Qt.ItemDataRole.UserRole, path)
                self.outputs.addTopLevelItem(item)

    def show_output(self):
        selected = self.outputs.selectedItems()
        session = self.session
        if not selected or session is None or self._closing or self.worker.busy:
            return
        path = selected[0].data(0, Qt.ItemDataRole.UserRole)
        session.reset_cancel()
        self.submit("output", lambda: session.run("output", rel=path))

    def show_error(self, exc):
        self.status.setText(text("error", code=getattr(exc, "code", type(exc).__name__),
                                 detail=str(getattr(exc, "detail", exc))))
