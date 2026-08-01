"""Three defects task 6.4 left behind in ``vector/snapshot`` and ``vector/swap``, each asserted the
way it was found: by driving the real handler and reading the observable outcome off the disk.

The findings were probed by an agent that stood down from 6.4 rather than collide with the agent
implementing it, so they were never part of that task. Re-verified by execution against the tree
6.4 actually landed (``AI/work/fixplan/ledgers/S1-snapshot-defects.md`` records each measurement);
what 6.4 closed is stated there and is not re-tested here.

* **A snapshot certifies bytes nobody wrote.** ``_verify_shard_copy`` opens its subject with
  ``turso.connect``, which CREATES a missing database, so a ``VACUUM INTO`` that landed somewhere
  else is indistinguishable from one that succeeded: the probe reports ``ok`` on the empty file it
  just made and the handler answers ``OK`` with ``bytes: 0`` and the SHA-256 of empty input. K3
  moves that file into a backup on the strength of that hash (``backup_snapshot._snapshot_via_funnel``).
  The route there is real: pyturso 0.6.1 does not un-double an escaped apostrophe — measured,
  ``VACUUM INTO 'o''quote.db'`` writes a file literally named ``o''quote.db`` — so a workspace path
  containing one sends every copy to a name the funnel never checks.
* **The shard's own namespace is not reserved.** Only ``shard_path.name`` was refused, so a
  token-holding client could name a snapshot ``<shard>-wal``, ``<shard>-shm``, ``<shard>-journal``,
  ``<shard>.staging-<hex>`` or ``<shard>.retired-<hex>``. The last is the sharp one: measured on the
  landed tree, a snapshot named ``<shard>.retired-c0ffee`` was RENAMED ONTO THE SHARD by the next
  funnel start's sweep — a client-supplied database installed as the corpus — and with the shard
  present the same name made the next start DELETE the caller's backup artefact as litter.
* **An interrupted cutover comes back as an EMPTY corpus.** 6.4's sweep restores the single
  unambiguous candidate, but it declines to guess between two — and declining is not neutral:
  ``FunnelService`` then CREATES the missing shard and the corpus reports zero vectors while both
  the retired original and the replacement sit intact beside it. Two candidates is the ordinary
  Windows shape, because the funnel that retires a shard is the one process that can never unlink
  it. The fix is a swap-intent journal written before the retire rename, which names the retired
  file so the next start needs no guess — and adds no rename, which is what keeps
  ``tests/_crash_seams.py``'s ``SWAP_PHASES`` ordinals meaning what they say.
"""

from __future__ import annotations

import json
import os
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

from kaizen_components import vector_funnel
from kaizen_components.vector_funnel import (
    FUNNEL_PROTOCOL,
    READ_SCHEMA_VERSION,
    FunnelService,
)
from tests._fixture_isolation import (
    assert_no_violations,
    clear_violations,
    guard_path,
    temp_test_root,
)
from tests.swap_hardening_cases.cutover_faults import (
    CORPUS_ID,
    CORPUS_TYPE,
    SHARD_NAME,
    STAMP,
    _INSERT,
    _CutoverCase,
    _failing_install,
)

# The SHA-256 of empty input — the value the handler was measured publishing for a file the
# ``VACUUM INTO`` had not written. It appears here so the assertion is about that exact reply.
EMPTY_SHA256 = "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"

NINE = [f"c{index}" for index in range(9)]


def start_of_funnel_recovery(shard: Path) -> None:
    """The production start-of-funnel sequence, in ``run_funnel``'s order.

    Cited by symbol rather than by line span, which has drifted repeatedly in this module:
    ``vector_funnel.run_funnel`` calls these three immediately after ``shard_file(row)`` and before
    it constructs ``FunnelService``. ``RecoveryRunsBeforeTheShardIsOpenedTest`` below is what pins
    that placement; this helper only replays it.
    """
    vector_funnel.resolve_swap_journal(shard)
    vector_funnel.sweep_retired_shards(shard)
    vector_funnel.discard_stale_staging(shard)


class _MuteVacuum:
    """A connection whose ``VACUUM INTO`` writes nothing, and forwards everything else untouched.

    Faithful to the measured mechanism rather than to a mock's convenience: pyturso does not
    un-double an escaped apostrophe, so on a workspace path holding one the statement succeeds and
    the destination the funnel is about to measure stays unwritten. That is the state under test.
    """

    def __init__(self, inner: Any) -> None:
        self._inner = inner
        self.swallowed = 0

    def execute(self, sql: str, params: Any = ()) -> Any:
        if "VACUUM INTO" in str(sql).upper():
            self.swallowed += 1
            return _NoRows()
        return self._inner.execute(sql, params)

    def close(self) -> None:
        self._inner.close()

    def __getattr__(self, name: str) -> Any:
        return getattr(self._inner, name)


class _NoRows:
    def fetchone(self) -> Any:
        return None

    def fetchall(self) -> list[Any]:
        return []


class SnapshotCertifiesOnlyBytesItWroteTest(_CutoverCase):
    """"Consistent derived copy **and hash**" (CODEX V-05) means the hash describes bytes this
    funnel wrote. A handler that answers ``OK`` for a file it did not write is wrong however the
    name was chosen, because ARC-057 makes a manifest hash a promise about content."""

    def test_a_copy_the_vacuum_never_wrote_is_refused_rather_than_certified(self) -> None:
        self.seed("a")
        mute = _MuteVacuum(self.service.conn)
        self.service.conn = mute  # type: ignore[assignment]

        answer = self.snapshot("certified.db")

        self.assertEqual(mute.swallowed, 1, "the case is vacuous unless a VACUUM was intercepted")
        self.assertEqual(answer.get("status"), "DENIED", answer)
        self.assertEqual(answer.get("code"), "DENIED_VECTOR_SNAPSHOT_INTEGRITY", answer)
        self.assertNotEqual(answer.get("sha256"), EMPTY_SHA256,
                            "the hash of empty input was published as a shard copy")

    def test_no_zero_byte_artefact_is_left_under_the_callers_name(self) -> None:
        """K3 ``os.replace``s the returned name into the backup, so a file here becomes the corpus
        shard of that backup and is hashed into its manifest."""
        self.seed("a")
        self.service.conn = _MuteVacuum(self.service.conn)  # type: ignore[assignment]

        self.snapshot("certified.db")

        self.assertFalse((self.root / "certified.db").exists(),
                         "the caller's name must never exist holding bytes nobody wrote")
        self.assertEqual(self.staging(), [], "the staging copy must not survive its own refusal")

    def test_a_shard_directory_that_cannot_be_quoted_is_refused_not_written_elsewhere(self) -> None:
        """The measured mechanism, end to end. ``str(path).replace("'", "''")`` produces a literal
        pyturso accepts and then writes VERBATIM, apostrophes doubled; the undoubled form is a
        syntax error. No escaping exists, so the only correct answer is a coded refusal."""
        directory = guard_path(self.root / "o'brien", test_root=self.root)
        directory.mkdir()
        shard = guard_path(directory / SHARD_NAME, test_root=self.root)
        service = FunnelService(CORPUS_ID, CORPUS_TYPE, shard)
        self.addCleanup(service.close)
        service.conn.execute(_INSERT, ("a", "swap-test", b"\x00\x00\x80?", STAMP))

        answer = service.handle({"op": "vector/snapshot", "protocol": FUNNEL_PROTOCOL,
                                 "args": {"schema": READ_SCHEMA_VERSION, "name": "backup.db"}})

        self.assertEqual(answer.get("status"), "DENIED", answer)
        self.assertEqual(answer.get("code"), "DENIED_VECTOR_SNAPSHOT_PATH", answer)
        self.assertFalse((directory / "backup.db").exists())
        self.assertFalse((self.root / "o''brien").exists(),
                         "a copy was written to the doubled path the funnel never checks")


class ShardNamespaceIsReservedTest(_CutoverCase):
    """The funnel owns every name derived from its shard: the engine's sidecars and its own cutover
    artefacts. A caller may write beside the shard, never inside that namespace."""

    def test_the_live_shards_own_sidecar_names_are_refused(self) -> None:
        """Checkpointed first because the old refusal was incidental — it came from the destination
        already existing, and it disappeared the moment the log was folded in."""
        self.seed("a")
        self.service.conn.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()
        for suffix in ("-wal", "-shm", "-journal"):
            name = f"{SHARD_NAME}{suffix}"
            with self.subTest(name=name):
                self.assertEqual(self.snapshot(name).get("code"), "DENIED_VECTOR_SNAPSHOT_NAME")
                self.assertEqual(self.swap(name).get("code"), "DENIED_VECTOR_SWAP_NAME")
        self.assertEqual(self.chunk_ids(), ["a"], "the live shard must still be readable")

    def test_the_funnels_own_cutover_artefact_names_are_refused(self) -> None:
        """Measured before this change: ``<shard>.retired-c0ffee`` returned ``OK``, and the next
        funnel start renamed that client-supplied database ONTO THE SHARD."""
        for name in (f"{SHARD_NAME}{vector_funnel.RETIRED_SUFFIX}c0ffee",
                     f"{SHARD_NAME}{vector_funnel.STAGING_SUFFIX}c0ffee",
                     f"{SHARD_NAME}{vector_funnel.SWAP_JOURNAL_SUFFIX}"):
            with self.subTest(name=name):
                self.assertEqual(self.snapshot(name).get("code"), "DENIED_VECTOR_SNAPSHOT_NAME")
                self.assertEqual(self.swap(name).get("code"), "DENIED_VECTOR_SWAP_NAME")
                self.assertFalse((self.root / name).exists(),
                                 "a refused name must leave no file behind")

    def test_a_planted_retired_name_can_no_longer_be_promoted_onto_the_shard(self) -> None:
        """The outcome, not the guard: a client that cannot create the file cannot be promoted."""
        self.seed("real")
        planted = f"{SHARD_NAME}{vector_funnel.RETIRED_SUFFIX}c0ffee"
        self.snapshot(planted)
        self.service.conn.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()
        self.service.close()
        os.unlink(self.shard)

        start_of_funnel_recovery(self.shard)

        self.assertFalse(self.shard.exists(),
                         "a client-named file was installed as the corpus by the start-up sweep")

    def test_a_snapshot_outside_that_namespace_survives_the_next_funnel_start(self) -> None:
        """Non-vacuity for the rule above, in K3's own naming: an allowed name must still work, and
        the start-up sweeps must not delete the artefact a backup is about to store."""
        self.seed("a")
        name = f"{SHARD_NAME}.snapshot-abcd"

        answer = self.snapshot(name)

        self.assertEqual(answer.get("status"), "OK", answer)
        self.service.close()
        start_of_funnel_recovery(self.shard)
        self.assertTrue((self.root / name).is_file(),
                        "the next funnel start deleted the caller's backup artefact")


class TornCutoverIsResolvedNotMaskedTest(_CutoverCase):
    """A cutover interrupted by a KILL leaves no handler to run, so the next start is the only place
    the corpus can be recovered — and it must not mistake "cannot tell" for "nothing to do"."""

    def seed_nine(self) -> None:
        for chunk_id in NINE:
            self.seed(chunk_id)

    def abandon_between_the_renames(self) -> Path:
        """The exact state a killed process leaves, built by the PRODUCTION journal writer and the
        production retire rename, with nothing running afterwards."""
        self.seed_nine()
        candidate = self.build_replacement("rebuild.db", "new")
        self.service.conn.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()
        self.service.close()
        retired = self.root / f"{SHARD_NAME}{vector_funnel.RETIRED_SUFFIX}dead"
        vector_funnel._record_swap_intent(self.shard, retired, candidate)
        os.rename(self.shard, retired)
        return retired

    def revive(self) -> list[str]:
        start_of_funnel_recovery(self.shard)
        self.service = FunnelService(CORPUS_ID, CORPUS_TYPE, self.shard)
        self.addCleanup(self.service.close)
        return self.chunk_ids()

    def test_an_ambiguous_torn_state_does_not_come_back_as_an_empty_corpus(self) -> None:
        """The finding's most dangerous claim. Two candidates is the ordinary Windows shape: the
        funnel that retires a shard cannot unlink it, so the next interrupted cutover finds the
        first one's litter still beside it. A name-based sweep must decline — and declining is what
        lets ``turso.connect`` create an empty shard and report a healthy corpus of zero vectors."""
        litter = self.root / f"{SHARD_NAME}{vector_funnel.RETIRED_SUFFIX}0000"
        litter.write_bytes(b"litter an earlier cutover could not unlink")
        self.abandon_between_the_renames()

        revived = self.revive()

        self.assertEqual(revived, NINE, "the corpus came back EMPTY rather than broken")
        self.assertEqual(self.retired(), [], "the resolved cutover's residue is the next start's")

    def test_an_unambiguous_torn_state_still_recovers_through_the_same_sequence(self) -> None:
        """6.4's sweep owns this case; it is asserted here only because the journal resolver now
        runs ahead of it and composition is what could regress."""
        self.abandon_between_the_renames()
        self.assertEqual(self.revive(), NINE)

    def test_a_torn_state_with_no_journal_at_all_still_recovers(self) -> None:
        """Residue predating this change carries no journal, and the sweep must still answer it."""
        self.seed_nine()
        self.service.conn.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()
        self.service.close()
        os.rename(self.shard, self.root / f"{SHARD_NAME}{vector_funnel.RETIRED_SUFFIX}dead")

        self.assertEqual(self.revive(), NINE)

    def test_the_intent_is_recorded_before_the_live_shard_is_renamed_away(self) -> None:
        """Order is the whole property: after the retire rename the directory alone cannot say
        which of several ``.retired-`` files holds the corpus."""
        self.seed("old")
        self.build_replacement("evidence.db.new", "new")
        journal = self.root / f"{SHARD_NAME}{vector_funnel.SWAP_JOURNAL_SUFFIX}"
        seen: dict[str, Any] = {}
        delegate = os.rename

        def rename(src: Any, dst: Any, **kwargs: Any) -> Any:
            seen.setdefault("journal_present", journal.is_file())
            seen.setdefault("names", json.loads(journal.read_text(encoding="utf-8"))
                            if journal.is_file() else None)
            return delegate(src, dst, **kwargs)

        with mock.patch("os.rename", rename):
            answer = self.swap("evidence.db.new")

        self.assertEqual(answer.get("status"), "OK", answer)
        self.assertTrue(seen.get("journal_present"),
                        "the first cutover rename ran before the intent was recorded")
        self.assertEqual(seen["names"]["replacement"], "evidence.db.new", seen)
        self.assertTrue(str(seen["names"]["retired"]).startswith(
            f"{SHARD_NAME}{vector_funnel.RETIRED_SUFFIX}"), seen)

    def test_the_success_path_still_performs_exactly_two_renames(self) -> None:
        """``tests/_crash_seams.py``'s ``SWAP_PHASES`` pins ordinals 1 and 2 to the retire and the
        install, counted over every rename inside the shard directory. Recording the intent is a
        write, not a rename, precisely so those ordinals keep meaning what they say."""
        self.seed("old")
        self.build_replacement("evidence.db.new", "new")
        renames: list[str] = []
        delegate = os.rename
        root_key = os.path.normcase(str(self.root))

        def rename(src: Any, dst: Any, **kwargs: Any) -> Any:
            if os.path.normcase(os.path.dirname(os.path.abspath(os.fspath(dst)))) == root_key:
                renames.append(f"{Path(os.fspath(src)).name} -> {Path(os.fspath(dst)).name}")
            return delegate(src, dst, **kwargs)

        with mock.patch("os.rename", rename):
            self.assertEqual(self.swap("evidence.db.new").get("status"), "OK")

        self.assertEqual(len(renames), 2, renames)

    def test_a_completed_cutover_leaves_no_journal_behind(self) -> None:
        self.seed("old")
        self.build_replacement("evidence.db.new", "new")
        self.assertEqual(self.swap("evidence.db.new").get("status"), "OK")
        self.assertFalse((self.root / f"{SHARD_NAME}{vector_funnel.SWAP_JOURNAL_SUFFIX}").exists())

    def test_a_rolled_back_cutover_leaves_no_journal_behind(self) -> None:
        """The rollback put the shard back, so the intent is spent: leaving it would tell the next
        start to undo a cutover that already unwound itself."""
        self.seed("old")
        self.build_replacement("evidence.db.new", "new")
        with _failing_install(self.shard):
            self.swap("evidence.db.new")
        self.assertEqual(self.chunk_ids(), ["old"])
        self.assertFalse((self.root / f"{SHARD_NAME}{vector_funnel.SWAP_JOURNAL_SUFFIX}").exists())

    def test_a_journal_naming_a_file_outside_the_retired_namespace_is_not_obeyed(self) -> None:
        """The journal is a marker, not an instruction. It can only ever name a file this funnel
        itself retired, so a hand-planted one cannot install a database of someone else's choosing."""
        self.seed("real")
        self.service.conn.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()
        self.service.close()
        intruder = self.build_replacement("intruder.db", "intruder")
        os.unlink(self.shard)
        journal = self.root / f"{SHARD_NAME}{vector_funnel.SWAP_JOURNAL_SUFFIX}"
        journal.write_text(json.dumps({"retired": intruder.name, "replacement": "x"}),
                           encoding="utf-8")

        outcome = vector_funnel.resolve_swap_journal(self.shard)

        self.assertNotEqual(outcome.get("state"), "restored", outcome)
        self.assertFalse(self.shard.exists(), "a hand-written journal installed a chosen database")
        self.assertTrue(intruder.is_file(), "and it must not be moved either")


class ReopenNeverFabricatesAShardTest(_CutoverCase):
    """The other half of "recovery must run before the connect": the funnel must not manufacture the
    very shard that would make a later recovery decide there is nothing to recover."""

    def cutover_that_cannot_roll_back(self) -> dict[str, Any]:
        """Both renames onto the shard name refused — the live shard is retired, the install fails,
        and the rollback fails too. A transient sharing violation on Windows produces exactly this."""
        self.seed("old")
        self.build_replacement("evidence.db.new", "new")
        with _failing_shard_install(self.shard):
            return self.swap("evidence.db.new")

    def test_no_empty_shard_is_created_where_the_corpus_should_be(self) -> None:
        self.cutover_that_cannot_roll_back()
        self.assertFalse(self.shard.exists(),
                         "the reopen created an empty database over the corpus's own name")
        self.assertEqual(len(self.retired()), 1, "the retired copy still holds the corpus")

    def test_the_funnel_retires_with_a_coded_denial_instead_of_serving_nothing(self) -> None:
        answer = self.cutover_that_cannot_roll_back()
        self.assertEqual(answer.get("status"), "DENIED", answer)
        self.assertEqual(answer.get("code"), "DENIED_VECTOR_SHARD_UNUSABLE", answer)
        self.assertTrue(self.service.stop_event.is_set(),
                        "a funnel owning no shard must retire so a successor can own the corpus")

    def test_the_intent_survives_so_the_next_start_recovers_the_corpus(self) -> None:
        self.cutover_that_cannot_roll_back()
        self.assertTrue((self.root / f"{SHARD_NAME}{vector_funnel.SWAP_JOURNAL_SUFFIX}").is_file(),
                        "the intent must outlive a cutover that left the shard name empty")

        start_of_funnel_recovery(self.shard)
        self.service = FunnelService(CORPUS_ID, CORPUS_TYPE, self.shard)
        self.addCleanup(self.service.close)

        self.assertEqual(self.chunk_ids(), ["old"])


class _Stop(Exception):
    """Raised in place of constructing the service, so ``run_funnel`` stops at that exact boundary."""


class RecoveryRunsBeforeTheShardIsOpenedTest(unittest.TestCase):
    """``run_funnel`` is where the ordering lives, and the ordering is the property: ``FunnelService``
    CREATES a missing shard, so a resolver that ran after it would find a shard present and conclude
    there was nothing to recover."""

    def setUp(self) -> None:
        clear_violations()
        self.addCleanup(assert_no_violations)
        root = temp_test_root("kaizen-s1-start-")
        self.root = Path(root.__enter__())
        self.addCleanup(root.__exit__, None, None, None)
        self.shard = guard_path(self.root / SHARD_NAME, test_root=self.root)
        self.observed: dict[str, Any] = {}

    def start(self) -> int | None:
        """Drive the real ``run_funnel`` up to the moment it would open the shard.

        Returns its exit code, or ``None`` when it reached the service — which the stub reports by
        recording what the shard looked like at that instant and stopping.
        """
        runtime = guard_path(self.root / "runtime", test_root=self.root)

        def service(*args: Any, **kwargs: Any) -> Any:
            self.observed["present"] = self.shard.is_file()
            self.observed["bytes"] = self.shard.read_bytes() if self.shard.is_file() else None
            raise _Stop()

        with mock.patch.object(vector_funnel, "FunnelService", service), \
                mock.patch("kaizen_components.vector_registry.funnel_runtime_dir",
                           return_value=runtime), \
                mock.patch("kaizen_components.vector_registry.corpus_row",
                           return_value={"corpus_id": CORPUS_ID, "corpus_type": CORPUS_TYPE}), \
                mock.patch("kaizen_components.vector_registry.shard_file", return_value=self.shard), \
                mock.patch("kaizen_components.vector_registry.record_funnel"), \
                mock.patch("kaizen_components.code_vectors.status_projection"
                           ".record_funnel_identity"):
            try:
                return vector_funnel.run_funnel(CORPUS_ID)
            except _Stop:
                return None

    def test_run_funnel_resolves_a_journalled_cutover_before_it_opens_the_shard(self) -> None:
        retired = Path(f"{self.shard}{vector_funnel.RETIRED_SUFFIX}dead")
        retired.write_bytes(b"the corpus, under the name the journal records")
        Path(f"{self.shard}{vector_funnel.RETIRED_SUFFIX}0000").write_bytes(b"older litter")
        Path(f"{self.shard}{vector_funnel.SWAP_JOURNAL_SUFFIX}").write_text(
            json.dumps({"retired": retired.name, "replacement": "rebuild.db"}), encoding="utf-8")

        self.assertIsNone(self.start(), "the funnel must reach the shard it can recover")

        self.assertTrue(self.observed["present"],
                        "an ambiguous residue must be resolved BEFORE the shard is opened")
        self.assertEqual(self.observed["bytes"], b"the corpus, under the name the journal records")

    def test_a_residue_nothing_can_name_stops_the_start_instead_of_serving_an_empty_corpus(
            self) -> None:
        """Residue predating the journal, with no single candidate to promote. Opening the shard
        here creates one — and a corpus that reports zero vectors while both databases sit intact
        beside it is data loss the next rebuild would make permanent."""
        for token in ("0000", "dead"):
            Path(f"{self.shard}{vector_funnel.RETIRED_SUFFIX}{token}").write_bytes(b"a candidate")

        self.assertEqual(self.start(), 2, "the funnel opened a shard it could not identify")

        self.assertFalse(self.observed, "the service must not be constructed at all")
        self.assertFalse(self.shard.exists(), "no empty shard may be left where the corpus belongs")
        self.assertEqual(len(list(self.root.glob(f"{SHARD_NAME}{vector_funnel.RETIRED_SUFFIX}*"))),
                         2, "every artefact stays recoverable by the owner")


def _failing_shard_install(shard: Path):
    """Refuse every rename that would take the shard's own name — the install AND its rollback."""
    delegate = os.rename
    target = os.path.normcase(os.path.abspath(str(shard)))

    def rename(src: Any, dst: Any, **kwargs: Any) -> Any:
        if os.path.normcase(os.path.abspath(os.fspath(dst))) == target:
            raise OSError("the shard name could not be taken")
        return delegate(src, dst, **kwargs)

    return mock.patch("os.rename", rename)


__all__ = [
    "RecoveryRunsBeforeTheShardIsOpenedTest",
    "ReopenNeverFabricatesAShardTest",
    "ShardNamespaceIsReservedTest",
    "SnapshotCertifiesOnlyBytesItWroteTest",
    "TornCutoverIsResolvedNotMaskedTest",
]
