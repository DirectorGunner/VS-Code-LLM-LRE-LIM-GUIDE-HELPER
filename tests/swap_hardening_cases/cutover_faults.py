"""Plan task 6.4 (CODEX V-05): the two funnel operations that move a shard FILE, hardened.

``vector/snapshot`` and ``vector/swap`` survived task 6.3's removal of the SQL-bearing surface, so
ARC-064's first sentence still binds them — "an exact typed operation with a versioned parameter
schema and bounded request and response size" — and ARC-054 binds the cutover itself: "the funnel
itself MUST perform the swap — quiesce, close, replace, reopen, invalidate."

V-05's proof obligation is stated as an outcome rather than a mechanism: "live snapshot, idle
shutdown, replacement failure, retired-file cleanup, and Windows handle lag preserve one usable
owner and recoverable artifacts". Each class below takes one clause of it.

Two design facts the assertions rest on, both verified by execution rather than by reading a
comment:

* pyturso 0.6.1 parses ``VACUUM INTO`` only with a **string literal** path — ``VACUUM INTO ?`` and
  ``VACUUM INTO :name`` are both ``Parse error: VACUUM INTO requires a string literal path``. So a
  bound parameter cannot keep the caller's name out of the statement; the only construction that
  can is for the funnel to name the statement's destination itself and rename the verified result
  into place afterwards.
* pyturso 0.6.1 never releases a closed connection's Windows file handle, which is why the cutover
  renames instead of replacing, and why the process that retires a shard is the one process that can
  never unlink it. The sweep therefore belongs at the START of the next funnel, and P-04 rules that
  the pin does not move and the workaround is retained regardless.

These are in-process ``FunnelService`` cases over a throwaway shard, so they run in the ``core``
lane. The daemon-level companions — a real spawned funnel performing a live cutover under concurrent
load — stay in ``tests/test_vector_funnel_lifecycle.py``, which is ``slow``.
"""

from __future__ import annotations

import hashlib
import os
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

from kaizen_components import vector_funnel, vector_funnel_files
from kaizen_components.vector_funnel import (
    FUNNEL_PROTOCOL,
    MUTATION_SCHEMA_VERSION,
    READ_SCHEMA_VERSION,
    FunnelService,
)
from tests._crash_seams import SimulatedCrash, swap_interruption
from tests._fixture_isolation import (
    assert_no_violations,
    clear_violations,
    guard_path,
    temp_test_root,
)

CORPUS_ID = "evidence"
CORPUS_TYPE = "evidence"
SHARD_NAME = "evidence.db"
MARKER = "kaizen_swap_marker"
STAMP = "2026-07-31T00:00:00+00:00"

_INSERT = (
    "INSERT OR REPLACE INTO chunk_embeddings "
    "(chunk_id, embedding_model, dim, embedding, created_at, is_test) VALUES (?, ?, 1, ?, ?, 0)"
)


class _Recorder:
    """Records every statement executed on the shard so a claim can be about SQL that ran."""

    def __init__(self, inner: Any) -> None:
        self._inner = inner
        self.executed: list[str] = []

    def execute(self, sql: str, params: Any = ()) -> Any:
        self.executed.append(str(sql))
        return self._inner.execute(sql, params)

    def close(self) -> None:
        self._inner.close()

    def __getattr__(self, name: str) -> Any:
        return getattr(self._inner, name)


class _CutoverCase(unittest.TestCase):
    """One real funnel over a throwaway evidence shard, plus offline replacement building."""

    def setUp(self) -> None:
        clear_violations()
        self.addCleanup(assert_no_violations)
        root = temp_test_root("kaizen-swap-hardening-")
        self.root = Path(root.__enter__())
        self.addCleanup(root.__exit__, None, None, None)
        self.shard = guard_path(self.root / SHARD_NAME, test_root=self.root)
        self.service = FunnelService(CORPUS_ID, CORPUS_TYPE, self.shard)
        self.addCleanup(self.service.close)

    # --- request helpers -------------------------------------------------

    def send(self, op: str, args: dict[str, Any]) -> dict[str, Any]:
        return self.service.handle({"op": op, "args": args, "protocol": FUNNEL_PROTOCOL})

    def snapshot(self, name: str, **extra: Any) -> dict[str, Any]:
        return self.send("vector/snapshot", {"schema": READ_SCHEMA_VERSION, "name": name, **extra})

    def swap(self, replacement: str, **extra: Any) -> dict[str, Any]:
        return self.send("vector/swap",
                         {"schema": MUTATION_SCHEMA_VERSION, "replacement": replacement, **extra})

    # --- shard content ---------------------------------------------------

    def seed(self, chunk_id: str) -> None:
        self.service.conn.execute(_INSERT, (chunk_id, "swap-test", b"\x00\x00\x80?", STAMP))

    def chunk_ids(self, path: Path | None = None) -> list[str]:
        """Every chunk id in a shard.

        The LIVE shard is read through the funnel's own connection: pyturso locks the file, so a
        second connection to it — even from this process — is refused with an ``os error 33``. Any
        other file is opened directly and closed again.
        """
        if path is None:
            rows = self.service.conn.execute("SELECT chunk_id FROM chunk_embeddings").fetchall()
            return sorted(str(row[0]) for row in rows)

        import turso

        conn = turso.connect(str(path), isolation_level=None)
        try:
            return sorted(str(row[0]) for row in
                          conn.execute("SELECT chunk_id FROM chunk_embeddings").fetchall())
        finally:
            conn.close()

    def build_replacement(self, name: str, chunk_id: str) -> Path:
        """An offline bulk-rebuild output, written NEXT TO the shard exactly as ARC-054 permits."""
        import turso

        from kaizen_components.code_vectors.shard_schema import ensure_shard_schema

        path = guard_path(self.root / name, test_root=self.root)
        conn = turso.connect(str(path), isolation_level=None)
        try:
            ensure_shard_schema(conn, CORPUS_TYPE)
            conn.execute(_INSERT, (chunk_id, "swap-test", b"\x00\x00\x80?", STAMP))
            conn.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()
        finally:
            conn.close()
        return path

    # --- residue probes --------------------------------------------------

    def entries(self) -> list[str]:
        """Everything beside the shard except the live shard's own write-ahead sidecars."""
        return sorted(entry.name for entry in self.root.iterdir()
                      if entry.name not in (f"{SHARD_NAME}-wal", f"{SHARD_NAME}-shm"))

    def residue(self, infix: str) -> list[str]:
        """Residue databases, excluding sidecars — the same candidate set the sweep counts."""
        return sorted(entry.name for entry in self.root.iterdir()
                      if entry.name.startswith(SHARD_NAME + infix)
                      and not entry.name.endswith(("-wal", "-shm")))

    def retired(self) -> list[str]:
        return self.residue(vector_funnel.RETIRED_SUFFIX)

    def staging(self) -> list[str]:
        return self.residue(vector_funnel.STAGING_SUFFIX)


class SnapshotIsVerifiedBeforeItIsNamedTest(_CutoverCase):
    """V-05's "consistent derived copy and hash", asserted as: the caller's name never holds
    unverified bytes, and the caller's name never becomes SQL."""

    def test_the_requested_name_never_reaches_sql_text(self) -> None:
        """6.3's handoff (``funnel_protocol_cases/protocol_fuzz.py``): the one caller-chosen
        identifier that still reached a statement was this destination."""
        self.seed("a")
        recorder = _Recorder(self.service.conn)
        self.service.conn = recorder  # type: ignore[assignment]
        answer = self.snapshot(f"{MARKER}.db")
        self.assertEqual(answer["status"], "OK", answer)
        offending = [sql for sql in recorder.executed if MARKER in sql]
        self.assertEqual(offending, [], "the caller's name reached SQL as text")

    def test_the_recorder_actually_saw_the_vacuum(self) -> None:
        """Non-vacuity: a recorder that observed nothing would pass the claim above forever."""
        recorder = _Recorder(self.service.conn)
        self.service.conn = recorder  # type: ignore[assignment]
        self.snapshot("probe.db")
        self.assertTrue([sql for sql in recorder.executed if "VACUUM INTO" in sql.upper()],
                        recorder.executed)

    def test_a_copy_that_does_not_verify_is_refused_and_never_takes_the_name(self) -> None:
        """The verification is what makes the artefact a *consistent* copy rather than whatever
        was written. K3 hands this file to a backup on the strength of its hash alone."""
        self.seed("a")
        with _failing_integrity_probe():
            answer = self.snapshot("verified.db")
        self.assertEqual(answer["status"], "DENIED", answer)
        self.assertEqual(answer["code"], "DENIED_VECTOR_SNAPSHOT_INTEGRITY", answer)
        self.assertFalse((self.root / "verified.db").exists(),
                         "an unverified copy must never appear under the caller's name")
        self.assertEqual(self.staging(), [], "the staging copy must not survive its own refusal")

    def test_a_copy_that_cannot_be_opened_at_all_is_refused_the_same_way(self) -> None:
        self.seed("a")
        with mock.patch("turso.connect", side_effect=OSError("probe refused")):
            answer = self.snapshot("unopenable.db")
        self.assertEqual(answer["status"], "DENIED", answer)
        self.assertEqual(answer["code"], "DENIED_VECTOR_SNAPSHOT_INTEGRITY", answer)
        self.assertFalse((self.root / "unopenable.db").exists())
        self.assertEqual(self.staging(), [])

    def test_the_hash_describes_the_bytes_the_caller_receives(self) -> None:
        self.seed("a")
        answer = self.snapshot("copy.db")
        self.assertEqual(answer["status"], "OK", answer)
        produced = self.root / "copy.db"
        self.assertEqual(answer["sha256"],
                         hashlib.sha256(produced.read_bytes()).hexdigest())
        self.assertEqual(answer["bytes"], produced.stat().st_size)
        self.assertEqual(self.chunk_ids(produced), ["a"])

    def test_the_response_is_a_bounded_constant_shape(self) -> None:
        """ARC-064 bounds the RESPONSE as well as the request."""
        self.seed("a")
        answer = self.snapshot("bounded.db")
        self.assertEqual(sorted(answer), ["bytes", "name", "sha256", "status"], answer)

    def test_no_sidecar_of_the_copy_is_left_beside_the_shard(self) -> None:
        self.seed("a")
        self.snapshot("clean.db")
        for suffix in ("-wal", "-shm"):
            self.assertFalse((self.root / f"clean.db{suffix}").exists(), suffix)
        self.assertEqual(self.staging(), [])


class FileOperationParameterSchemaTest(_CutoverCase):
    """ARC-064: a versioned parameter schema and a bounded request, for both file operations."""

    def test_a_snapshot_without_the_read_schema_version_is_denied(self) -> None:
        for version in (None, 0, READ_SCHEMA_VERSION + 1, "1", True):
            with self.subTest(schema=version):
                args: dict[str, Any] = {"name": "unversioned.db"}
                if version is not None:
                    args["schema"] = version
                answer = self.send("vector/snapshot", args)
                self.assertEqual(answer["code"], "DENIED_VECTOR_READ_SCHEMA", answer)
                self.assertFalse((self.root / "unversioned.db").exists(),
                                 "a request denied on its version must not have run")

    def test_a_swap_without_the_mutation_schema_version_is_denied(self) -> None:
        self.build_replacement("evidence.db.new", "new")
        for version in (None, 0, MUTATION_SCHEMA_VERSION + 1, "1", True):
            with self.subTest(schema=version):
                args: dict[str, Any] = {"replacement": "evidence.db.new"}
                if version is not None:
                    args["schema"] = version
                answer = self.send("vector/swap", args)
                self.assertEqual(answer["code"], "DENIED_VECTOR_MUTATION_SCHEMA", answer)
        self.assertTrue((self.root / "evidence.db.new").is_file(),
                        "a request denied on its version must not have consumed the replacement")

    def test_an_unbounded_name_is_refused_before_anything_is_written(self) -> None:
        oversized = "x" * (vector_funnel.SHARD_FILE_NAME_LIMIT + 1)
        answer = self.snapshot(oversized)
        self.assertEqual(answer["code"], "DENIED_VECTOR_SNAPSHOT_NAME", answer)
        answer = self.swap(oversized)
        self.assertEqual(answer["code"], "DENIED_VECTOR_SWAP_NAME", answer)
        self.assertEqual(self.entries(), [SHARD_NAME])

    def test_a_name_that_is_not_a_bare_filename_is_still_refused(self) -> None:
        """The bound task 6.3 already proved, restated here because the validator moved.

        ``..`` is in the list because it was NOT in fact caught by the bare-name rule:
        ``Path("..").name`` is ``".."``, so the old check passed it through and only the
        destination-exists test refused it, by accident and with the wrong code.
        """
        for name in (f"../{MARKER}.db", f"sub/{MARKER}.db", "", ".", ".."):
            with self.subTest(name=name):
                self.assertEqual(self.snapshot(name)["code"], "DENIED_VECTOR_SNAPSHOT_NAME")
                self.assertEqual(self.swap(name)["code"], "DENIED_VECTOR_SWAP_NAME")
        self.assertEqual(self.entries(), [SHARD_NAME])

    def test_the_shard_may_not_name_itself(self) -> None:
        self.assertEqual(self.snapshot(SHARD_NAME)["code"], "DENIED_VECTOR_SNAPSHOT_NAME")
        self.assertEqual(self.swap(SHARD_NAME)["code"], "DENIED_VECTOR_SWAP_NAME")


class SwapReopenFailureTest(_CutoverCase):
    """ARC-054's "reopen" leg. A funnel that cannot reopen is not a funnel; what it must not be is
    a daemon that keeps answering with a generic error over a closed connection."""

    def _swap_with_failing_reopen(self) -> dict[str, Any]:
        self.seed("old")
        self.build_replacement("evidence.db.new", "new")
        with _failing_reopen(self.shard):
            return self.swap("evidence.db.new")

    def test_a_failed_reopen_answers_a_coded_terminal_denial(self) -> None:
        answer = self._swap_with_failing_reopen()
        self.assertEqual(answer["status"], "DENIED", answer)
        self.assertEqual(answer["code"], "DENIED_VECTOR_SHARD_UNUSABLE", answer)
        self.assertIn("required_action", answer)

    def test_a_failed_reopen_retires_the_funnel_so_a_successor_can_own_the_corpus(self) -> None:
        """"Preserve one usable owner": this daemon cannot serve the corpus, and the only thing
        standing between the shard and a working successor is the lifetime lock this holds."""
        self._swap_with_failing_reopen()
        self.assertTrue(self.service.stop_event.is_set(),
                        "a funnel that cannot reopen its shard must retire, not linger")

    def test_no_later_operation_reports_a_generic_error(self) -> None:
        self._swap_with_failing_reopen()
        for op, args in (("vector/status", {}),
                         ("vector/snapshot", {"schema": READ_SCHEMA_VERSION, "name": "late.db"})):
            with self.subTest(op=op):
                answer = self.send(op, args)
                self.assertEqual(answer["code"], "DENIED_VECTOR_SHARD_UNUSABLE", answer)

    def test_ping_and_shutdown_still_answer(self) -> None:
        """An operator must still be able to see this daemon and stop it."""
        self._swap_with_failing_reopen()
        self.assertEqual(self.service.handle({"op": "ping"})["status"], "OK")
        self.assertEqual(self.service.handle({"op": "shutdown", "args": {}})["status"], "OK")


class SwapReplacementFailureTest(_CutoverCase):
    """V-05's "replacement failure": the live shard keeps serving and the answer is coded."""

    def test_a_failed_install_rolls_back_and_answers_a_coded_denial(self) -> None:
        self.seed("old")
        self.build_replacement("evidence.db.new", "new")
        with _failing_install(self.shard):
            answer = self.swap("evidence.db.new")
        self.assertEqual(answer["status"], "DENIED", answer)
        self.assertEqual(answer["code"], "DENIED_VECTOR_SWAP_REPLACE", answer)
        self.assertEqual(self.retired(), [], "the rollback must put the live shard back by name")
        self.assertEqual(self.chunk_ids(), ["old"])
        self.assertFalse(self.service.stop_event.is_set(),
                         "a refused replacement leaves a working funnel; it must not retire")
        self.assertEqual(self.send("vector/status", {})["status"], "OK")

    def test_a_swap_that_succeeds_reports_no_pending_residue(self) -> None:
        self.seed("old")
        self.build_replacement("evidence.db.new", "new")
        answer = self.swap("evidence.db.new")
        self.assertEqual(answer["status"], "OK", answer)
        self.assertEqual(answer["retired_pending"], 0, answer)
        self.assertEqual(self.chunk_ids(), ["new"])
        self.assertEqual(self.retired(), [])
        self.assertFalse((self.root / "evidence.db.new").exists(),
                         "the replacement is consumed by the swap")

    def test_a_retired_file_that_cannot_be_unlinked_is_reported_rather_than_hidden(self) -> None:
        """Windows handle lag: the funnel that retired the file cannot delete it. The answer must
        say so, because the next process is what actually removes it."""
        self.seed("old")
        self.build_replacement("evidence.db.new", "new")
        with _undeletable_retired_file():
            answer = self.swap("evidence.db.new")
        self.assertEqual(answer["status"], "OK", answer)
        self.assertEqual(answer["retired_pending"], 1, answer)
        self.assertEqual(len(self.retired()), 1)
        self.assertEqual(self.chunk_ids(), ["new"], "the cutover itself still completed")


class SwapCutoverInterruptionTest(_CutoverCase):
    """The rename cutover interrupted at each of its own boundaries (``tests/_crash_seams``)."""

    def _interrupted(self, phase: str) -> Any:
        self.seed("old")
        self.build_replacement("evidence.db.new", "new")
        with swap_interruption(boundary="swap", scope=self.root, phase=phase) as mark:
            with self.assertRaises(SimulatedCrash):
                self.swap("evidence.db.new")
        self.assertTrue(mark.tripped, f"the {phase} boundary was never reached")
        return mark

    def test_an_interruption_before_the_retire_moves_nothing(self) -> None:
        self._interrupted("before_retire")
        self.assertEqual(self.chunk_ids(), ["old"])
        self.assertEqual(self.retired(), [])
        self.assertTrue((self.root / "evidence.db.new").is_file(),
                        "the replacement is untouched when nothing moved")

    def test_an_interruption_before_the_install_rolls_the_live_shard_back(self) -> None:
        """The rollback must fire for ANY failure of the install rename, not only an ``OSError``:
        the shard path is EMPTY at this boundary, and the reopen that follows would otherwise
        create a fresh empty shard beside the retired copy that holds the real data."""
        mark = self._interrupted("before_install")
        self.assertEqual(mark.arrivals, 3, mark.seen)
        self.assertIn(f"{SHARD_NAME}{vector_funnel.RETIRED_SUFFIX}", mark.seen[2])
        self.assertTrue(mark.seen[2].endswith(SHARD_NAME), mark.seen[2])
        self.assertEqual(self.chunk_ids(), ["old"],
                         "an interrupted install must leave the OLD shard serving, not an empty one")
        self.assertEqual(self.retired(), [], "the rollback must put the shard back by name")

    def test_an_interruption_after_the_install_leaves_recoverable_residue(self) -> None:
        """The cutover completed; only the unlink did not. The residue is the next funnel's."""
        self._interrupted("after_install")
        self.assertEqual(self.chunk_ids(), ["new"])
        self.assertEqual(len(self.retired()), 1, "the retired copy must still be on disk")

    def test_the_pyturso_rename_workaround_is_retained(self) -> None:
        """P-04 rules that the pin does not move and the workaround stays. The rename ORDER is the
        workaround: retire the live shard by name first, then install, then unlink."""
        source = Path(vector_funnel_files.__file__).read_text(encoding="utf-8")
        self.assertIn("pyturso 0.6.1 never releases a closed connection's Windows file handle",
                      source)
        retire = source.index("os.rename(self.shard_path, retired)")
        install = source.index("os.rename(candidate, self.shard_path)")
        rollback = source.index("os.rename(retired, self.shard_path)")
        self.assertLess(retire, install, "the live shard must be renamed away before the install")
        self.assertLess(install, rollback, "the rollback must follow the install it undoes")


class RetiredResidueSweepTest(_CutoverCase):
    """V-05's "retired-file cleanup", and its one hard limit: never destroy the only copy."""

    def _plant_retired(self, suffix: str, chunk_id: str) -> Path:
        path = self.build_replacement(f"{SHARD_NAME}{vector_funnel.RETIRED_SUFFIX}{suffix}",
                                      chunk_id)
        return path

    def test_a_retired_file_beside_a_present_shard_is_litter_and_is_removed(self) -> None:
        self.seed("live")
        self._plant_retired("aaaa", "stale")
        self.service.close()
        outcome = vector_funnel.sweep_retired_shards(self.shard)
        self.assertEqual(outcome["removed"], [f"{SHARD_NAME}{vector_funnel.RETIRED_SUFFIX}aaaa"])
        self.assertIsNone(outcome["restored"])
        self.assertEqual(self.retired(), [])

    def test_a_retired_file_beside_a_MISSING_shard_is_the_only_copy_and_is_restored(self) -> None:
        """The residue of a death between the two renames. Deleting it here is the one action that
        turns an interrupted cutover into data loss."""
        self.service.close()
        retired = self._plant_retired("bbbb", "survivor")
        os.unlink(self.shard)
        self.assertFalse(self.shard.exists())

        outcome = vector_funnel.sweep_retired_shards(self.shard)

        self.assertEqual(outcome["restored"], retired.name)
        self.assertEqual(outcome["removed"], [])
        self.assertTrue(self.shard.is_file())
        self.assertEqual(self.chunk_ids(self.shard), ["survivor"])

    def test_an_ambiguous_residue_is_neither_deleted_nor_guessed_at(self) -> None:
        self.service.close()
        self._plant_retired("cccc", "one")
        self._plant_retired("dddd", "two")
        os.unlink(self.shard)

        outcome = vector_funnel.sweep_retired_shards(self.shard)

        self.assertIsNone(outcome["restored"])
        self.assertEqual(outcome["removed"], [])
        self.assertEqual(len(outcome["pending"]), 2)
        self.assertFalse(self.shard.exists(), "no candidate may be promoted by guessing")
        self.assertEqual(len(self.retired()), 2, "every artefact stays recoverable by the owner")

    def test_the_sweep_touches_only_this_shard_s_own_residue(self) -> None:
        self.seed("live")
        self._plant_retired("eeee", "mine")
        other = self.root / f"other.db{vector_funnel.RETIRED_SUFFIX}ffff"
        other.write_bytes(b"another corpus")
        unrelated = self.root / f"{SHARD_NAME}.backup"
        unrelated.write_bytes(b"not a retired file")
        self.service.close()

        vector_funnel.sweep_retired_shards(self.shard)

        self.assertTrue(other.is_file(), "another corpus's residue is not this funnel's to remove")
        self.assertTrue(unrelated.is_file())
        self.assertEqual(self.retired(), [])

    def test_a_sweep_with_no_residue_reports_nothing_and_removes_nothing(self) -> None:
        self.seed("live")
        self.service.close()
        outcome = vector_funnel.sweep_retired_shards(self.shard)
        self.assertEqual(outcome, {"restored": None, "removed": [], "pending": []})
        self.assertTrue(self.shard.is_file())

    def test_a_staging_copy_left_by_an_interrupted_snapshot_is_discarded(self) -> None:
        """A snapshot killed mid-VACUUM leaves a copy under a name the CLIENT never learned, so
        nothing outside the funnel can clean it up. It is a copy by construction, never the only
        database, and it is discarded rather than restored."""
        self.seed("live")
        stale = self.root / f"{SHARD_NAME}{vector_funnel.STAGING_SUFFIX}deadbeef"
        stale.write_bytes(b"a partial vacuum output")
        stale.with_name(stale.name + "-wal").write_bytes(b"and its log")

        removed = vector_funnel.discard_stale_staging(self.shard)

        self.assertEqual(removed, [stale.name])
        self.assertEqual(self.staging(), [])
        self.assertFalse(stale.with_name(stale.name + "-wal").exists())
        self.assertTrue(self.shard.is_file(), "the shard itself is not staging residue")


class SweepRunsBeforeTheShardIsOpenedTest(unittest.TestCase):
    """Order is the whole property: ``FunnelService`` CREATES a missing shard, so a sweep that ran
    after it would find a shard present and delete the only surviving copy as litter."""

    def test_run_funnel_resolves_the_residue_before_it_constructs_the_service(self) -> None:
        clear_violations()
        self.addCleanup(assert_no_violations)
        with temp_test_root("kaizen-swap-start-") as root:
            shard = guard_path(Path(root) / SHARD_NAME, test_root=root)
            retired = Path(f"{shard}{vector_funnel.RETIRED_SUFFIX}9999")
            retired.write_bytes(b"the only surviving copy")
            staging = Path(f"{shard}{vector_funnel.STAGING_SUFFIX}8888")
            staging.write_bytes(b"a partial vacuum output")
            runtime = guard_path(Path(root) / "runtime", test_root=root)
            observed: dict[str, Any] = {}

            class _Stop(Exception):
                pass

            def service(*args: Any, **kwargs: Any) -> Any:
                observed["shard_present"] = shard.is_file()
                observed["shard_bytes"] = shard.read_bytes() if shard.is_file() else None
                observed["staging_present"] = staging.exists()
                raise _Stop()

            with mock.patch.object(vector_funnel, "FunnelService", service), \
                    mock.patch("kaizen_components.vector_registry.funnel_runtime_dir",
                               return_value=runtime), \
                    mock.patch("kaizen_components.vector_registry.corpus_row",
                               return_value={"corpus_id": CORPUS_ID, "corpus_type": CORPUS_TYPE}), \
                    mock.patch("kaizen_components.vector_registry.shard_file",
                               return_value=shard), \
                    mock.patch("kaizen_components.vector_registry.record_funnel"), \
                    mock.patch("kaizen_components.code_vectors.status_projection"
                               ".record_funnel_identity"):
                with self.assertRaises(_Stop):
                    vector_funnel.run_funnel(CORPUS_ID)

        self.assertTrue(observed["shard_present"],
                        "the residue must be restored BEFORE the shard is opened")
        self.assertEqual(observed["shard_bytes"], b"the only surviving copy")
        self.assertFalse(observed["staging_present"],
                         "a stale staging copy must be discarded at the same boundary")


def _failing_integrity_probe():
    """Make the snapshot's verification probe report a corrupt copy, without corrupting one."""

    class _Probe:
        def execute(self, sql: str, params: Any = ()) -> Any:
            class _Cursor:
                def fetchone(self_inner) -> Any:
                    return ("*** in database main ***\nPage 3 is never used",)

            return _Cursor()

        def close(self) -> None:
            return None

    return mock.patch("turso.connect", return_value=_Probe())


def _undeletable_retired_file():
    """Windows delete-pending, reproduced by name: only the retired copy refuses to be unlinked.

    Scoped rather than global because the cutover unlinks the sidecars of both databases through the
    same call, and a blanket failure would refuse the replace instead of the cleanup under test.
    """
    delegate = os.unlink

    def unlink(path: Any, **kwargs: Any) -> Any:
        if vector_funnel.RETIRED_SUFFIX in os.fspath(path):
            raise OSError("delete pending until the holding process exits")
        return delegate(path, **kwargs)

    return mock.patch("os.unlink", unlink)


def _failing_reopen(shard: Path):
    """Let the candidate probe connect, and fail only the reopen of the shard itself."""
    import turso

    delegate = turso.connect
    target = os.path.normcase(os.path.abspath(str(shard)))

    def connect(path: str, *args: Any, **kwargs: Any) -> Any:
        if os.path.normcase(os.path.abspath(str(path))) == target:
            raise OSError("the shard cannot be reopened")
        return delegate(path, *args, **kwargs)

    return mock.patch("turso.connect", connect)


def _failing_install(shard: Path):
    """Fail the second cutover rename — the one that installs the replacement — with an OSError."""
    delegate = os.rename
    target = os.path.normcase(os.path.abspath(str(shard)))

    def rename(src: Any, dst: Any, **kwargs: Any) -> Any:
        if os.path.normcase(os.path.abspath(os.fspath(dst))) == target and Path(src).exists() \
                and vector_funnel.RETIRED_SUFFIX not in os.fspath(src):
            raise OSError("the replacement could not be installed")
        return delegate(src, dst, **kwargs)

    return mock.patch("os.rename", rename)


__all__ = [
    "FileOperationParameterSchemaTest",
    "RetiredResidueSweepTest",
    "SnapshotIsVerifiedBeforeItIsNamedTest",
    "SwapCutoverInterruptionTest",
    "SwapReopenFailureTest",
    "SwapReplacementFailureTest",
    "SweepRunsBeforeTheShardIsOpenedTest",
]
