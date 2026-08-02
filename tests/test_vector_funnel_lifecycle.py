"""Funnel daemon lifecycle contracts (ARC-055): spawn-on-demand through the vector_store seam,
second-opener refusal, idle self-shutdown, and the orphan-guard exit — each against a REAL spawned
daemon on an isolated KAIZEN_REPO_ROOT plane. Every test verifies the daemon is DEAD before
teardown: a surviving funnel would hold the shard file open and leave an undeletable temp husk."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tests._harness import REPO_ROOT, IsolatedDBTest  # noqa: E402
from kaizen_components.orchestration.children import pid_alive  # noqa: E402

_START_CLIENT = r'''
import json
from kaizen_components import vector_store
vector_store.append_test_row(
    "evidence", run_id="20260728T000000000000Z", sequence_no=1, record_kind="datum",
    datum_kind="funnel_lifecycle", datum_key="start", producer="test_vector_funnel_lifecycle",
    payload_json={"purpose": "start_fixture"},
)
print(json.dumps(vector_store.status("evidence")))
'''

_STOPPED_STATUS_CLIENT = r'''
import json
from kaizen_components import vector_store
from kaizen_components.denials import KaizenDenied
try:
    vector_store.status("evidence")
except KaizenDenied as error:
    print(json.dumps(error.payload()))
'''

# The code-vectors corpus is the one K1's integrity scan reaches, so its shard has to exist before
# the scan has anything to open. One retained test-row mutation creates it (the funnel seeds the
# shard schema on first open) and leaves a live funnel behind for the tests that want one.
_CODE_START_CLIENT = r'''
import json
from kaizen_components import vector_store
vector_store.append_test_row(
    "code-vectors", run_id="20260728T000000000000Z", sequence_no=1, record_kind="datum",
    datum_kind="funnel_lifecycle", datum_key="start", producer="test_vector_funnel_lifecycle",
    payload_json={"purpose": "start_fixture"},
)
print(json.dumps(vector_store.status("code-vectors")))
'''

_CODE_SHUTDOWN_CLIENT = r'''
from kaizen_components import vector_store
print("stopped" if vector_store.shutdown("code-vectors") else "no-funnel")
'''

_SHUTDOWN_CLIENT = r'''
from kaizen_components import vector_store
print("stopped" if vector_store.shutdown("evidence") else "no-funnel")
'''

# One generic evidence-corpus client: seed/search/swap through the vector_store seam.
_EVIDENCE_CLIENT = r'''
import json, sys
from kaizen_components import vector_store
from kaizen_components.code_vectors.shard_schema import encode_blob, pack_f32

op = sys.argv[1]
if op == "seed":
    rows = [
        {"chunk_id": cid, "embedding_model": "swap-test", "dim": len(vec),
         "embedding_b64": encode_blob(pack_f32(vec)), "created_at": "2026-07-28T00:00:00+00:00",
         "is_test": 0}
        for cid, vec in json.loads(sys.argv[2])
    ]
    print(vector_store.upsert("evidence", rows, mode="replace"))
elif op == "search":
    hits = vector_store.search("evidence", vector=pack_f32(json.loads(sys.argv[2])),
                               limit=10, embedding_model="swap-test")
    print(json.dumps(hits))
elif op == "swap":
    try:
        print(json.dumps({"ok": True, "bytes": vector_store.swap_shard("evidence", sys.argv[2])}))
    except Exception as error:
        print(json.dumps({"ok": False, "code": str(getattr(error, "code", type(error).__name__)),
                          "details": getattr(error, "fields", None) or getattr(error, "details", {})},
                         default=str))
'''

# Bounded soak: worker threads search+upsert through the funnel while the main thread performs a
# live swap; every operation must succeed (requests queue on the funnel lock during the cutover).
_SOAK_CLIENT = r'''
import json, sys, threading, time
from kaizen_components import vector_store
from kaizen_components.code_vectors.shard_schema import encode_blob, pack_f32

replacement = sys.argv[1]
errors, ops = [], []
stop = threading.Event()

def worker(index):
    probe = pack_f32([1.0, 0.0, 0.0])
    n = 0
    while not stop.is_set():
        try:
            if n % 2 == 0:
                vector_store.search("evidence", vector=probe, limit=5, embedding_model="soak-test")
            else:
                vector_store.upsert("evidence", [{
                    "chunk_id": f"soak_{index}_{n}", "embedding_model": "soak-test", "dim": 3,
                    "embedding_b64": encode_blob(pack_f32([0.5, 0.5, 0.0])),
                    "created_at": "2026-07-28T00:00:00+00:00", "is_test": 0}], mode="replace")
            ops.append(1)
        except Exception as error:
            errors.append(f"{type(error).__name__}: {error}")
        n += 1
        time.sleep(0.05)

threads = [threading.Thread(target=worker, args=(i,), daemon=True) for i in range(3)]
for t in threads:
    t.start()
time.sleep(1.5)
try:
    swapped = vector_store.swap_shard("evidence", replacement)
except Exception as error:
    errors.append(f"swap {type(error).__name__}: {error}")
    swapped = -1
time.sleep(1.5)
stop.set()
for t in threads:
    t.join(timeout=10)
print(json.dumps({"ops": len(ops), "errors": errors, "swapped_bytes": swapped}))
'''


class FunnelLifecycleTest(IsolatedDBTest):
    def _runtime_dir(self) -> Path:
        return Path(self.root) / "AI" / "runtime" / "orchestration" / "vector" / "evidence"

    def _client(self, script: str, extra_env: dict[str, str] | None = None) -> subprocess.CompletedProcess:
        env = dict(os.environ)
        env["KAIZEN_REPO_ROOT"] = str(self.root)
        env.update(extra_env or {})
        return subprocess.run(
            [sys.executable, "-c", script],
            capture_output=True, text=True, timeout=60, cwd=str(REPO_ROOT), env=env,
        )

    def _live_pid(self) -> int:
        pidfile = self._runtime_dir() / "funnel.json"
        self.assertTrue(pidfile.is_file(), "funnel pidfile missing after spawn")
        pid = int(json.loads(pidfile.read_text(encoding="utf-8"))["pid"])
        self.assertTrue(pid_alive(pid), f"funnel pid {pid} not alive")
        return pid

    def _start_funnel(
        self, extra_env: dict[str, str] | None = None,
    ) -> tuple[subprocess.CompletedProcess, int | None]:
        """Start through a retained mutation and register cleanup before assertions can fail."""
        process = self._client(_START_CLIENT, extra_env=extra_env)
        pidfile = self._runtime_dir() / "funnel.json"
        pid = None
        if pidfile.is_file():
            try:
                pid = int(json.loads(pidfile.read_text(encoding="utf-8"))["pid"])
            except (KeyError, OSError, TypeError, ValueError, json.JSONDecodeError):
                pid = None
        if pid is not None:
            self.addCleanup(self._ensure_dead, pid)
        return process, pid

    def _ensure_dead(self, pid: int) -> None:
        """Teardown backstop: ask the funnel to stop, then require the process to be gone."""
        if pid_alive(pid):
            self._client(_SHUTDOWN_CLIENT)
        deadline = time.monotonic() + 10.0
        while pid_alive(pid) and time.monotonic() < deadline:
            time.sleep(0.2)
        if pid_alive(pid):
            raise AssertionError(f"funnel pid {pid} survived teardown; shard handle may leak")

    def _wait_absent(self, path: Path, seconds: float) -> bool:
        deadline = time.monotonic() + seconds
        while path.exists() and time.monotonic() < deadline:
            time.sleep(0.2)
        return not path.exists()

    def test_stopped_status_read_does_not_start_or_create_a_funnel(self):
        runtime = self._runtime_dir()
        shard = Path(self.root) / "AI" / "db" / "vectors" / "evidence.db"
        self.assertFalse(runtime.exists())
        self.assertFalse(shard.exists())
        process = self._client(_STOPPED_STATUS_CLIENT)
        self.assertEqual(process.returncode, 0, process.stderr or process.stdout)
        payload = json.loads(process.stdout.strip().splitlines()[-1])
        self.assertEqual(payload.get("code"), "VECTOR_FUNNEL_UNAVAILABLE", payload)
        self.assertFalse(runtime.exists())
        self.assertFalse(shard.exists())

    def test_spawn_on_demand_and_clean_shutdown(self):
        runtime = self._runtime_dir()
        self.assertFalse(runtime.exists(), "no funnel state may exist before first use")
        proc, pid = self._start_funnel()
        self.assertEqual(proc.returncode, 0, proc.stderr or proc.stdout)
        payload = json.loads(proc.stdout.strip().splitlines()[-1])
        self.assertEqual(payload.get("status"), "OK", payload)
        self.assertEqual(payload.get("corpus_id"), "evidence", payload)
        self.assertEqual(pid, self._live_pid())
        self.assertTrue((runtime / "funnel.token").is_file(), "owner token missing while live")
        self.assertTrue((Path(self.root) / "AI" / "db" / "vectors" / "evidence.db").is_file(),
                        "funnel must create the shard file on first open")

        stop = self._client(_SHUTDOWN_CLIENT)
        self.assertIn("stopped", stop.stdout, stop.stderr or stop.stdout)
        self.assertTrue(self._wait_absent(runtime / "funnel.json", 10.0), "pidfile not removed by cleanup")
        self.assertTrue(self._wait_absent(runtime / "funnel.token", 5.0), "token not removed by cleanup")
        deadline = time.monotonic() + 10.0
        while pid_alive(pid) and time.monotonic() < deadline:
            time.sleep(0.2)
        self.assertFalse(pid_alive(pid), "funnel process survived shutdown")

    def test_second_opener_is_denied_while_live(self):
        proc, pid = self._start_funnel()
        self.assertEqual(proc.returncode, 0, proc.stderr or proc.stdout)
        self.assertEqual(pid, self._live_pid())

        env = dict(os.environ)
        env["KAIZEN_REPO_ROOT"] = str(self.root)
        second = subprocess.run(
            [sys.executable, "-m", "kaizen_components.vector_funnel", "--corpus", "evidence"],
            capture_output=True, text=True, timeout=30, cwd=str(REPO_ROOT), env=env,
        )
        self.assertEqual(second.returncode, 2, second.stderr or second.stdout)
        self.assertIn("DENIED_VECTOR_FUNNEL_LIVE", second.stderr, second.stderr)
        self.assertTrue(pid_alive(pid), "the live funnel must survive a refused second opener")

    def test_idle_timeout_self_shutdown(self):
        proc, pid = self._start_funnel(extra_env={"KAIZEN_VECTOR_IDLE_SECONDS": "2"})
        self.assertEqual(proc.returncode, 0, proc.stderr or proc.stdout)
        self.assertEqual(pid, self._live_pid())
        # No further ops: the daemon must notice >2 s idle on its 1 s tick and clean itself up.
        self.assertTrue(self._wait_absent(self._runtime_dir() / "funnel.json", 20.0),
                        "idle funnel did not remove its pidfile")
        deadline = time.monotonic() + 10.0
        while pid_alive(pid) and time.monotonic() < deadline:
            time.sleep(0.2)
        self.assertFalse(pid_alive(pid), "idle funnel process did not exit")

    def test_orphan_guard_exits_when_pidfile_vanishes(self):
        proc, pid = self._start_funnel()
        self.assertEqual(proc.returncode, 0, proc.stderr or proc.stdout)
        self.assertEqual(pid, self._live_pid())
        (self._runtime_dir() / "funnel.json").unlink()
        deadline = time.monotonic() + 10.0
        while pid_alive(pid) and time.monotonic() < deadline:
            time.sleep(0.2)
        self.assertFalse(pid_alive(pid), "funnel must exit when its pidfile vanishes (torn-down plane)")

    def _evidence_op(self, *argv: str) -> str:
        env = dict(os.environ)
        env["KAIZEN_REPO_ROOT"] = str(self.root)
        proc = subprocess.run(
            [sys.executable, "-c", _EVIDENCE_CLIENT, *argv],
            capture_output=True, text=True, timeout=90, cwd=str(REPO_ROOT), env=env,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr or proc.stdout)
        return proc.stdout.strip().splitlines()[-1]

    def _build_replacement(self, name: str, rows: list[tuple[str, list[float]]]) -> None:
        """Offline builder: a finished replacement shard NEXT TO the live one (never over it)."""
        import turso

        from kaizen_components.code_vectors.shard_schema import ensure_shard_schema, pack_f32

        path = Path(self.root) / "AI" / "db" / "vectors" / name
        conn = turso.connect(str(path), isolation_level=None)
        try:
            ensure_shard_schema(conn, "evidence")
            for chunk_id, vec in rows:
                conn.execute(
                    "INSERT OR REPLACE INTO chunk_embeddings "
                    "(chunk_id, embedding_model, dim, embedding, created_at, is_test) "
                    "VALUES (?, ?, ?, ?, ?, 0)",
                    (chunk_id, "swap-test", len(vec), pack_f32(vec), "2026-07-28T00:00:00+00:00"),
                )
            conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        finally:
            conn.close()

    def test_swap_cutover_is_fail_closed_and_ranking_correct(self):
        seeded = self._evidence_op(
            "seed", json.dumps([["old_a", [1.0, 0.0, 0.0]], ["old_b", [0.9, 0.1, 0.0]],
                                ["old_c", [0.0, 1.0, 0.0]]]))
        self.assertEqual(seeded, "3")
        pid = self._live_pid()
        self.addCleanup(self._ensure_dead, pid)
        before = json.loads(self._evidence_op("search", "[1.0, 0.0, 0.0]"))
        self.assertEqual([hit["chunk_id"] for hit in before], ["old_a", "old_b", "old_c"])

        # Fail-closed: a garbage replacement is refused and the live shard keeps serving.
        (Path(self.root) / "AI" / "db" / "vectors" / "evidence.db.bad").write_bytes(b"not a database")
        refused = json.loads(self._evidence_op("swap", "evidence.db.bad"))
        self.assertFalse(refused["ok"], refused)
        self.assertEqual(refused["code"], "DENIED_VECTOR_SWAP_INVALID", refused)
        still = json.loads(self._evidence_op("search", "[1.0, 0.0, 0.0]"))
        self.assertEqual([hit["chunk_id"] for hit in still], ["old_a", "old_b", "old_c"])

        # Real cutover: the funnel swaps in the replacement and ranks its rows correctly.
        self._build_replacement("evidence.db.new", [("new_d", [0.0, 0.0, 1.0]),
                                                    ("new_e", [0.1, 0.0, 0.99])])
        swapped = json.loads(self._evidence_op("swap", "evidence.db.new"))
        self.assertTrue(swapped["ok"], swapped)
        after = json.loads(self._evidence_op("search", "[0.0, 0.0, 1.0]"))
        self.assertEqual([hit["chunk_id"] for hit in after], ["new_d", "new_e"])
        self.assertTrue(pid_alive(pid), "the funnel daemon must survive its own cutover")
        self.assertFalse((Path(self.root) / "AI" / "db" / "vectors" / "evidence.db.new").exists(),
                         "the replacement file is consumed by the swap")

    def test_concurrent_ops_survive_a_live_swap(self):
        self._evidence_op("seed", json.dumps([["base", [1.0, 0.0, 0.0]]]))
        pid = self._live_pid()
        self.addCleanup(self._ensure_dead, pid)
        self._build_replacement("evidence.db.soak", [("soak_seed", [0.0, 1.0, 0.0])])
        env = dict(os.environ)
        env["KAIZEN_REPO_ROOT"] = str(self.root)
        proc = subprocess.run(
            [sys.executable, "-c", _SOAK_CLIENT, "evidence.db.soak"],
            capture_output=True, text=True, timeout=120, cwd=str(REPO_ROOT), env=env,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr or proc.stdout)
        summary = json.loads(proc.stdout.strip().splitlines()[-1])
        self.assertEqual(summary["errors"], [], summary)
        self.assertGreater(summary["ops"], 20, summary)
        self.assertGreater(summary["swapped_bytes"], 0, summary)
        self.assertTrue(pid_alive(pid), "the funnel daemon must survive the soak")


class ScanFunnelOwnershipTest(IsolatedDBTest):
    """K1's full scan against a REAL daemon: it stops the funnel it started, and only that one.

    The core-lane half of this proof (``tests/integrity_funnel_cases/scan_lifecycle``) replaces the
    process with an answering machine, which can show the ownership predicate and the wire handshake
    but not that the daemon actually dies and cleans up. That is what these two cases add, and it is
    why they are slow: a spawned interpreter, a real lifetime lock, and a real bounded exit.
    """

    def _runtime_dir(self) -> Path:
        return Path(self.root) / "AI" / "runtime" / "orchestration" / "vector" / "code-vectors"

    def _client(self, script: str) -> subprocess.CompletedProcess:
        env = dict(os.environ)
        env["KAIZEN_REPO_ROOT"] = str(self.root)
        return subprocess.run(
            [sys.executable, "-c", script],
            capture_output=True, text=True, timeout=60, cwd=str(REPO_ROOT), env=env,
        )

    def _seed_inventory_state(self) -> None:
        """Stage the Q11 precondition the shard leg reads before it opens the shard.

        ``scan_code_vector_shard_invariants`` reads ``verification_code_inventory_state`` row 1
        unconditionally once the shard file exists, and only a Q11 inventory apply ever inserts it
        (``code_line_audit_store.py:348-352``). A fresh K1 plane has the shard but not the row, so
        without this the scan never reaches the funnel at all. Written from a SEPARATE process for
        the same reason ``tests/test_schema._direct_sql`` does: the control database is stdlib
        sqlite3, and a separate process releases the Windows file handle deterministically.
        """
        script = (
            "import sqlite3, sys\n"
            "conn = sqlite3.connect(sys.argv[1])\n"
            "conn.execute('INSERT OR IGNORE INTO verification_code_inventory_state "
            "(state_id,inventory_revision,updated_at) VALUES (1,0,?)', ('2026-07-30T00:00:00+00:00',))\n"
            "conn.commit()\n"
            "conn.close()\n"
        )
        proc = subprocess.run(
            [sys.executable, "-c", script, str(Path(self.root) / "AI" / "db" / "kaizen.db")],
            capture_output=True, text=True, timeout=60,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr or proc.stdout)

    def _build_shard(self) -> None:
        """Create the code-vectors shard and stage the control facts the scan reads beside it."""
        self.addCleanup(self._release_funnel)
        proc = self._client(_CODE_START_CLIENT)
        self.assertEqual(proc.returncode, 0, proc.stderr or proc.stdout)
        self.assertTrue((Path(self.root) / "AI" / "db" / "vectors" / "code-vectors.db").is_file(),
                        "the funnel must create the shard on first open")
        self._seed_inventory_state()

    def _release_funnel(self) -> bool:
        """Best-effort: stop whatever holds code-vectors and wait for its identity to be retired.

        Registered as a cleanup by ``_build_shard`` so a failing assertion cannot leave a daemon
        holding ``funnel.lock``, which on Windows makes the throwaway plane undeletable.
        """
        self._client(_CODE_SHUTDOWN_CLIENT)
        pidfile = self._runtime_dir() / "funnel.json"
        deadline = time.monotonic() + 15.0
        while pidfile.exists() and time.monotonic() < deadline:
            time.sleep(0.2)
        return not pidfile.exists()

    def _stop_and_wait(self) -> None:
        self.assertTrue(self._release_funnel(), "the seed funnel did not clean up before the scan")

    def test_k1_full_scan_stops_and_verifies_the_funnel_it_started(self) -> None:
        """The plan's headline obligation, end to end through the CLI."""

        self._build_shard()
        self._stop_and_wait()

        rc, payload = self.kz("K1", "--integrity")
        self.assertEqual(rc, 0, payload)
        lifecycle = payload["integrity"]["funnel_lifecycle"]
        self.assertIs(lifecycle["started"], True, lifecycle)
        self.assertEqual(lifecycle["shutdown"], "authenticated", lifecycle)
        self.assertEqual(len(lifecycle["starts"]), 1, lifecycle)
        self.assertTrue(lifecycle["nonce"], lifecycle)
        self.assertGreater(int(lifecycle["pid"]), 0, lifecycle)
        # Exit and cleanup, claimed by the scan and re-confirmed here from outside it.
        self.assertIs(lifecycle["exited"], True, lifecycle)
        self.assertIs(lifecycle["verified"], True, lifecycle)
        self.assertFalse(pid_alive(int(lifecycle["pid"])), "the scan's own funnel outlived the scan")
        self.assertFalse((self._runtime_dir() / "funnel.json").exists(), "identity file left behind")
        self.assertFalse((self._runtime_dir() / "funnel.token").exists(), "token file left behind")
        self.assertIsNot(lifecycle["cleaned"]["registry_row"], False, lifecycle)

    def test_k1_full_scan_leaves_a_funnel_it_did_not_start_running(self) -> None:
        """The operator's own funnel must survive an integrity scan that merely borrowed it."""

        self._build_shard()
        pidfile = self._runtime_dir() / "funnel.json"
        self.assertTrue(pidfile.is_file(), "seed funnel did not publish an identity")
        pid = int(json.loads(pidfile.read_text(encoding="utf-8"))["pid"])
        self.assertTrue(pid_alive(pid))

        rc, payload = self.kz("K1", "--integrity")
        self.assertEqual(rc, 0, payload)
        lifecycle = payload["integrity"]["funnel_lifecycle"]
        self.assertIs(lifecycle["started"], False, lifecycle)
        self.assertEqual(lifecycle["shutdown"], "none", lifecycle)
        self.assertEqual(lifecycle["starts"], [], lifecycle)
        self.assertTrue(pid_alive(pid), "the scan stopped a funnel it did not start")
        self.assertTrue(pidfile.is_file(), "the scan retired an identity file it does not own")


if __name__ == "__main__":
    unittest.main()
