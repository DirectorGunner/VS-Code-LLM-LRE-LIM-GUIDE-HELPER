"""Q11 hands its reconcile effects to Q12's shard maintenance inline (plan task 5.2).

``apply_shard_maintenance`` (``code_vectors/maintenance.py:92``) had **zero callers** before this task:
complete, documented, funnel-routed code that nothing invoked, so Q12 shard maintenance never happened
at all. The effects it needs were computed and thrown away inside ``reconcile_inventory`` -- the local
``removed_line_ids`` and ``invalidated_file_ids`` sets and the ``revision_change`` flag -- and the two
control counts it also reads were computed nowhere in the repository.

These cases prove both halves. The effects half is a direct-API call in an isolated subprocess, because
the effects deliberately never reach the CLI payload: ``output.py:30`` serializes with no ``default=``
handler, so a set there is a hard ``TypeError``, and ``eligible_file_ids`` is every eligible file in the
database rather than only the churn. The wiring half drives the real Q11 CLI, because the apply's whole
point is to reach a shard in another process through the funnel, and only a real audit does that.

The apply is deliberately lossy -- the authority is the shard-side sweep, and a crash between the control
commit and the apply costs nothing but a later sweep -- so nothing here asserts durability or retry.
"""

from __future__ import annotations

import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from kaizen_components.denials import KaizenDenied

from tests._harness import REPO_ROOT, kaizen


WORK_ROOT = REPO_ROOT / "AI" / "work"
DEVROOT = REPO_ROOT.parent
ARC_043 = (
    "A code file should stay below a 500 code-line target and MUST stay below 800 code lines. "
    "Every nonblank line SHOULD contain at most 500 Unicode code points and MUST contain at most "
    "800 Unicode code points."
)
ARC_060 = (
    "A code file name and a directory name SHOULD stay at or below 32 characters and "
    "MUST stay at or below 64 characters."
)
CONFIGURATION = (
    'schema_version = 1\n\n[code_audit.filename_review]\nruntime = "llama.cpp"\n'
    'filename_gen_prompt = "Limit {arc_060_should}\\n<source>"\n'
)

# The seven keys the audit payload has always carried under "inventory". The effects must never widen
# this set: it is JSON-serialized verbatim by output.py.
PUBLISHED_INVENTORY_KEYS = {
    "added", "changed", "deleted", "full_scan", "inventory_revision", "moved", "rows",
}

# One reconcile through the real store API, reporting the effects the CLI payload deliberately drops.
# Run as a subprocess because paths.REPO_ROOT binds KAIZEN_REPO_ROOT at import time, so an in-process
# call would reconcile against whatever plane the test runner itself imported.
_EFFECTS_CLIENT = r'''
import json, sys
from pathlib import Path
from kaizen_components.code_line_audit_scan import audit_file, discover_code_files
from kaizen_components.code_line_audit_store import MAINTENANCE_EFFECTS, reconcile_inventory

workspace, devroot, checked_at = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3]
paths = discover_code_files(workspace, targets=(), additional_excludes=(), classification_summary={})
records = tuple(audit_file(path, devroot=devroot, checked_at=checked_at) for path in paths)
inventory = reconcile_inventory(
    records,
    workspace_prefix=workspace.relative_to(devroot).as_posix(),
    full_scan=True,
    checked_at=checked_at,
)
effects = inventory.pop(MAINTENANCE_EFFECTS)
print(json.dumps({
    "published_keys": sorted(inventory),
    "effect_keys": sorted(effects),
    "types": {key: type(value).__name__ for key, value in effects.items()},
    "removed_line_ids": sorted(effects["removed_line_ids"]),
    "invalidated_file_ids": sorted(effects["invalidated_file_ids"]),
    "interrupt": effects["interrupt"],
    "checked_at": effects["checked_at"],
    "eligible_file_ids": sorted(effects["eligible_file_ids"]),
    "nonblank_line_count": effects["nonblank_line_count"],
}))
'''

_SHUTDOWN_CLIENT = r'''
from kaizen_components import vector_store
print("stopped" if vector_store.shutdown("code-vectors") else "no-funnel")
'''


class _InlineMaintenanceFixture:
    """An isolated Q11 plane whose temp root survives a leaked funnel handle.

    ``shutil.rmtree(ignore_errors=True)`` rather than ``TemporaryDirectory.cleanup``: a funnel that
    outlived its audit holds the shard and ``funnel.lock`` open, and on Windows ``cleanup()`` raises on
    a locked file -- which would turn a vector-plane hiccup into a core-lane error for every agent
    sharing this module.
    """

    def _plane(self, *sources: tuple[str, str]) -> None:
        root = Path(tempfile.mkdtemp(dir=WORK_ROOT, prefix="q11-maint-"))
        self.addCleanup(shutil.rmtree, root, ignore_errors=True)
        self.workspace = root / "project"
        (self.workspace / "docs").mkdir(parents=True)
        (self.workspace / "docs" / "ARCHITECTURE_main.html").write_text(
            f'<ol><li id="ARC-043">{ARC_043}</li><li id="ARC-060">{ARC_060}</li></ol>', encoding="utf-8",
        )
        (self.workspace / "configuration.toml").write_text(CONFIGURATION, encoding="utf-8")
        for name, text in sources:
            (self.workspace / name).write_text(text, encoding="utf-8")
        self.environment = {"DEVROOT": str(DEVROOT)}
        self.database = self.workspace / "AI" / "db" / "kaizen.db"
        rc, payload = kaizen(self.workspace, "K1", env=self.environment)
        self.assertEqual(rc, 0, payload)

    def _q11(self, *args: str) -> tuple[int, dict[str, object]]:
        return kaizen(self.workspace, "Q11", *args, env=self.environment, timeout=180)

    def _control(self, sql: str, params: tuple[object, ...] = ()) -> list[tuple[object, ...]]:
        connection = sqlite3.connect(str(self.database))
        try:
            rows = connection.execute(sql, params).fetchall()
            connection.commit()
            return rows
        finally:
            connection.close()

    def _client(self, script: str, *args: str) -> subprocess.CompletedProcess:
        environment = dict(os.environ)
        environment["KAIZEN_REPO_ROOT"] = str(self.workspace)
        environment.update(self.environment)
        return subprocess.run(
            [sys.executable, "-c", script, *args],
            capture_output=True, text=True, encoding="utf-8", timeout=120,
            cwd=str(REPO_ROOT), env=environment,
        )


class InlineShardMaintenancePart(_InlineMaintenanceFixture):
    """The fast half: the effects contract, the clean skip, and the ARC-066 degrade."""

    def test_reconcile_returns_the_six_effects_shard_maintenance_reads(self) -> None:
        """Every key ``maintenance.py`` reads is present, correctly typed, and correctly valued."""

        self._plane(("main.py", "value = 1\n"), ("extra.py", "left = 1\n\nright = 2\n"))
        first = self._client(_EFFECTS_CLIENT, str(self.workspace), str(DEVROOT), "2026-07-31T00:00:00+00:00")
        self.assertEqual(first.returncode, 0, first.stderr or first.stdout)
        seeded = json.loads(first.stdout.strip().splitlines()[-1])

        # The JSON-facing half of the contract is unchanged: exactly the seven published keys.
        self.assertEqual(set(seeded["published_keys"]), PUBLISHED_INVENTORY_KEYS, seeded)
        self.assertEqual(
            set(seeded["effect_keys"]),
            {"removed_line_ids", "invalidated_file_ids", "interrupt", "checked_at",
             "eligible_file_ids", "nonblank_line_count"},
            seeded,
        )
        self.assertEqual(
            seeded["types"],
            {"removed_line_ids": "set", "invalidated_file_ids": "set", "eligible_file_ids": "set",
             "interrupt": "bool", "checked_at": "str", "nonblank_line_count": "int"},
            seeded,
        )
        # A first scan adds files and issues line ids; it retires none and invalidates none.
        self.assertEqual(seeded["removed_line_ids"], [], seeded)
        self.assertEqual(seeded["invalidated_file_ids"], [], seeded)
        self.assertIs(seeded["interrupt"], True, seeded)
        self.assertEqual(seeded["checked_at"], "2026-07-31T00:00:00+00:00", seeded)
        eligible = self._control(
            "SELECT f.file_id FROM verification_code_files f WHERE EXISTS "
            "(SELECT 1 FROM verification_code_lines l WHERE l.file_id=f.file_id AND l.is_blank=0)"
        )
        nonblank = self._control("SELECT COUNT(*) FROM verification_code_lines WHERE is_blank=0")
        self.assertEqual(seeded["eligible_file_ids"], sorted(int(row[0]) for row in eligible), seeded)
        self.assertEqual(seeded["nonblank_line_count"], int(nonblank[0][0]), seeded)
        self.assertGreater(seeded["nonblank_line_count"], 0, seeded)

        # Rewriting one file retires exactly its old line ids and invalidates exactly that file.
        doomed = int(self._control(
            "SELECT file_id FROM verification_code_files WHERE filename='extra.py'"
        )[0][0])
        retired = sorted(int(row[0]) for row in self._control(
            "SELECT line_id FROM verification_code_lines WHERE file_id=?", (doomed,)
        ))
        (self.workspace / "extra.py").write_text("only = 3\n", encoding="utf-8")
        second = self._client(_EFFECTS_CLIENT, str(self.workspace), str(DEVROOT), "2026-07-31T00:00:01+00:00")
        self.assertEqual(second.returncode, 0, second.stderr or second.stdout)
        changed = json.loads(second.stdout.strip().splitlines()[-1])
        surviving = {int(row[0]) for row in self._control(
            "SELECT line_id FROM verification_code_lines WHERE file_id=?", (doomed,)
        )}
        self.assertEqual(changed["invalidated_file_ids"], [doomed], changed)
        self.assertTrue(set(changed["removed_line_ids"]) <= set(retired), changed)
        self.assertTrue(set(changed["removed_line_ids"]).isdisjoint(surviving), changed)
        self.assertIs(changed["interrupt"], True, changed)
        self.assertEqual(changed["checked_at"], "2026-07-31T00:00:01+00:00", changed)

    def test_audit_without_a_shard_skips_maintenance_and_starts_no_funnel(self) -> None:
        """A never-created shard is a silent clean skip: no vectors exist, so nothing to maintain."""

        self._plane(("main.py", "value = 1\n"))
        rc, payload = self._q11("--action", "audit")
        self.assertEqual(rc, 0, payload)
        self.assertIs(payload["complete"], True, payload)
        maintenance = payload["shard_maintenance"]
        self.assertIsNone(maintenance["degraded"], maintenance)
        self.assertIs(maintenance["funnel_lifecycle"]["started"], False, maintenance)
        self.assertEqual(maintenance["funnel_lifecycle"]["starts"], [], maintenance)
        self.assertEqual(maintenance["funnel_lifecycle"]["shutdown"], "none", maintenance)
        # The effects must not have widened the published inventory dict, and must not be in it.
        self.assertEqual(set(payload["inventory"]), PUBLISHED_INVENTORY_KEYS, payload["inventory"])
        self.assertFalse(
            (self.workspace / "AI" / "db" / "vectors" / "code-vectors.db").exists(),
            "a fresh workspace stood up a shard it had no vectors for",
        )
        self.assertFalse(
            (self.workspace / "AI" / "work" / "orchestration" / "vector" / "code-vectors").exists(),
            "a fresh workspace spawned a funnel it had no shard for",
        )

    def test_derived_state_fault_degrades_without_failing_the_audit(self) -> None:
        """ARC-066: a derived-state fault MUST NOT block the healthy record-plane audit."""

        self._plane(("main.py", "value = 1\n"))
        rc, first = self._q11("--action", "audit")
        self.assertEqual(rc, 0, first)
        self._control("DELETE FROM vector_corpora WHERE corpus_id='code-vectors'")
        (self.workspace / "main.py").write_text("value = 2\n", encoding="utf-8")

        rc, payload = self._q11("--action", "audit")
        self.assertEqual(rc, 0, payload)
        self.assertIs(payload["complete"], True, payload)
        self.assertEqual(payload["inventory"]["changed"], 1, payload["inventory"])
        degraded = payload["shard_maintenance"]["degraded"]
        self.assertIsInstance(degraded, str)
        self.assertIn("DENIED_VECTOR_CORPUS_UNKNOWN", degraded)
        self.assertIs(payload["shard_maintenance"]["funnel_lifecycle"]["started"], False, payload)
        # The record plane still landed the reconcile the vector plane could not follow.
        self.assertEqual(
            self._control("SELECT state FROM verification_code_audit_runs WHERE run_id=?",
                          (payload["run_id"],)),
            [("complete",)],
        )


class ShardMaintenanceDenialFieldPart:
    """The apply-leg denial handler must produce its degrade string, not raise.

    ``apply_shard_maintenance`` has two ``except KaizenDenied`` legs. The registry leg is covered by
    ``test_derived_state_fault_degrades_without_failing_the_audit`` above, which reaches it by deleting
    the corpus row. The apply leg -- the one that fires when the shard write itself denies -- was reached
    by nothing, and read ``denied.details`` where ``KaizenDenied`` declares ``fields`` (``denials.py:14``).
    So a denial there raised ``AttributeError`` out of the very handler written to absorb it, and the
    degrade string ARC-066 requires was never produced. The same one-word mistake was found and fixed
    independently in ``vector_funnel.py`` (task 3.7) and avoided in ``reconcile_derived`` (task 5.4);
    this leg survived because task 5.2 owned the file and task 5.4 could only observe it.

    Plan task 6.2 moved the write onto the typed ``vector/maintenance-apply`` operation. The seam this
    breaks moved with it; the handler under test did not.
    """

    def test_a_shard_write_denial_returns_the_degrade_string(self) -> None:
        from kaizen_components import vector_store
        from kaizen_components.code_vectors import maintenance

        effects = {
            "removed_line_ids": [1, 2],
            "invalidated_file_ids": [],
            "interrupt": False,
            "checked_at": "2026-07-31T00:00:00+00:00",
            "eligible_file_ids": [],
            "nonblank_line_count": 0,
        }
        denial = KaizenDenied("DENIED_VECTOR_TABLE_WRITE", {"error": "shard is read-only"})

        def deny(*_args: object, **_kwargs: object) -> None:
            raise denial

        # apply_shard_maintenance imports these inside the function body, so patch them at source.
        from kaizen_components import vector_registry

        with mock.patch.object(vector_registry, "shard_file", return_value=_AlwaysFile()), \
             mock.patch.object(vector_registry, "corpus_row", return_value={}), \
             mock.patch.object(vector_store, "maintenance_apply", deny):
            degraded = maintenance.apply_shard_maintenance(effects)

        self.assertIsInstance(degraded, str, "the apply leg raised instead of degrading")
        self.assertIn("DENIED_VECTOR_TABLE_WRITE", degraded)
        self.assertIn("shard is read-only", degraded)


class _AlwaysFile:
    """Stand in for the shard path so the registry leg passes and the apply leg is reached."""

    def is_file(self) -> bool:
        return True


class ShardMaintenanceThroughFunnelPart(_InlineMaintenanceFixture):
    """The end-to-end half: a real deletion prunes a real shard through a real funnel daemon."""

    PROFILE_SHA = "a" * 64
    STAMP = "2026-07-31T00:00:00+00:00"

    def _runtime_dir(self) -> Path:
        return self.workspace / "AI" / "work" / "orchestration" / "vector" / "code-vectors"

    def _stop_funnel(self) -> None:
        """Hard teardown guard: a survivor holds the shard and blocks the temp-root removal."""
        self._client(_SHUTDOWN_CLIENT)
        identity = self._runtime_dir() / "funnel.json"
        deadline = time.monotonic() + 15.0
        while identity.exists() and time.monotonic() < deadline:
            time.sleep(0.2)

    def _seed_shard(self, file_ids: list[int], line_ids: list[int]) -> Path:
        """Build the shard with plain sqlite3 before any funnel exists.

        sqlite3 rather than pyturso: ``vector_funnel.py:489`` records that pyturso never releases a
        closed connection's Windows file handle, so seeding through it would leave this process holding
        the very shard the audit's funnel must open.

        ``source_sha256`` is the file's REAL control hash rather than a placeholder. It used to be a
        constant that matched no control row, which was invisible while the inline apply was the only
        consumer -- it reads ``invalidated_file_ids`` and never compares hashes. Task 5.4's audit-end
        sweep does compare them, and correctly converged the "surviving" file away, because a status
        row disagreeing with control is stale by definition (``integrity.py:228-229``). The fixture
        was asserting that a genuinely stale row survives; seeding the true hash makes the survivor
        genuinely healthy, which is what the case means.
        """
        from kaizen_components.code_vectors.shard_schema import ensure_shard_schema, pack_f32

        control_sha = {
            int(row[0]): str(row[1])
            for row in self._control("SELECT file_id,content_sha256 FROM verification_code_files")
        }
        shard = self.workspace / "AI" / "db" / "vectors" / "code-vectors.db"
        shard.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(str(shard))
        try:
            ensure_shard_schema(connection, "code")
            for scope in ("file", "line"):
                connection.execute(
                    f"INSERT INTO code_vector_{scope}_profiles (profile_key,profile_id,generator_id,"
                    "generator_revision,dimensions,storage_type,context_policy,distance_metric,"
                    "generator_config_json,profile_sha256,state,expected_vector_count,"
                    "committed_vector_count,created_at,updated_at) "
                    "VALUES (1,?,'seed','r1',4,'float32','whole-file','cosine','{}',?,'active',99,0,?,?)",
                    (f"{scope}-seed", self.PROFILE_SHA, self.STAMP, self.STAMP),
                )
            for file_id in file_ids:
                connection.execute(
                    "INSERT INTO code_vector_file_f32 (profile_key,file_id,vector) VALUES (1,?,?)",
                    (file_id, pack_f32([1.0, 0.0, 0.0, 0.0])),
                )
                connection.execute(
                    "INSERT INTO code_vector_file_status (profile_key,file_id,source_sha256,"
                    "token_count,context_limit,state,last_checked) VALUES (1,?,?,10,32768,'ready',?)",
                    (file_id, control_sha[file_id], self.STAMP),
                )
            for line_id in line_ids:
                connection.execute(
                    "INSERT INTO code_vector_line_f32 (profile_key,line_id,vector) VALUES (1,?,?)",
                    (line_id, pack_f32([0.0, 1.0, 0.0, 0.0])),
                )
            connection.execute(
                "UPDATE code_vector_build_control SET state='building',file_profile_key=1,"
                "line_profile_key=1,fenced_inventory_revision=1,lease_token='seed-lease',"
                "started_at=?,heartbeat_at=?,lease_expires_at=?,updated_at=? WHERE control_id=1",
                (self.STAMP, self.STAMP, "2099-01-01T00:00:00+00:00", self.STAMP),
            )
            connection.commit()
        finally:
            connection.close()
        return shard

    def _shard_rows(self, shard: Path, sql: str) -> list[tuple[object, ...]]:
        connection = sqlite3.connect(str(shard))
        try:
            return connection.execute(sql).fetchall()
        finally:
            connection.close()

    def test_deleted_file_is_pruned_from_the_shard_and_the_funnel_is_retired(self) -> None:
        self._plane(("main.py", "kept = 1\n"), ("doomed.py", "gone = 1\n\nalso_gone = 2\n"))
        self.addCleanup(self._stop_funnel)
        rc, first = self._q11("--action", "audit")
        self.assertEqual(rc, 0, first)

        doomed_id = int(self._control(
            "SELECT file_id FROM verification_code_files WHERE filename='doomed.py'")[0][0])
        kept_id = int(self._control(
            "SELECT file_id FROM verification_code_files WHERE filename='main.py'")[0][0])
        doomed_lines = sorted(int(row[0]) for row in self._control(
            "SELECT line_id FROM verification_code_lines WHERE file_id=? AND is_blank=0", (doomed_id,)))
        kept_lines = sorted(int(row[0]) for row in self._control(
            "SELECT line_id FROM verification_code_lines WHERE file_id=? AND is_blank=0", (kept_id,)))
        self.assertTrue(doomed_lines and kept_lines)
        shard = self._seed_shard([doomed_id, kept_id], doomed_lines + kept_lines)

        (self.workspace / "doomed.py").unlink()
        rc, payload = self._q11("--action", "audit")
        self.assertEqual(rc, 0, payload)
        self.assertEqual(payload["inventory"]["deleted"], 1, payload["inventory"])
        maintenance = payload["shard_maintenance"]
        self.assertIsNone(maintenance["degraded"], maintenance)

        # The retired line ids and the invalidated file are gone from the shard; the survivors are not.
        remaining_lines = {int(row[0]) for row in self._shard_rows(
            shard, "SELECT line_id FROM code_vector_line_f32")}
        remaining_files = {int(row[0]) for row in self._shard_rows(
            shard, "SELECT file_id FROM code_vector_file_f32")}
        remaining_status = {int(row[0]) for row in self._shard_rows(
            shard, "SELECT file_id FROM code_vector_file_status")}
        self.assertTrue(remaining_lines.isdisjoint(doomed_lines), remaining_lines)
        self.assertEqual(remaining_lines, set(kept_lines), remaining_lines)
        self.assertEqual(remaining_files, {kept_id}, remaining_files)
        self.assertEqual(remaining_status, {kept_id}, remaining_status)

        # The build-control interrupt marker: the fenced revision the running build held is stale.
        self.assertEqual(
            self._shard_rows(shard, "SELECT state,last_error_code,lease_token "
                                    "FROM code_vector_build_control WHERE control_id=1"),
            [("interrupted", "INVENTORY_CHANGED", None)],
        )
        # The profile counts refreshed from the two control facts nothing computed before this task.
        # Both are whole-corpus and read from the control database here, not from this test's own
        # fixture: `configuration.toml` is eligible too and was never vectored, so `expected` exceeds
        # `committed` -- which is the shortfall the expectation exists to expose.
        nonblank = int(self._control(
            "SELECT COUNT(*) FROM verification_code_lines WHERE is_blank=0")[0][0])
        eligible = len(self._control(
            "SELECT f.file_id FROM verification_code_files f WHERE EXISTS "
            "(SELECT 1 FROM verification_code_lines l WHERE l.file_id=f.file_id AND l.is_blank=0)"))
        self.assertEqual(
            self._shard_rows(shard, "SELECT expected_vector_count,committed_vector_count "
                                    "FROM code_vector_line_profiles WHERE profile_key=1"),
            [(nonblank, len(kept_lines))],
        )
        self.assertEqual(
            self._shard_rows(shard, "SELECT expected_vector_count,committed_vector_count "
                                    "FROM code_vector_file_profiles WHERE profile_key=1"),
            [(eligible, 1)],
        )
        self.assertGreater(eligible, 1, "the fixture no longer exposes an unvectored eligible file")

        # ARC-063's duty, carried voluntarily: the audit started the funnel, so it must prove it went.
        from kaizen_components.orchestration.children import pid_alive

        lifecycle = maintenance["funnel_lifecycle"]
        self.assertIs(lifecycle["started"], True, lifecycle)
        self.assertEqual(lifecycle["shutdown"], "authenticated", lifecycle)
        self.assertEqual(len(lifecycle["starts"]), 1, lifecycle)
        self.assertIs(lifecycle["exited"], True, lifecycle)
        self.assertIs(lifecycle["verified"], True, lifecycle)
        self.assertFalse(pid_alive(int(lifecycle["pid"])), "the audit's own funnel outlived the audit")
        self.assertFalse((self._runtime_dir() / "funnel.json").exists(), "identity file left behind")
        self.assertFalse((self._runtime_dir() / "funnel.token").exists(), "token file left behind")
