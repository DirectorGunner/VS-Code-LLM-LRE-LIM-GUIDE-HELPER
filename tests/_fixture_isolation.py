"""Fixture isolation guard and throwaway fixture factories (plan task 0.4).

Every test path passes ``guard_path`` before a file is opened, created, or a directory made. The
guard refuses the live control database, vector shard root, and complete ``AI/runtime`` plane; it
also refuses any reparse point (Windows junction or directory symlink included) and any
path resolving outside the caller's declared test root.

Two properties make the refusal load-bearing. First, the anchors are derived from the **engine
tree** — this file's own repository — and never from ``KAIZEN_REPO_ROOT``, which
``kaizen_components/paths.py:17-18`` rebinds from the environment; a test that redirects the
environment therefore cannot disarm the guard. Second, ``LiveArtifactViolation`` subclasses
``BaseException``, so an ``except Exception:`` in code under test cannot swallow it, and every
refusal is also appended to a module-level ledger that ``assert_no_violations`` reads.

The deterministic allocator owns the run root; this module allocates strict numbered fixture
components beneath the inherited context and removes them without suppressing cleanup failures.
"""

from __future__ import annotations

import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

from kaizen_components.workspace_allocation import (
    TEST_RUN_ID_ENV,
    TEST_TEMP_ROOT_ENV,
    allocate_test_component,
    cleanup_test_component,
    cleanup_test_context,
    resolve_test_context,
)

ENGINE_ROOT = Path(__file__).resolve().parents[1]

# The live data plane, relative to a plane root. Order is load-bearing only for the paired
# real/synthetic comparison in the guard tests.
#
# The last three are WIDER than plan task 0.4, which named only kaizen.db, AI/db/vectors and the
# runtime root. They are live artifacts by the same derivation -- ``paths.py:26,31,32`` hang
# FLEET_DB_PATH, EXPORT_ROOT and MANIFEST_ROOT off the same DB_ROOT as DB_PATH -- and a fixture
# aimed at one of them was previously refused only incidentally, as ``outside-test-root``, which
# stops refusing as soon as a test declares a root that contains it.
LIVE_RELATIVE = (
    Path("AI") / "db" / "kaizen.db",
    Path("AI") / "db" / "vectors",
    Path("AI") / "runtime",
    Path("AI") / "db" / "fleet.db",
    Path("AI") / "db" / "exports",
    Path("AI") / "db" / "manifests",
)

_VIOLATIONS: list[str] = []


class LiveArtifactViolation(BaseException):
    """A refused test path. Subclasses BaseException so ``except Exception:`` cannot absorb it."""

    def __init__(self, reason: str, path: Path, detail: str = "") -> None:
        super().__init__(f"{reason}: {path}{f' ({detail})' if detail else ''}")
        self.reason = reason
        self.path = path


def live_anchors(root: str | os.PathLike[str] | None = None) -> tuple[Path, ...]:
    """The refused live-plane anchors under ``root`` (default: the engine tree, never the environment)."""
    base = Path(os.path.abspath(root)) if root is not None else ENGINE_ROOT
    return tuple(base / relative for relative in LIVE_RELATIVE)


def violations() -> tuple[str, ...]:
    """Every refusal recorded since the last ``clear_violations`` — detectable even if one was caught."""
    return tuple(_VIOLATIONS)


def clear_violations() -> None:
    _VIOLATIONS.clear()


def assert_no_violations() -> None:
    """Fail if any live-path refusal was raised, whether or not the caller swallowed it."""
    if _VIOLATIONS:
        raise AssertionError(f"fixture isolation was violated: {_VIOLATIONS}")


def inherited_test_root() -> Path:
    """Return the validated outer-run root; refuse implicit or partial test allocation.

    Test writers use this helper when an API requires an explicit parent directory. The canonical
    runner owns allocation and cleanup, so importing or invoking a test directly without the exact
    inherited pair fails before any filesystem creation.
    """
    run_id = os.environ.get(TEST_RUN_ID_ENV)
    root = os.environ.get(TEST_TEMP_ROOT_ENV)
    if not run_id or not root:
        raise RuntimeError(
            f"test writer requires inherited {TEST_RUN_ID_ENV} and {TEST_TEMP_ROOT_ENV}"
        )
    context = resolve_test_context(ENGINE_ROOT, environment=os.environ)
    if context.outer:
        raise RuntimeError("test writer must not allocate its own outer test run")
    return context.root


def _refuse(reason: str, path: Path, detail: str = "") -> None:
    _VIOLATIONS.append(f"{reason}: {path}{f' ({detail})' if detail else ''}")
    raise LiveArtifactViolation(reason, path, detail)


def _normalized(path: str | os.PathLike[str]) -> Path:
    """Lexical absolute form — no filesystem access, so nothing is created by normalizing."""
    return Path(os.path.abspath(os.path.normpath(os.fspath(path))))


def _contains(parent: Path, child: Path) -> bool:
    parent_key = os.path.normcase(str(parent))
    child_key = os.path.normcase(str(child))
    return child_key == parent_key or child_key.startswith(parent_key.rstrip("\\/") + os.sep)


def _refuse_live_target(candidate: Path, anchors: tuple[Path, ...]) -> None:
    for anchor in anchors:
        if _contains(anchor, candidate):
            _refuse("live-plane", candidate, f"under live anchor {anchor}")


def _refuse_live_root(root: Path) -> None:
    """A declared test root that is, sits under, or *contains* a live anchor is not a test root.

    Always judged against the machine's real anchors, never a ``live_plane_root`` override: the
    override exists so a guard test can stage a synthetic plane *inside* its own test root, which
    is precisely the shape this check would otherwise reject.
    """
    for anchor in live_anchors():
        if _contains(anchor, root) or _contains(root, anchor):
            _refuse("live-plane", root, f"declared test root spans live anchor {anchor}")


def _is_reparse(path: Path) -> bool:
    if not os.path.lexists(path):
        return False
    try:
        if os.path.islink(path):
            return True
        return bool(path.is_junction())
    except OSError:
        return False


def _refuse_reparse_root(root: Path) -> None:
    if _is_reparse(root):
        _refuse("reparse-point", root, "declared test root is a link or junction")
    if os.path.lexists(root) and os.path.normcase(os.path.realpath(root)) != os.path.normcase(str(root)):
        _refuse("reparse-point", root, "declared test root resolves through a link or junction")


def _refuse_reparse_chain(root: Path, candidate: Path) -> None:
    probe = root
    relative = os.path.relpath(candidate, root)
    if relative == os.curdir:
        return
    for part in Path(relative).parts:
        probe = probe / part
        if _is_reparse(probe):
            _refuse("reparse-point", probe, "path component is a link or junction")


def guard_path(
    candidate: str | os.PathLike[str],
    *,
    test_root: str | os.PathLike[str],
    live_plane_root: str | os.PathLike[str] | None = None,
) -> Path:
    """Validate a test path and return its absolute form. Pure validation — creates nothing.

    ``live_plane_root`` adds a synthetic anchor set so a guard test can prove the open/create
    ordering without ever aiming a writing call at the real ``AI/db``. It *adds* to the real
    anchors; it never replaces them, so the override cannot widen what is reachable.
    """
    target = _normalized(candidate)
    root = _normalized(test_root)
    anchor_sets = [live_anchors()]
    if live_plane_root is not None:
        anchor_sets.append(live_anchors(live_plane_root))
    for anchors in anchor_sets:
        _refuse_live_target(target, anchors)
    _refuse_live_root(root)
    _refuse_reparse_root(root)
    if not _contains(root, target):
        _refuse("outside-test-root", target, f"declared test root {root}")
    _refuse_reparse_chain(root, target)
    resolved = Path(os.path.realpath(target))
    for anchors in anchor_sets:
        _refuse_live_target(resolved, anchors)
    if not _contains(Path(os.path.realpath(root)), resolved):
        _refuse("outside-test-root", resolved, f"resolves outside declared test root {root}")
    return target


def guard_open(
    candidate: str | os.PathLike[str],
    mode: str = "r",
    *,
    test_root: str | os.PathLike[str],
    live_plane_root: str | os.PathLike[str] | None = None,
    **kwargs: Any,
):
    """``open`` behind the guard; a refused path never reaches ``open``."""
    return open(guard_path(candidate, test_root=test_root, live_plane_root=live_plane_root), mode, **kwargs)


def guard_mkdir(
    candidate: str | os.PathLike[str],
    *,
    test_root: str | os.PathLike[str],
    live_plane_root: str | os.PathLike[str] | None = None,
    parents: bool = False,
    exist_ok: bool = False,
) -> Path:
    """``Path.mkdir`` behind the guard; a refused path never reaches ``mkdir``."""
    path = guard_path(candidate, test_root=test_root, live_plane_root=live_plane_root)
    path.mkdir(parents=parents, exist_ok=exist_ok)
    return path


def make_link(link: Path, target: Path) -> bool:
    """Create a directory link at ``link`` (Windows junction, POSIX symlink); False when unsupported.

    A junction is used on Windows because it needs no privilege, unlike a directory symlink.
    """
    try:
        if os.name == "nt":
            import _winapi

            _winapi.CreateJunction(str(target), str(link))
        else:
            os.symlink(str(target), str(link), target_is_directory=True)
    except (AttributeError, ImportError, NotImplementedError, OSError, ValueError):
        return False
    return True


@contextmanager
def temp_test_root(prefix: str = "kaizen-fixture-") -> Iterator[Path]:
    """Allocate one strict fixture component beneath the inherited deterministic test run."""
    context = resolve_test_context(ENGINE_ROOT)
    root = allocate_test_component(context, "fixtures", prefix)
    try:
        _refuse_live_root(root)
        yield root
    finally:
        try:
            cleanup_test_component(context, root)
        finally:
            if context.outer:
                cleanup_test_context(context)


def control_db_fixture(test_root: str | os.PathLike[str], name: str = "control.db") -> Path:
    """Build a throwaway control database under ``test_root`` from the engine's own schema.

    Mirrors ``schema_lifecycle.initialize`` statement for statement, but never reads
    ``paths.DB_PATH`` because it resolves against the live plane whenever ``KAIZEN_REPO_ROOT`` is
    unset, and touching it is exactly what this guard exists to prevent.
    """
    path = guard_path(Path(test_root) / name, test_root=test_root)

    from kaizen_components import TOOL_VERSION
    from kaizen_components.database_lifecycle.schema_lifecycle import (
        _apply_additive_columns,
        _execute_idempotent_ddl,
        _migrate,
    )
    from kaizen_components.db_schema import DDL, MIGRATION_ID, SCHEMA_VERSION, schema_manifest
    from kaizen_components.db_schema_indexes import INDEXES
    from kaizen_components.hashing import utc_text_hash
    from kaizen_components.vector_registry import seed_default_corpora

    applied_at = datetime.now(timezone.utc).isoformat()
    conn = sqlite3.connect(str(path), timeout=5.0, isolation_level=None)
    try:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA busy_timeout=5000")
        conn.execute("BEGIN IMMEDIATE")
        for statement in DDL:
            _execute_idempotent_ddl(conn, statement)
        _apply_additive_columns(conn)
        for statement in INDEXES:
            conn.execute(statement)
        _migrate(conn)
        seed_default_corpora(conn, applied_at)
        conn.execute(
            "INSERT OR IGNORE INTO schema_version "
            "(id, schema_version, migration_id, applied_at, tool_version, manifest_hash) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            ("current", SCHEMA_VERSION, MIGRATION_ID, applied_at, TOOL_VERSION,
             utc_text_hash(schema_manifest())),
        )
        conn.execute("COMMIT")
    finally:
        conn.close()
    return path


def shard_db_fixture(
    test_root: str | os.PathLike[str],
    corpus_type: str,
    name: str | None = None,
) -> Path:
    """Build a throwaway vector shard of ``corpus_type`` ('evidence' or 'code') under ``test_root``."""
    path = guard_path(Path(test_root) / (name or f"{corpus_type}-shard.db"), test_root=test_root)

    import turso

    from kaizen_components.code_vectors.shard_schema import ensure_shard_schema

    conn = turso.connect(str(path), isolation_level=None)
    try:
        ensure_shard_schema(conn, corpus_type)
    finally:
        conn.close()
    return path
