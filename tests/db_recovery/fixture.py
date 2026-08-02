"""A manifest-v2 backup assembled in process, with no daemon, no funnel, and no subprocess.

The slow-lane proofs in ``tests/test_db_backup.py`` build their backup by running the real ``K1``
then ``K3`` through ``tests._harness.kaizen`` -- a subprocess per call, a real funnel probe per
shard. That is the right shape for the drill matrix and the wrong shape for the ``core`` lane, whose
job (memo line 833) is the cheap deterministic half: logic over fixture inputs, run on every push.

So the backup directory is staged here instead. The control database comes from the task 0.4 factory
``tests/_fixture_isolation.control_db_fixture``, which is a real stamped control database built from
the engine's own DDL, so a schema classification asserted against it is a fact about this engine and
not a restatement of the fixture. The manifest is written exactly the way
``database_lifecycle/backup_snapshot.write_manifest`` writes it -- ``indent=2`` plus a trailing
newline, and a detached ``.sha256`` beside it -- because the restore path admits a manifest only
after that detached hash recomputes.

Nothing here reaches the live plane. ``temp_test_root`` yields a throwaway root resolved through the
platform temp link, every path is put through ``guard_path`` before it is created, and every planning
entry point takes its roots from ``RestoreTargets.from_repo_root(self.root)`` rather than from
``paths.DB_PATH``. Two consequences of that isolation are load-bearing for this lane: the workspace
has no supervisor pidfile and no ``AI/runtime/orchestration/vector`` directory, so ``process_absence``
answers "absent" from a stat alone and never opens a lock, spawns anything, or reaches the funnel.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import sqlite3
from contextlib import ExitStack
from pathlib import Path
from typing import Any, Iterable

from tests._fixture_isolation import control_db_fixture, guard_path, temp_test_root

# Restated rather than imported from ``db_recovery.verification``: a fixture that took its expected
# filenames from the module under test could not detect that module renaming them.
MANIFEST_NAME = "backup-manifest.json"
DETACHED_NAME = "backup-manifest.json.sha256"

CONTROL_NAME = "kaizen.db"
STAMP = "20260101T000000Z"


class RestoreFixtureMixin:
    """A throwaway workspace, a stamped control database, and a hand-built backup over it."""

    def setUp(self) -> None:
        super().setUp()
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.root: Path = stack.enter_context(temp_test_root("kaizen-restore-"))
        self.backups: Path = self.guarded("AI", "db", "backups")
        self.backups.mkdir(parents=True)

    # -- paths and entry points ----------------------------------------------------------------

    def guarded(self, *parts: str) -> Path:
        """A path inside this test's root, refused by the task 0.4 guard if it ever is not."""
        return guard_path(self.root.joinpath(*parts), test_root=self.root)

    def targets(self):
        from kaizen_components.db_recovery.planning import RestoreTargets

        return RestoreTargets.from_repo_root(self.root)

    def plan(self, raw: object) -> dict[str, Any]:
        from kaizen_components.db_recovery import planning

        return planning.plan_restore(raw, targets=self.targets())

    def denied(self, raw: object):
        """Plan and return the refusal, failing if the plan was instead produced."""
        from kaizen_components.denials import KaizenDenied

        with self.assertRaises(KaizenDenied) as caught:
            self.plan(raw)
        return caught.exception

    # -- fixture construction ------------------------------------------------------------------

    def control_db(self, relative: str = "AI/db/control-source.db") -> Path:
        """A real stamped control database, built from the engine's DDL, outside the live plane."""
        path = self.guarded(*Path(relative).parts)
        path.parent.mkdir(parents=True, exist_ok=True)
        return control_db_fixture(self.root, relative)

    def restamp(self, database: Path, **columns: object) -> None:
        """Rewrite the ``schema_version`` stamp of a control database in place, on the stdlib driver.

        stdlib rather than pyturso for the reason ``tests/test_schema.py:14-21`` records: pyturso
        stamps header bytes 18/19 as 255/255 and stdlib then refuses the file. The restore path reads
        every database through stdlib ``sqlite3``, so the fixture must write it the same way.
        """
        assignments = ", ".join(f"{name} = ?" for name in columns)
        conn = sqlite3.connect(str(database), timeout=5.0, isolation_level=None)
        try:
            conn.execute(
                f"UPDATE schema_version SET {assignments} WHERE id = 'current'",
                tuple(columns.values()),
            )
        finally:
            conn.close()

    def set_shard_path(self, database: Path, corpus_id: str, shard_path: str) -> None:
        """Point a registered corpus at a different shard path -- untrusted input to the planner."""
        conn = sqlite3.connect(str(database), timeout=5.0, isolation_level=None)
        try:
            conn.execute(
                "UPDATE vector_corpora SET shard_path = ? WHERE corpus_id = ?",
                (shard_path, corpus_id),
            )
        finally:
            conn.close()

    def shard_db(self, relative: str, value: str = "kept") -> Path:
        """A small but genuinely valid SQLite shard, so ``PRAGMA integrity_check`` answers ``ok``.

        Deliberately not ``shard_db_fixture``: that builds through pyturso, and nothing in the plan
        reads a shard's contents -- a shard is hashed and integrity-checked, never queried. A real
        shard schema here would cost a second driver for no additional proof.
        """
        path = self.guarded(*Path(relative).parts)
        path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(path), timeout=5.0, isolation_level=None)
        try:
            conn.execute("CREATE TABLE probe(id INTEGER PRIMARY KEY, value TEXT)")
            conn.execute("INSERT INTO probe(value) VALUES (?)", (value,))
        finally:
            conn.close()
        return path

    def entry(self, path: Path, **extra: object) -> dict[str, Any]:
        """One manifest file record, in ``backup_snapshot.file_entry``'s shape."""
        return {
            "path": path.resolve().relative_to(self.root).as_posix(),
            "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            "bytes": path.stat().st_size,
            **extra,
        }

    def manifest_for(self, backup_dir: Path, files: list[dict[str, Any]],
                     **overrides: Any) -> dict[str, Any]:
        """Manifest v2 as ``queries_and_integrity.backup_db`` assembles it."""
        control = next((item for item in files if item.get("role") == "control"), None)
        manifest: dict[str, Any] = {
            "version": 2,
            "created_at": "2026-01-01T00:00:00+00:00",
            "tool_version": "2.4a-fixture",
            "source_commit": None,
            "source_db": "AI/db/kaizen.db",
            "backup_dir": backup_dir.resolve().relative_to(self.root).as_posix(),
            "control": (
                {key: control[key] for key in ("path", "sha256", "bytes")} | {"classification": "clean"}
                if control is not None else None
            ),
            "schema": {"schema_version": None, "migration_id": None},
            "files": files,
            "shards_omitted": [],
        }
        manifest.update(overrides)
        return manifest

    def write_manifest(self, backup_dir: Path, manifest: object, *, detach: bool = True) -> str:
        """Write the manifest bytes and its detached hash the way the backup writer does."""
        raw = (json.dumps(manifest, indent=2) + "\n").encode("utf-8")
        return self.write_manifest_bytes(backup_dir, raw, detach=detach)

    def write_manifest_bytes(self, backup_dir: Path, raw: bytes, *, detach: bool = True) -> str:
        """Write exact manifest bytes, so a test can control byte layout as well as content."""
        (backup_dir / MANIFEST_NAME).write_bytes(raw)
        digest = hashlib.sha256(raw).hexdigest()
        if detach:
            (backup_dir / DETACHED_NAME).write_text(digest + "\n", encoding="utf-8")
        return digest

    def backup(self, *, stamp: str = STAMP, control: Path | None = None,
               shards: Iterable[tuple[str, Path]] = (), **overrides: Any) -> Path:
        """Stage one backup directory: copy the databases in, then describe them in a manifest.

        Returns the backup directory. ``shards`` is ``(corpus_id, source)`` pairs; the copy keeps the
        source filename, which is what a restore matches a registered corpus against.
        """
        backup_dir = self.guarded("AI", "db", "backups", stamp)
        backup_dir.mkdir(parents=True)
        source = control if control is not None else self.control_db()
        shutil.copy2(source, backup_dir / CONTROL_NAME)
        files = [self.entry(backup_dir / CONTROL_NAME, role="control", snapshot="vacuum")]
        for corpus_id, shard_source in shards:
            copied = backup_dir / Path(shard_source).name
            shutil.copy2(shard_source, copied)
            files.append(self.entry(copied, role="shard", snapshot="locked-copy", corpus_id=corpus_id))
        self.write_manifest(backup_dir, self.manifest_for(backup_dir, files, **overrides))
        return backup_dir

    # -- mutation helpers ----------------------------------------------------------------------

    def append_bytes(self, path: Path, payload: bytes = b"tamper") -> None:
        """Change a file's content without changing whether it is a file -- a pure hash mismatch."""
        with path.open("ab") as handle:
            handle.write(payload)

    def damage_database(self, path: Path) -> str:
        """Corrupt a database in place and return the fault SQLite reports; nothing has hashed it yet.

        The ordering is the whole point. Everything that describes this file afterwards -- the copy
        into a backup directory and the manifest entry over it -- sees the damaged bytes, so the
        manifest records this file's true SHA-256 and the content gate passes. Nothing but
        ``PRAGMA integrity_check`` is then in a position to refuse it. That state is reachable in
        production rather than contrived: a malformed control database is the usual reason a backup
        is being taken, and K3 is required to take it.

        A page is searched for rather than named, because which page carries which b-tree moves
        whenever the engine's DDL grows. The search runs from the end of the file so page 1 and the
        schema root are untouched, and it accepts a page only when the stamp still reads -- so the
        plan's schema classification stays ``current`` and the integrity check is the ONLY gate
        standing between the backup and an applicable plan.

        Probed on the stdlib driver directly rather than through ``db_recovery.verification``: a
        fixture that asked the module under test whether its own corruption worked could be talked
        out of corrupting anything by a defect in that module.
        """
        original = path.read_bytes()
        declared = int.from_bytes(original[16:18], "big")
        page_size = 65536 if declared == 1 else declared
        total = len(original) // page_size
        for page in range(total, max(total - 8, 1), -1):
            damaged = bytearray(original)
            start = (page - 1) * page_size
            damaged[start:start + page_size] = bytes(page_size)
            path.write_bytes(bytes(damaged))
            verdict = self._integrity(path)
            stamp = self._probe(path, "SELECT schema_version FROM schema_version WHERE id = 'current'")
            if verdict != "ok" and stamp is not None:
                return verdict
        path.write_bytes(original)
        raise AssertionError("no page of this database damages it while leaving its stamp readable")

    @staticmethod
    def _open_immutable(path: Path) -> sqlite3.Connection:
        """Read-only, non-materialising open.

        ``immutable=1`` for the reason ``verification.open_immutable`` documents: a plain read-only
        open of a WAL database creates ``-wal``/``-shm`` beside it, and a fixture that left sidecars
        next to the file it corrupted would change what the test under it is measuring.
        """
        return sqlite3.connect(
            f"{path.absolute().as_uri()}?mode=ro&immutable=1",
            timeout=5.0, isolation_level=None, uri=True,
        )

    @classmethod
    def _integrity(cls, path: Path) -> str:
        """The integrity verdict, in both of the shapes SQLite answers a zeroed page in.

        Which shape arrives is a property of the SQLite build rather than of the damage. Measured on
        this fixture's own control database, zeroing page 218 makes 3.49.1 RETURN a row reading
        ``*** in database main *** / tree 218 page 218: btreeinitpage() returns error code 11``,
        while 3.45.1 RAISES ``database disk image is malformed`` from the identical bytes.
        ``verification.integrity_of`` already answers both with one string -- ``str(error)[:200]``
        for the raising shape -- so this restates that rule rather than a narrower one. A fixture
        that accepted only the returned shape reported "no page damages it" on the older library
        and corrupted nothing, while the shipped gate it exists to prove was working perfectly.
        """
        try:
            conn = cls._open_immutable(path)
            try:
                row = conn.execute("PRAGMA integrity_check").fetchone()
            finally:
                conn.close()
        except sqlite3.Error as error:
            return str(error)[:200]
        return str(row[0]).lower() if row else "no integrity_check result"

    @classmethod
    def _probe(cls, path: Path, sql: str) -> str | None:
        """First column of ``sql`` against an immutable open, or ``None`` when SQLite refuses."""
        try:
            conn = cls._open_immutable(path)
            try:
                row = conn.execute(sql).fetchone()
            finally:
                conn.close()
        except sqlite3.Error:
            return None
        return None if row is None else str(row[0]).lower()

    def reread_manifest(self, backup_dir: Path) -> dict[str, Any]:
        return json.loads((backup_dir / MANIFEST_NAME).read_text(encoding="utf-8"))

    # -- assertions ----------------------------------------------------------------------------

    def tree(self) -> set[str]:
        return {path.relative_to(self.root).as_posix() for path in self.root.rglob("*")}

    def blocker_codes(self, plan: dict[str, Any]) -> list[str]:
        return [item["code"] for item in plan["blockers"]]

    def disposition(self, plan: dict[str, Any], corpus_id: str) -> dict[str, Any]:
        return next(item for item in plan["shards"] if item["corpus_id"] == corpus_id)

    def assert_no_process_artefacts(self) -> None:
        """No lock, identity, or socket file exists -- the plan reached no funnel and no daemon.

        ``process_absence.funnel_absence`` probes the lifetime lock only where one already exists,
        precisely so planning creates nothing; this is the assertion that keeps that true.
        """
        names = {"funnel.lock", "funnel.json", "funnel.pid", "control.addr", "control.sock",
                 "supervisor.pid"}
        found = sorted(str(path) for path in self.root.rglob("*") if path.name in names)
        self.assertEqual(found, [], "planning must not create or claim any process artefact")


def shuffled_deep(value: Any) -> Any:
    """The same data with every mapping's insertion order reversed, recursively.

    Reversal rather than a random shuffle so the fixture is deterministic, and recursive rather than
    top-level only because ``json.dumps(sort_keys=True)`` sorts at every depth -- a hash that ignored
    order only at the top level would pass a top-level-only check while still being order-sensitive.
    """
    if isinstance(value, dict):
        return {key: shuffled_deep(item) for key, item in reversed(list(value.items()))}
    if isinstance(value, list):
        return [shuffled_deep(item) for item in value]
    return value


def separator_variants(path: str) -> list[str]:
    """Spellings of one path that differ only in separator, and on Windows also in case."""
    variants = [path, path.replace(os.sep, "/")]
    if os.name == "nt":
        variants.extend([path.replace("/", "\\"), path.upper(), path.lower()])
    return variants
