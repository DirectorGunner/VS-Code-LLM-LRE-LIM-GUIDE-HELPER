"""Deterministic Windows reproduction of the pyturso closed-connection handle defect (plan task 9.3).

Ruling P-04 defers the pyturso qualification and holds the `pyturso==0.6.1` pin (`requirements-kaizen.txt:3`).
It also rules that an upgrade "may be adopted only on a deterministic in-repo reproduction, never on a version
number", because upstream publishes no changelog for 0.7.1 or 0.7.2. This module is that reproduction, and it
is the acceptance criterion a future qualification runs against a candidate build.

What is actually wrong, established by experiment rather than repeated from the memo:

``Connection.close()`` closes the connection *logically* — a later ``execute`` raises ``DatabaseError:
Internal error: Connection closed`` — but does **not** release the Windows file handle. The handle is released
when the ``Connection`` object is **deallocated**. Under 0.6.1 the two events are separate, and only the second
frees the file.

That distinction is the whole fixture. The obvious way to write this test — connect, close, drop the
connection, attempt the replace — is **already green under 0.6.1**, because dropping the last reference
deallocates the object and releases the handle. Such a test would pass identically before and after a fix and
would prove nothing. The discriminating experiment therefore **holds a strong reference to the closed
connection** across the assertion, which is also what removes garbage collection from the experiment entirely:
nothing is being waited for, so there is no timing, no ``gc`` pass, and no process exit in the causal chain.

Holding the reference is not an artificial constraint. It is the state ``vector_funnel``'s ``_swap`` is in when
it cuts over: it calls ``self.conn.close()``, then renames, and only rebinds ``self.conn`` afterwards in
``_reopen_shard`` — so across the whole rename window the daemon holds a closed connection whose handle is
still open, which is exactly why that code renames instead of replacing. Cited by symbol rather than by line
because that module is being restructured; the sequence, not any line number, is what this fixture pins.

The witness is a Win32 exclusive open rather than the rename itself. ``CreateFileW`` with a share mode of 0
succeeds only when no other handle is open on the file and reports ``ERROR_SHARING_VIOLATION`` otherwise, so it
observes the handle directly and cannot be satisfied by the rename workaround that hides it. ``os.replace`` is
recorded alongside because it is the production-relevant consequence, not because it is the evidence.

Three probes, and a qualification needs all three:

``probe_detector``          control. A plain ``open()`` handle blocks ``os.replace`` and blocks rename-away, and
                            closing it unblocks both. Establishes that the witnesses mean what is claimed on
                            this filesystem, so a failure of the acceptance probe cannot be blamed on them.
``probe_closed_release``    ACCEPTANCE. Fails while the defect is present. Green only when ``close()`` itself
                            releases the handle.
``probe_rename_available``  the second acceptance criterion, and the one that is green today. The zombie handle
                            carries ``FILE_SHARE_DELETE``, so the shard name can still be renamed away. A build
                            that leaked the handle *and* dropped share-delete would break the swap path
                            outright, which no version number would reveal.

Run standalone against any candidate build, optionally on the volume the shard really lives on, since handle
semantics are a filesystem property::

    python -m tests.pyturso_handle_cases.probe [working-directory]
"""

from __future__ import annotations

import ctypes
import gc
import os
import sys
from pathlib import Path
from typing import Any

WINDOWS = os.name == "nt"

# CreateFileW, share mode 0: an exclusive open that only an unheld file grants.
_GENERIC_READ = 0x80000000
_OPEN_EXISTING = 3
_FILE_ATTRIBUTE_NORMAL = 0x00000080
_INVALID_HANDLE_VALUE = -1
ERROR_SHARING_VIOLATION = 32
ERROR_ACCESS_DENIED = 5

_SIDECARS = ("-wal", "-shm")


def _kernel32():
    from ctypes import wintypes

    library = ctypes.WinDLL("kernel32", use_last_error=True)
    library.CreateFileW.argtypes = (
        wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID,
        wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE,
    )
    library.CreateFileW.restype = wintypes.HANDLE
    library.CloseHandle.argtypes = (wintypes.HANDLE,)
    library.CloseHandle.restype = wintypes.BOOL
    return library


def _require_windows() -> None:
    if not WINDOWS:
        raise RuntimeError("the pyturso handle reproduction is a Windows fixture; POSIX renames over open files")


def handle_witness(path: Path) -> tuple[bool, int]:
    """``(a handle is open on path, winerror)`` from an exclusive share-mode-0 ``CreateFileW``.

    Direct observation of the defect: no rename, no delete, nothing the workaround can satisfy. A file nobody
    holds opens exclusively; a file anybody holds reports ``ERROR_SHARING_VIOLATION``.
    """
    _require_windows()
    library = _kernel32()
    handle = library.CreateFileW(
        str(path), _GENERIC_READ, 0, None, _OPEN_EXISTING, _FILE_ATTRIBUTE_NORMAL, None
    )
    if handle == ctypes.c_void_p(_INVALID_HANDLE_VALUE).value:
        return True, ctypes.get_last_error()
    library.CloseHandle(handle)
    return False, 0


def _attempt(action) -> int | None:
    """Run a filesystem action; return ``None`` when it succeeded or the ``winerror`` when it was refused."""
    try:
        action()
    except OSError as error:
        return int(getattr(error, "winerror", 0) or error.errno or 0)
    return None


def _drop_sidecars(path: Path) -> None:
    """Remove ``-wal``/``-shm``, as ``vector_funnel._swap`` does, so only the main file is in question."""
    for suffix in _SIDECARS:
        sidecar = path.parent / (path.name + suffix)
        if sidecar.exists():
            sidecar.unlink()


def build_closed_shard(path: Path) -> Any:
    """Create a shard at ``path`` and return its **closed but still referenced** connection.

    Returning the connection is the point. The caller owns the reference for the length of the experiment, so
    ``close()`` is the only release opportunity the runtime is given.
    """
    import turso

    connection = turso.connect(str(path), isolation_level=None)
    connection.execute("CREATE TABLE IF NOT EXISTS handle_probe (id INTEGER PRIMARY KEY)")
    connection.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()
    connection.close()
    _drop_sidecars(path)
    return connection


def probe_detector(root: Path) -> dict[str, Any]:
    """Control: prove both witnesses discriminate on this filesystem, using an ordinary Python file handle.

    Also records that an ordinary handle refuses rename-away. That is what makes ``probe_rename_available``
    a statement about pyturso's share mode rather than about Windows being permissive.
    """
    _require_windows()
    work = root / "detector"
    work.mkdir(parents=True, exist_ok=True)
    target = work / "held.bin"
    source = work / "source.bin"
    target.write_bytes(b"target")
    source.write_bytes(b"source")
    handle = open(target, "rb")
    try:
        held_open, held_winerror = handle_witness(target)
        replace_held = _attempt(lambda: os.replace(source, target))
        rename_held = _attempt(lambda: os.rename(target, work / "moved.bin"))
    finally:
        handle.close()
    free_open, _ = handle_witness(target)
    replace_free = _attempt(lambda: os.replace(source, target))
    return {
        "handle_open_while_held": held_open,
        "handle_winerror_while_held": held_winerror,
        "replace_winerror_while_held": replace_held,
        "rename_winerror_while_held": rename_held,
        "handle_open_after_close": free_open,
        "replace_winerror_after_close": replace_free,
    }


def probe_closed_release(root: Path) -> dict[str, Any]:
    """ACCEPTANCE: does ``close()`` release the file handle while the connection is still referenced?

    The replacement is plain bytes rather than a second database, so the only pyturso-held handle in the
    experiment is the one on the target — the denial cannot be attributed to the source.

    ``released_after_deallocation`` is diagnostic, not part of the criterion. It records where the release
    actually happens under 0.6.1 and is the fact that proves a drop-the-reference version of this fixture
    would be vacuous. It is the only value here that involves ``gc`` at all.
    """
    _require_windows()
    work = root / "acceptance"
    work.mkdir(parents=True, exist_ok=True)
    shard = work / "shard.db"
    replacement = work / "replacement.bin"
    connection = build_closed_shard(shard)
    replacement.write_bytes(b"replacement payload")
    handle_open, winerror = handle_witness(shard)
    replace_winerror = _attempt(lambda: os.replace(replacement, shard))
    reference_alive = connection is not None
    del connection
    gc.collect()
    released_open, _ = handle_witness(shard)
    return {
        "handle_open_after_close": handle_open,
        "handle_winerror_after_close": winerror,
        "replace_winerror_after_close": replace_winerror,
        "reference_held_during_assertion": reference_alive,
        "released_after_deallocation": not released_open,
    }


def probe_rename_available(root: Path) -> dict[str, Any]:
    """Is the rename-swap workaround still available — does the zombie handle still permit share-delete?

    Mirrors ``vector_funnel._swap``: rename the live shard away, rename the replacement in, unlink the retired
    file. Both connections stay referenced, which is the state ``_swap`` is genuinely in — the ``probe`` local
    it used to validate the candidate and ``self.conn`` are both live across the renames.

    Deliberately does **not** attempt the in-place replace first. On a build that had fixed the defect that
    attempt would *succeed*, consuming the candidate and leaving the rest of the chain renaming a file that no
    longer exists — the probe would then report a broken swap path on precisely the build that fixed it. The
    replace is measured in isolation by ``probe_closed_release`` instead, where nothing follows it.
    """
    _require_windows()
    work = root / "workaround"
    work.mkdir(parents=True, exist_ok=True)
    shard = work / "shard.db"
    candidate = work / "candidate.db"
    retired = work / "shard.db.retired-fixture"
    shard_connection = build_closed_shard(shard)
    candidate_connection = build_closed_shard(candidate)
    facts = {
        "handle_open_on_shard": handle_witness(shard)[0],
        "rename_winerror_shard_to_retired": _attempt(lambda: os.rename(shard, retired)),
        "rename_winerror_candidate_to_shard": _attempt(lambda: os.rename(candidate, shard)),
        "unlink_winerror_retired": _attempt(lambda: os.unlink(retired)),
    }
    facts["retired_name_gone"] = not retired.exists()
    facts["shard_name_present"] = shard.exists()
    del shard_connection
    del candidate_connection
    gc.collect()
    return facts


def run_probes(root: Path) -> dict[str, dict[str, Any]]:
    """Every probe against one working root. Each probe drops its connections before returning."""
    return {
        "detector": probe_detector(root),
        "acceptance": probe_closed_release(root),
        "workaround": probe_rename_available(root),
    }


def _verdicts(results: dict[str, dict[str, Any]]) -> list[tuple[str, bool, str]]:
    """``(name, holds, meaning)`` for each criterion, in the order a qualification reads them."""
    detector = results["detector"]
    acceptance = results["acceptance"]
    workaround = results["workaround"]
    return [
        (
            "detector-valid",
            bool(detector["handle_open_while_held"])
            and detector["replace_winerror_while_held"] is not None
            and detector["rename_winerror_while_held"] is not None
            and not detector["handle_open_after_close"]
            and detector["replace_winerror_after_close"] is None,
            "an ordinary open handle is observable here and closing it releases the file",
        ),
        (
            "close-releases-handle",
            not bool(acceptance["handle_open_after_close"])
            and acceptance["replace_winerror_after_close"] is None,
            "close() releases the Windows file handle while the connection is still referenced",
        ),
        (
            "rename-swap-available",
            bool(workaround["rename_winerror_shard_to_retired"] is None)
            and workaround["rename_winerror_candidate_to_shard"] is None
            and bool(workaround["shard_name_present"]),
            "the rename-away swap in vector_funnel._swap still works",
        ),
    ]


def main(argv: list[str] | None = None) -> int:
    """Print the qualification verdict. Exit 0 when the defect is gone, 1 while it is present, 2 if unusable."""
    args = list(sys.argv[1:] if argv is None else argv)
    if not WINDOWS:
        print("SKIP  not Windows; POSIX renames over open files, so the criterion does not apply")
        return 2
    try:
        import turso  # noqa: F401
    except ImportError as error:
        print(f"SKIP  pyturso is not importable: {error}")
        return 2
    from importlib.metadata import PackageNotFoundError, version

    try:
        pinned = version("pyturso")
    except PackageNotFoundError:
        pinned = "unknown"

    if args:
        root = Path(os.path.abspath(args[0]))
        root.mkdir(parents=True, exist_ok=True)
        results = run_probes(root)
        location = str(root)
    else:
        from tests._fixture_isolation import temp_test_root

        with temp_test_root(prefix="pyturso-handle-") as root:
            results = run_probes(root)
            location = str(root)

    print(f"pyturso {pinned}  python {'.'.join(str(part) for part in sys.version_info[:3])}  root {location}")
    for section, facts in results.items():
        print(f"\n[{section}]")
        for key, value in facts.items():
            print(f"  {key} = {value}")
    print()
    verdicts = _verdicts(results)
    for name, holds, meaning in verdicts:
        print(f"{'PASS' if holds else 'FAIL'}  {name:24} {meaning}")
    detector_ok = verdicts[0][1]
    if not detector_ok:
        print("\nINCONCLUSIVE  the control failed, so no verdict on pyturso can be drawn from this run")
        return 2
    if not verdicts[1][1]:
        print("\nDEFECT PRESENT  close() does not release the handle; the rename workaround must be retained")
        return 1
    print("\nDEFECT ABSENT  close() releases the handle on this build")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
