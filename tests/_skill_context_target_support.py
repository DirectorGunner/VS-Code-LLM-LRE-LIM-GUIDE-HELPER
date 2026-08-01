"""SK6-SK8 validated skill-context snapshots, live retrieval, freshness, and purge behavior."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

from tests._harness import REPO_ROOT, IsolatedDBTest
from kaizen_components.hashing import utc_text_hash

def _create_directory_link(path: Path, target: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if os.name == "nt":
        proc = subprocess.run(
            ["cmd.exe", "/d", "/c", "mklink", "/J", str(path), str(target)],
            capture_output=True,
            text=True,
            encoding="utf-8",
        )
        if proc.returncode:
            raise OSError(proc.stderr or proc.stdout)
    else:
        os.symlink(target, path, target_is_directory=True)

def _read_sql(db_path: Path, sql: str) -> list[list[object]]:
    script = (
        "import json,sqlite3,sys\n"
        "conn=sqlite3.connect(sys.argv[1])\n"
        "rows=[list(row) for row in conn.execute(sys.argv[2]).fetchall()]\n"
        "conn.close()\n"
        "print(json.dumps(rows))\n"
    )
    proc = subprocess.run(
        [sys.executable, "-c", script, str(db_path), sql],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=30,
    )
    if proc.returncode:
        raise AssertionError(proc.stderr or proc.stdout)
    return json.loads(proc.stdout)

def _execute_sql(db_path: Path, sql: str) -> subprocess.CompletedProcess:
    script = (
        "import sqlite3,sys\n"
        "conn=sqlite3.connect(sys.argv[1])\n"
        "conn.execute(sys.argv[2])\n"
        "conn.commit()\n"
        "conn.close()\n"
    )
    return subprocess.run(
        [sys.executable, "-c", script, str(db_path), sql],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=30,
    )

__all__ = tuple(name for name in globals() if not name.startswith('__'))
