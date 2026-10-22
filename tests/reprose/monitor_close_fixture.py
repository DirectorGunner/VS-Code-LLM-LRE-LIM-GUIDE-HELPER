"""Subprocess fixture exercising real Qt close with blocked work and managed child ownership."""

import json
import os
from pathlib import Path
import subprocess
import sys
import threading
import time
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from kaizen_components import process_identity
from kaizen_components.reprose_engine.monitor.controller_bounds import PYTHON

MODE = sys.argv[1]
WORK = Path(sys.argv[2]).resolve()

if MODE in {"child", "grandchild"}:
    identity = process_identity.capture_identity(os.getpid(), query_only=True)
    (WORK / (MODE + ".json")).write_text(json.dumps(identity), encoding="utf-8", newline="\n")
    descendant = None
    if MODE == "child":
        descendant = subprocess.Popen(
            [str(PYTHON), "-B", str(Path(__file__).resolve()), "grandchild", str(WORK)],
            cwd=ROOT, stdin=subprocess.PIPE, creationflags=subprocess.CREATE_NO_WINDOW,
        )
    threading.Event().wait()
    raise SystemExit(0)

from PySide6.QtCore import QTimer
from kaizen_components.reprose_engine.coordination.runner_cleanup import spawn_runner
from kaizen_components.reprose_engine.monitor import monitor_actions, monitor_exit, monitor_view
from kaizen_components.reprose_engine.monitor.campaign_discovery_records import CampaignInventory

monitor_exit.EXIT_PROCESS_TIMEOUT = 2.0
entered = threading.Event()
blocked = threading.Event()
owners = []
if MODE == "owned-child":
    spawn_runner([str(PYTHON), "-B", str(Path(__file__).resolve()), "child", str(WORK)],
                 ROOT, handoff=owners.append)
    deadline = time.monotonic() + 5
    while not (WORK / "grandchild.json").exists():
        if time.monotonic() > deadline:
            raise RuntimeError("managed fixture child did not initialize")
        time.sleep(0.01)


def discover():
    if MODE in {"slow", "blocked-discovery"}:
        entered.set()
        blocked.wait(0.6 if MODE == "slow" else None)
    return CampaignInventory((), (), True)


def read():
    entered.set()
    blocked.wait(0.6 if MODE == "slow" else None)
    return SimpleNamespace()


def cleanup():
    if MODE == "cleanup-error":
        raise RuntimeError("fixture cleanup failed")
    if MODE in {"blocked-cleanup", "owned-child"}:
        blocked.wait()


controller = SimpleNamespace(runner_command=None, snapshot=lambda: {}, close=cleanup)
reader = SimpleNamespace(root=WORK, recent_limit=5, read=read) if MODE in {"slow", "blocked-reader"} else None
original_build = monitor_view._build_gui


def build(*args, **kwargs):
    application, window = original_build(*args, **kwargs)
    if MODE == "blocked-command":
        def command():
            entered.set()
            blocked.wait()
        window._command_kind = "fixture-command"
        window._command_sequence = window._command_worker.request("fixture-command", command)
    if MODE == "deferred-cleanup":
        window._deferred_command_cleanups.append(lambda: None)

    def close():
        if MODE in {"slow", "blocked-reader", "blocked-discovery", "blocked-command"} and not entered.is_set():
            QTimer.singleShot(10, close)
            return
        started = time.monotonic()
        accepted = window.close()
        result = {"accepted": accepted, "visible": window.isVisible(),
                  "close_seconds": time.monotonic() - started, "closing": window._closing,
                  "pid": os.getpid(), "mode": MODE, "busy_at_close": entered.is_set()}
        (WORK / "close.json").write_text(json.dumps(result), encoding="utf-8", newline="\n")
    QTimer.singleShot(10, application.quit if MODE == "application-quit" else close)
    return application, window


with patch.object(monitor_actions, "discover_groups", side_effect=discover), \
        patch.object(monitor_view, "_build_gui", side_effect=build):
    try:
        result = monitor_view._run_gui(reader, controller, 1000, lambda root: (reader, controller))
    except BaseException as error:
        (WORK / "cleanup-error.txt").write_text(str(error), encoding="utf-8", newline="\n")
        raise SystemExit(3)
    (WORK / "complete.json").write_text(json.dumps({"code": result}), encoding="utf-8", newline="\n")
    raise SystemExit(result)
