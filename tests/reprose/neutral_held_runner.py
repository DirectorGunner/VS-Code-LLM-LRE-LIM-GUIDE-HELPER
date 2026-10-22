"""Neutral runner process for the scheduler process test: each task waits for its release file, then completes with a
fixed rewrite of the fixture sentence; it never loads a model or a provider CLI.

The control folder, which must lie in the repository's work folder, receives ``started-<pid>-<task>.json`` when a task
starts and ``requests-<pid>.jsonl`` with every request. ``release-<file stem>`` releases one file and ``release-all``
every file. A cancelled task answers interrupted, and a task not released within 20 seconds fails. Options a caller
appends after ``--control-root`` are ignored.
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys
import threading
import time


PROTOCOL = "reprose-runner-jsonl-v1"
SOURCE = "The worker reads each item from the queue."
REPLACEMENT = "Each queued item is read by the worker."


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--control-root", type=Path, required=True)
    args, _appended = parser.parse_known_args()
    control = args.control_root.resolve(strict=True)
    repository = Path(__file__).resolve().parents[2]
    control.relative_to(repository / "work")
    output_lock = threading.Lock()
    cancelled = threading.Event()
    worker: threading.Thread | None = None

    def emit(value: dict) -> None:
        with output_lock:
            print(json.dumps({"protocol": PROTOCOL, **value}), flush=True)

    def task(request: dict) -> None:
        binding = {name: request[name] for name in ("execution_id", "task_id")}
        packet = request["packet"]
        (control / f"started-{os.getpid()}-{request['task_id']}.json").write_text(
            json.dumps({"pid": os.getpid(), "rel": packet["rel"], **binding}), encoding="utf-8", newline="\n"
        )
        emit({"type": "task/started", **binding})
        release = control / ("release-" + Path(packet["rel"]).stem)
        deadline = time.monotonic() + 20
        while not cancelled.wait(.01):
            if release.exists() or (control / "release-all").exists():
                if (control / ("rate-limit-" + Path(packet["rel"]).stem)).exists():
                    emit({"type": "task/failed", **binding, "retryable": False,
                          "error": "DENIED_CODEX_RATE_LIMIT: check provider limits before restarting"})
                    return
                spans = packet["spans"]
                if any(span["text"] != SOURCE for span in spans):
                    emit({"type": "task/failed", **binding, "retryable": False,
                          "error": "fixture received unexpected source prose"})
                else:
                    emit({"type": "task/completed", **binding, "patches": [
                        {"span_id": span["span_id"], "replacement_text": REPLACEMENT}
                        for span in spans
                    ]})
                return
            if time.monotonic() >= deadline:
                emit({"type": "task/failed", **binding, "retryable": False,
                      "error": "fixture release signal timed out"})
                return
        emit({"type": "task/interrupted", **binding})

    emit({"type": "runner/ready", "capabilities": ["one-task"]})
    for line in sys.stdin:
        request = json.loads(line)
        with (control / f"requests-{os.getpid()}.jsonl").open("a", encoding="utf-8", newline="\n") as log:
            log.write(json.dumps({"type": request["type"], "task_id": request["task_id"]}) + "\n")
        if request["type"] == "task/start":
            if worker is not None:
                worker.join(1)
                if worker.is_alive():
                    raise RuntimeError("fixture cannot run two simultaneous tasks")
            cancelled.clear()
            worker = threading.Thread(target=task, args=(request,), daemon=False)
            worker.start()
        elif request["type"] == "task/cancel":
            cancelled.set()
        else:
            raise RuntimeError("fixture received unsupported request")
    cancelled.set()
    if worker is not None:
        worker.join(2)
        if worker.is_alive():
            raise RuntimeError("fixture task did not exit")


if __name__ == "__main__":
    main()
