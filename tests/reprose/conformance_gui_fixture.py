"""Native child for the conformance page's close: a monitor window whose conformance page runs an evidence capture
closes while the capture is in hand. Closing cancels the page's session before the event loop ends, so the capture
returns before its next page, and the shutdown after the event loop stops the page's worker and then closes the
session. The child writes what it saw to ``gui_exit.json`` in the folder its argument names."""

import json
from pathlib import Path
import sys
import threading
from typing import Any
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication
from kaizen_components.reprose_engine.monitor.monitor_window import ProgressWindow


def main(folder):
    app = QApplication.instance() or QApplication([])
    with patch.object(ProgressWindow, "_load_found_campaigns"), patch.object(ProgressWindow, "_validate_runner"), \
            patch.object(ProgressWindow, "refresh"):
        # The selector and the page are attributes the page's installation adds to the window.
        window: Any = ProgressWindow(None, None, 1000, Mock())
    window.operation_selector.setCurrentIndex(1)
    panel = window.conformance_panel
    cancelled, closed = threading.Event(), threading.Event()
    session = Mock()
    session.cancel.side_effect = cancelled.set
    session.close.side_effect = closed.set
    panel.session = session

    def capture():
        """An evidence capture holding its first page until the close cancels it, which leaves the rest unfetched."""

        if not cancelled.wait(8):
            raise RuntimeError("close did not request cancellation")
        return {"campaign_id": "fixture", "items": [], "failed": [], "unfetched": ["https://example.com/docs/items"]}

    panel.submit("capture_evidence", capture)
    window.show()
    QTimer.singleShot(100, window.close)
    QTimer.singleShot(10000, app.quit)
    app.exec()
    # The close itself cancels; the shutdown after the event loop would cancel too, so it is read before it runs.
    cancelled_on_close = cancelled.is_set()
    window.shutdown_after_event_loop()
    worker = panel.worker._thread
    (folder / "gui_exit.json").write_text(json.dumps({
        "cancelled": cancelled_on_close, "closed": closed.is_set(),
        "worker_alive": worker is not None and worker.is_alive()}), encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
