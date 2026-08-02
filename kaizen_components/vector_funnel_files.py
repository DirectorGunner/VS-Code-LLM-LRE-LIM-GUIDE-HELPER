"""Vector-funnel shard file validation, recovery, and cutover operations."""

from __future__ import annotations

import json
import os
import secrets
from pathlib import Path
from typing import Any

from .code_vectors.shard_schema import ensure_shard_schema
from .denials import KaizenDenied
from .vector_funnel_contract import (
    SHARD_PRAGMAS, _configure_connection_temp, _deny, _require_mutation_schema,
    _require_read_schema,
)

SHARD_FILE_NAME_LIMIT = 128
STAGING_SUFFIX = ".staging-"
RETIRED_SUFFIX = ".retired-"
SWAP_JOURNAL_SUFFIX = ".swap-journal"
# The database engine's own derived names, which belong to the shard rather than to any caller.
SHARD_SIDECAR_SUFFIXES = ("-wal", "-shm", "-journal")


def _reserved_shard_name(value: str, shard_name: str) -> bool:
    """True for every name the funnel owns: the shard, the engine's sidecars, and this module's own
    cutover artefacts.

    Reserving only ``shard_name`` left the whole derived namespace open, and the sweeps that resolve
    a cutover at the next funnel start are what made that dangerous. Both halves were measured on a
    real funnel. With the shard MISSING, a snapshot named ``<shard>.retired-<hex>`` was the single
    unambiguous candidate and was renamed ONTO the shard â€” a caller-supplied database installed as
    the corpus. With the shard PRESENT, the same name was deleted as litter, silently discarding the
    artefact a backup was about to store. ``<shard>-wal`` is refused for a plainer reason: a
    database written there sits exactly where the live shard's log belongs.
    """
    if value in (shard_name, shard_name + SWAP_JOURNAL_SUFFIX):
        return True
    if any(value == shard_name + suffix for suffix in SHARD_SIDECAR_SUFFIXES):
        return True
    return value.startswith((shard_name + STAGING_SUFFIX, shard_name + RETIRED_SUFFIX))


def _shard_file_name(args: dict[str, Any], field: str, code: str, shard_name: str) -> str:
    """One bounded bare filename in the shard's own directory, or a coded denial.

    ``..`` is refused explicitly rather than left to the bare-name rule: ``Path("..").name`` is
    ``".."``, so a relative-parent name passes "the name equals its own basename" and used to be
    caught only incidentally, by the destination already existing.
    """
    value = args.get(field)
    if not isinstance(value, str) or not value or len(value) > SHARD_FILE_NAME_LIMIT:
        raise KaizenDenied(
            code,
            {"field": field, "expected": f"bare filename of 1..{SHARD_FILE_NAME_LIMIT} characters",
             "received": str(value)[:120]},
            exit_code=2,
        )
    if value != Path(value).name or value in (".", "..") \
            or _reserved_shard_name(value, shard_name):
        raise KaizenDenied(
            code,
            {"field": field,
             "expected": "a bare filename beside the shard, outside the shard's own namespace",
             "received": value[:120]},
            exit_code=2,
        )
    return value


def _verify_shard_copy(path: Path) -> dict[str, Any] | None:
    """Prove a freshly written shard copy is a complete standalone database, or refuse it.

    Two jobs in one open, because both need the same connection. ``integrity_check`` is what makes
    the artefact a *consistent* copy rather than whatever the write produced -- K3 stores this file
    against its hash and never reads it again until a restore needs it. The checkpoint then folds
    the log this probe's own open created, so what the caller moves is a single file: a main
    database plus a stray ``-wal`` is both an incomplete snapshot and litter in the shard directory.
    """
    import turso

    # Existence first, and it is not a formality: ``turso.connect`` CREATES a missing database, so a
    # probe that simply opened the path would manufacture the very file it is meant to verify and
    # then certify it. Measured on this handler before the check existed â€” a ``VACUUM INTO`` whose
    # output landed elsewhere produced ``{"status": "OK", "bytes": 0, "sha256": "e3b0c442â€¦"}``, the
    # hash of empty input, under the caller's name. This is what makes an ``OK`` here a statement
    # about bytes the VACUUM actually wrote.
    if not path.is_file() or path.stat().st_size == 0:
        return _deny("DENIED_VECTOR_SNAPSHOT_INTEGRITY",
                     error="the copy was not written to the path the funnel named")
    try:
        probe = turso.connect(str(path), isolation_level=None)
        _configure_connection_temp(probe)
        try:
            verdict = probe.execute("PRAGMA integrity_check").fetchone()
            probe.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()
        finally:
            probe.close()
    except Exception as error:
        return _deny("DENIED_VECTOR_SNAPSHOT_INTEGRITY", error=str(error)[:300])
    for suffix in ("-wal", "-shm"):
        sidecar = path.parent / (path.name + suffix)
        if sidecar.exists():
            sidecar.unlink()
    if not verdict or str(verdict[0]).lower() != "ok":
        return _deny("DENIED_VECTOR_SNAPSHOT_INTEGRITY", result=str(verdict)[:200])
    return None


def _discard_shard_copy(path: Path) -> None:
    """Remove a staging copy, and any sidecar it left, that never became a caller's snapshot."""
    for candidate in (path, path.with_name(path.name + "-wal"), path.with_name(path.name + "-shm")):
        try:
            candidate.unlink(missing_ok=True)
        except OSError:
            pass


def sweep_retired_shards(shard_path: Path) -> dict[str, Any]:
    """Resolve the ``.retired-<hex>`` residue a cutover leaves beside ``shard_path``.

    Two states that need opposite answers.

    With the shard PRESENT the cutover completed and a retired file is litter. It is deleted here
    rather than by the funnel that made it, because on Windows pyturso's closed-connection handle
    keeps the file delete-pending until that process exits â€” the funnel that retired a shard is the
    one process that can never unlink it, and the next one is the first that can.

    With the shard MISSING the process died between the two renames and the retired file is the
    corpus's ONLY database. Deleting it would turn an interrupted cutover into data loss, so a single
    unambiguous candidate is renamed back. More than one candidate is not guessed at: nothing is
    deleted and nothing is promoted, and every artefact stays where an owner can inspect it.
    """
    prefix = shard_path.name + RETIRED_SUFFIX
    try:
        # Sidecars are excluded from the CANDIDATE set and travel with the database they belong to:
        # counting ``X-wal`` as a second candidate would make an ordinary residue look ambiguous and
        # block the recovery below.
        residue = sorted(entry for entry in shard_path.parent.iterdir()
                         if entry.name.startswith(prefix) and entry.is_file()
                         and not entry.name.endswith(("-wal", "-shm")))
    except OSError:
        return {"restored": None, "removed": [], "pending": []}
    if not residue:
        return {"restored": None, "removed": [], "pending": []}
    if not shard_path.exists():
        if len(residue) != 1:
            return {"restored": None, "removed": [], "pending": [item.name for item in residue]}
        try:
            os.rename(residue[0], shard_path)
        except OSError:
            return {"restored": None, "removed": [], "pending": [residue[0].name]}
        for suffix in ("-wal", "-shm"):
            _move_quietly(residue[0].with_name(residue[0].name + suffix),
                          shard_path.with_name(shard_path.name + suffix))
        return {"restored": residue[0].name, "removed": [], "pending": []}
    removed: list[str] = []
    pending: list[str] = []
    for item in residue:
        try:
            os.unlink(item)
        except OSError:
            pending.append(item.name)
            continue
        removed.append(item.name)
        for suffix in ("-wal", "-shm"):
            try:
                item.with_name(item.name + suffix).unlink(missing_ok=True)
            except OSError:
                pass
    return {"restored": None, "removed": removed, "pending": pending}


def discard_stale_staging(shard_path: Path) -> list[str]:
    """Remove any ``.staging-<hex>`` copy an interrupted ``vector/snapshot`` left beside the shard.

    Unconditionally discardable, and that is the difference from a retired file: a staging copy is by
    construction a COPY of the shard that no caller has ever been told about, so it can never be the
    only surviving database. It exists because the snapshot writes under a name the funnel owns and
    publishes the caller's name only after the copy verifies; a funnel killed mid-VACUUM leaves one,
    and the client cannot clean it up because it never learned the name.
    """
    prefix = shard_path.name + STAGING_SUFFIX
    try:
        stale = sorted(entry for entry in shard_path.parent.iterdir()
                       if entry.name.startswith(prefix) and entry.is_file())
    except OSError:
        return []
    removed: list[str] = []
    for item in stale:
        if item.name.endswith(("-wal", "-shm")):
            continue
        _discard_shard_copy(item)
        if not item.exists():
            removed.append(item.name)
    return removed


def _swap_journal(shard_path: Path) -> Path:
    return shard_path.with_name(shard_path.name + SWAP_JOURNAL_SUFFIX)


def _unlink_quietly(path: Path) -> None:
    """Remove a marker whose absence is the normal case and whose removal must never raise."""
    try:
        path.unlink(missing_ok=True)
    except OSError:
        pass


def _record_swap_intent(shard_path: Path, retired: Path, candidate: Path) -> Path:
    """Name the two files of a cutover BEFORE the first rename moves either of them.

    The directory alone cannot answer "which ``.retired-`` file is the corpus" once more than one
    exists, and more than one is the ordinary Windows shape: pyturso never releases a closed
    connection's handle, so the funnel that retires a shard is the one process that can never unlink
    it, and a later interrupted cutover finds the previous one's litter still beside it.
    ``sweep_retired_shards`` is right to refuse to guess between them, but refusing leaves the shard
    NAME empty, and ``FunnelService`` then creates a database there â€” the corpus comes back looking
    healthy and empty rather than broken.

    A write rather than a rename, deliberately: ``tests/_crash_seams.py``'s ``SWAP_PHASES`` locates
    the cutover boundaries by counting renames inside the shard directory, so adding one would move
    the ordinals its drills are pinned to.
    """
    journal = _swap_journal(shard_path)
    journal.write_text(json.dumps({"retired": retired.name, "replacement": candidate.name}),
                       encoding="utf-8")
    return journal


def resolve_swap_journal(shard_path: Path) -> dict[str, Any]:
    """Settle an interrupted cutover from its recorded intent, before the shard is opened.

    Runs ahead of ``sweep_retired_shards`` and answers the case that sweep cannot: the retired file
    is identified by NAME rather than by being the only candidate, so litter beside it changes
    nothing. A shard already in place means the cutover ended â€” installed, or rolled back by the
    funnel itself â€” and the intent is spent.

    The journal is a marker, never an instruction. Only a name this funnel could itself have
    minted is acted on, so a hand-written journal cannot make the next start install a database of
    someone else's choosing.
    """
    journal = _swap_journal(shard_path)
    try:
        record = json.loads(journal.read_text(encoding="utf-8"))
    except OSError:
        return {"state": "none", "restored": None}
    except ValueError:
        record = {}
    if shard_path.exists():
        _unlink_quietly(journal)
        return {"state": "stale", "restored": None}
    retired = record.get("retired") if isinstance(record, dict) else None
    prefix = shard_path.name + RETIRED_SUFFIX
    if not isinstance(retired, str) or Path(retired).name != retired \
            or not retired.startswith(prefix):
        return {"state": "unresolved", "restored": None}
    source = shard_path.parent / retired
    if not source.is_file():
        return {"state": "unresolved", "restored": None}
    try:
        os.rename(source, shard_path)
    except OSError:
        return {"state": "unresolved", "restored": None}
    for suffix in ("-wal", "-shm"):
        _move_quietly(source.with_name(source.name + suffix),
                      shard_path.with_name(shard_path.name + suffix))
    _unlink_quietly(journal)
    return {"state": "restored", "restored": retired}


def _move_quietly(source: Path, target: Path) -> None:
    """Carry a sidecar along with the database it belongs to; its absence is the normal case.

    The cutover unlinks both sidecars before it renames, so a genuine residue has none. Moving one
    that does exist costs nothing and keeps any committed-but-uncheckpointed frame with its file.
    """
    try:
        if source.exists() and not target.exists():
            os.rename(source, target)
    except OSError:
        pass

class FunnelFileMixin:
    """Funnel-owned PRAGMA, snapshot, swap, and reopen operations."""

    def _pragma(self, args: dict[str, Any]) -> dict[str, Any]:
        name = str(args.get("name") or "")
        if name not in SHARD_PRAGMAS:
            return _deny("DENIED_VECTOR_PRAGMA_UNKNOWN", name=name)
        row = self.conn.execute(f"PRAGMA {name}").fetchone()
        return {"status": "OK", "value": row[0] if row else None}

    def _snapshot(self, args: dict[str, Any]) -> dict[str, Any]:
        """Funnel-owned VERIFIED shard copy for K3 (ARC-054): the one process allowed to open this
        shard writes a standalone ``VACUUM INTO`` copy of it, under the dispatch lock that already
        serializes every other op, so no writer can tear the output.

        The destination is a bare name in the shard's own directory, never a path -- the same rule
        ``_swap``'s replacement obeys, and for the same reason: a token-holding client must not be
        able to make the funnel write anywhere on the machine. The caller moves the finished file
        wherever its backup lives.

        Writing under a staging name the FUNNEL mints buys two properties at once. The request never
        becomes SQL text: pyturso 0.6.1 accepts no bound parameter in ``VACUUM INTO`` -- it is a
        parse error -- so the funnel naming its own destination is the only construction that keeps
        the caller's name out of the statement. And the copy is integrity-checked BEFORE it is
        renamed into place, so the name the caller asked for never exists holding bytes nobody
        verified: K3 moves this file into a backup on the strength of its hash alone.
        """
        from .hashing import file_sha256

        _require_read_schema(args)
        name = _shard_file_name(args, "name", "DENIED_VECTOR_SNAPSHOT_NAME", self.shard_path.name)
        target = self.shard_path.parent / name
        if target.exists():
            return _deny("DENIED_VECTOR_SNAPSHOT_EXISTS", path=str(target))
        staging = self.shard_path.parent / (
            f"{self.shard_path.name}{STAGING_SUFFIX}{secrets.token_hex(8)}")
        # Turso requires a string literal here rather than a bound parameter, and there is no
        # escaping to fall back on. Measured under 0.6.1: ``VACUUM INTO 'o''quote.db'`` is accepted
        # and writes a file named ``o''quote.db`` â€” the doubling is never undone â€” while the
        # undoubled form ends the literal early and is a syntax error. An apostrophe anywhere in the
        # path is therefore inexpressible, and the honest answer is a coded refusal rather than a
        # copy written to a name this funnel would never look at.
        if "'" in str(staging):
            return _deny("DENIED_VECTOR_SNAPSHOT_PATH", path=str(self.shard_path.parent),
                         required_action="move the corpus to a path without an apostrophe: "
                                         "pyturso 0.6.1 cannot express one in VACUUM INTO")
        literal = str(staging)
        try:
            self.conn.execute(f"VACUUM INTO '{literal}'")
            refusal = _verify_shard_copy(staging)
            if refusal is None:
                # Measured on the staging file and returned unchanged: the bytes hashed here are the
                # bytes the rename publishes, because a rename moves a file rather than rewriting it.
                produced = {"status": "OK", "name": name, "bytes": staging.stat().st_size,
                            "sha256": file_sha256(staging)}
                os.rename(staging, target)
                return produced
        except Exception:
            _discard_shard_copy(staging)
            raise
        _discard_shard_copy(staging)
        return refusal

    def _swap(self, args: dict[str, Any]) -> dict[str, Any]:
        """Funnel-owned bulk-rebuild cutover (ARC-054): quiesce -> close -> replace -> reopen.

        The builder writes its replacement next to the shard (name only, same directory â€” never a
        path); a non-funnel rename over the open shard handle would violate exclusivity and fails
        on Windows outright. Validation is fail-closed: any pre-replace failure leaves the current
        shard serving. WAL sidecars are checkpointed and removed on both files before the replace
        so neither database can recover the other's log.

        Every outcome after the connection closes is a coded answer, because there is no state in
        which returning a generic error is useful here: a failed replace has rolled back and the old
        shard is serving; a failed reopen means this daemon no longer owns anything and must retire
        so a successor can. ``retired_pending`` counts the retired copies Windows would not let this
        process unlink -- the next funnel start sweeps them (``sweep_retired_shards``)."""
        import turso

        _require_mutation_schema(args)
        name = _shard_file_name(args, "replacement", "DENIED_VECTOR_SWAP_NAME",
                                self.shard_path.name)
        candidate = self.shard_path.parent / name
        if not candidate.is_file():
            return _deny("DENIED_VECTOR_SWAP_MISSING", path=str(candidate))
        preserved_tests: dict[str, Any] | None = None
        try:
            from .test_data_store import preserve_test_rows

            probe = turso.connect(str(candidate), isolation_level=None)
            _configure_connection_temp(probe)
            try:
                verdict = probe.execute("PRAGMA integrity_check").fetchone()
                ensure_shard_schema(probe, self.corpus_type)
                preserved_tests = preserve_test_rows(self.conn, probe)
                probe.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()
            finally:
                probe.close()
            if not verdict or str(verdict[0]).lower() != "ok":
                return _deny("DENIED_VECTOR_SWAP_INTEGRITY", result=str(verdict))
        except Exception as error:
            return _deny("DENIED_VECTOR_SWAP_INVALID", error=str(error)[:300])
        self.conn.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()
        self.conn.close()
        retired = self.shard_path.parent / (
            f"{self.shard_path.name}{RETIRED_SUFFIX}{secrets.token_hex(4)}")
        replace_error: str | None = None
        try:
            self._replace_shard(candidate, retired)
        except OSError as error:
            replace_error = str(error)[:300]
        finally:
            # Reopened whether or not the replace worked: a rolled-back cutover must leave a funnel
            # that still serves the shard it never replaced.
            unusable = self._reopen_shard()
        if unusable is not None:
            return unusable
        if replace_error is not None:
            return _deny("DENIED_VECTOR_SWAP_REPLACE", error=replace_error,
                         required_action="the live shard was rolled back and is serving; retry the "
                                         "swap once whatever held the replacement has released it")
        residue = sweep_retired_shards(self.shard_path)
        return {"status": "OK", "swapped": True,
                "shard_bytes": self.shard_path.stat().st_size if self.shard_path.exists() else 0,
                "retained_tests": preserved_tests,
                "retired_pending": len(residue["pending"])}

    def _replace_shard(self, candidate: Path, retired: Path) -> None:
        """The rename cutover itself, with the live shard restored on ANY failure of the install.

        The rollback catches ``BaseException`` rather than ``OSError`` on purpose: between the two
        renames the shard PATH does not exist, so an interruption that skipped the rollback would
        leave the reopen to create a fresh empty shard beside a retired file holding the real data.
        It is conditional on the shard path being absent, because rename is atomic with respect to
        the name: a failure raised AFTER the install took effect must not undo it.

        A killed process runs neither the rollback nor anything else, which is what the swap journal
        is for: it is written before the first rename and removed only once the shard NAME holds a
        database again, so it survives exactly the states a later process cannot read off the
        directory.
        """
        for stale in (self.shard_path, candidate):
            for suffix in ("-wal", "-shm"):
                sidecar = stale.parent / (stale.name + suffix)
                if sidecar.exists():
                    sidecar.unlink()
        journal = _record_swap_intent(self.shard_path, retired, candidate)
        try:
            # pyturso 0.6.1 never releases a closed connection's Windows file handle, so an
            # in-place replace stays denied for the daemon's lifetime. The zombie handle FOLLOWS
            # the file object, not the name: rename the live shard away (frees the name), rename
            # the replacement in, then unlink the retired file (delete-pending until process exit).
            os.rename(self.shard_path, retired)
            try:
                os.rename(candidate, self.shard_path)
            except BaseException:
                if not self.shard_path.exists():
                    os.rename(retired, self.shard_path)
                raise
        finally:
            # A shard back under its own name means the cutover finished one way or the other, so
            # the intent is spent. An empty shard name is the one state worth recording.
            if self.shard_path.exists():
                _unlink_quietly(journal)

    def _reopen_shard(self) -> dict[str, Any] | None:
        """Reopen after the cutover, or retire this funnel with a coded terminal denial.

        ARC-054 ends the swap at "reopen"; a daemon that cannot complete it holds the corpus's
        lifetime lock while owning nothing. Setting ``stop_event`` is what releases that lock, and
        releasing it is what lets a successor open the shard â€” which is the only way one usable
        owner survives this failure.
        """
        import turso

        # A reopen must never CREATE the shard. When both cutover renames fail the shard NAME is
        # empty and the retired copy is the corpus; connecting here would fabricate an empty
        # database under the corpus's own name, and the next funnel start â€” seeing a shard present â€”
        # would delete that retired copy as litter. Retiring instead preserves both the journal and
        # the retired file, which is what the successor recovers from.
        if not self.shard_path.exists():
            return self._retire("the cutover left the shard name empty; the retired copy holds the "
                                "corpus and the next start restores it")
        try:
            self.conn = turso.connect(str(self.shard_path), isolation_level=None)
            _configure_connection_temp(self.conn)
            ensure_shard_schema(self.conn, self.corpus_type)
        except Exception as error:
            return self._retire(str(error)[:300])
        return None

    def _retire(self, error: str) -> dict[str, Any]:
        """Answer every later operation with one coded denial, and release the lifetime lock.

        ``stop_event`` is the release, and releasing is the only thing that lets a successor open
        the shard â€” which is how "preserve one usable owner" survives a funnel that owns nothing.
        """
        self.unusable = _deny(
            "DENIED_VECTOR_SHARD_UNUSABLE",
            corpus_id=self.corpus_id,
            error=error,
            required_action="this funnel is retiring; retry the operation, which starts a "
                            "successor that opens the shard",
        )
        self.stop_event.set()
        return self.unusable
