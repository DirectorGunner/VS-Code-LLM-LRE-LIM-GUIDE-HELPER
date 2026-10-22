"""Neutral EOF cleanup and surviving-descendant fixture; never invokes a provider."""

import json
import os
from pathlib import Path
import subprocess
import sys
import threading


def main():
    mode, directory = sys.argv[1], Path(sys.argv[2]).resolve(strict=True)
    if mode == "descendant":
        (directory / "descendant.pid").write_text(str(os.getpid()), encoding="ascii")
        print("ready", flush=True)
        threading.Event().wait()
        return 0
    if mode == "survivor":
        descendant = subprocess.Popen(
            [sys.executable, "-B", str(Path(__file__).resolve()), "descendant", str(directory)],
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        with descendant.stdout:
            if descendant.stdout.readline().strip() != b"ready":
                raise RuntimeError("descendant fixture did not initialize")
    print(json.dumps({"type": "runner/ready", "protocol": "reprose-runner-jsonl-v1",
                      "capabilities": ["one-task", "live-calls-v1"]}), flush=True)
    if mode == "blocked":
        threading.Event().wait()
    for _line in sys.stdin.buffer:
        raise RuntimeError("cleanup fixture accepts no task work")
    if mode == "error":
        print("fixture runtime cleanup failed", file=sys.stderr, flush=True)
        return 2
    (directory / "eof-cleanup.complete").write_text("complete", encoding="ascii")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
