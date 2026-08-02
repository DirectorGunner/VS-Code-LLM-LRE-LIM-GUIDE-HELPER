"""In-process funnel and control-plane fixtures for the shard-write atomicity drills.

The corpus funnel is normally a separate daemon, which is why a crash seam aimed at its connection
looks unreachable from a test. ``FunnelService`` is an ordinary class, though, so this harness
constructs one over a throwaway shard and rebinds ``vector_store.request`` to its ``handle``. Every
production path under test — the typed read operations, the typed mutation operations, and
``shard_pragma`` — then reaches the connection this harness owns, and ``kill_between_statements``
can name a boundary on it.

``SimulatedCrash`` is a ``BaseException``, so neither ``FunnelService._transaction``'s
``except Exception`` nor ``handle``'s absorbs it and no ``ROLLBACK`` is issued. What survives is
whatever connection teardown leaves behind, which is the faithful shape of a hard-killed funnel —
``crash_and_reopen`` performs exactly that teardown.
"""

from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator
from unittest import mock

from tests._crash_seams import CrashBoundary, kill_between_statements
from tests._fixture_isolation import guard_path

CORPUS_ID = "code-vectors"
EPOCH = "2026-07-30T00:00:00+00:00"
LATER = "2026-07-31T00:00:00+00:00"


def vector_json(lead: float = 1.0) -> str:
    """A 4096-dimension embedding in the exact JSON form the production callers pass."""
    return json.dumps([lead, *([0.0] * 4095)], separators=(",", ":"))


class InProcessFunnel:
    """A real ``FunnelService`` over a throwaway shard, wired in place of the corpus daemon."""

    def __init__(self, test_root: str | Path, name: str = "code-vectors.db") -> None:
        from kaizen_components.vector_funnel import FunnelService

        self.path = guard_path(Path(test_root) / name, test_root=test_root)
        self.service = FunnelService(CORPUS_ID, "code", self.path)

    # --- shard access ---------------------------------------------------

    def execute(self, sql: str, params: tuple[Any, ...] = ()) -> Any:
        """Seed or read the shard directly, outside the seam and outside the production paths."""
        return self.service.conn.execute(sql, params)

    def rows(self, sql: str, params: tuple[Any, ...] = ()) -> list[tuple[Any, ...]]:
        return [tuple(row) for row in self.execute(sql, params).fetchall()]

    def value(self, sql: str, params: tuple[Any, ...] = ()) -> Any:
        row = self.execute(sql, params).fetchone()
        return None if row is None else row[0]

    # --- seam and lifecycle ---------------------------------------------

    def kill_at(self, *, boundary: str, after: int = 1, match: str | None = None) -> CrashBoundary:
        """Arm a statement boundary on the funnel's own connection."""
        self.service.conn = kill_between_statements(
            self.service.conn, boundary=boundary, after=after, match=match,
        )
        return self.service.conn.crash_boundary

    def crash_and_reopen(self) -> None:
        """Tear the connection down the way a killed process would, then reopen the shard file.

        Anything an open transaction had not committed is gone after this; anything a bare
        autocommitting statement wrote is still there. That difference is the whole drill.
        """
        import turso

        self.service.close()
        self.service.conn = turso.connect(str(self.path), isolation_level=None)

    def close(self) -> None:
        self.service.close()

    @contextmanager
    def wired(self) -> Iterator["InProcessFunnel"]:
        """Route ``vector_store``'s loopback requests to this service for the duration."""
        from kaizen_components import vector_store
        from kaizen_components.vector_funnel import FUNNEL_PROTOCOL

        def request(corpus_id: str, op: str, args: dict[str, Any] | None = None) -> dict[str, Any]:
            return self.service.handle({"op": op, "args": args or {}, "protocol": FUNNEL_PROTOCOL})

        with mock.patch.object(vector_store, "request", request):
            yield self

    # --- invariant probes (the K1 profile-payload legs, asserted directly) ----

    def active_counts(self) -> tuple[int, int]:
        """Active profiles per scope — ``integrity.py:292-297``'s ``active_counts``."""
        return tuple(  # type: ignore[return-value]
            int(self.value(f"SELECT COUNT(*) FROM code_vector_{scope}_profiles WHERE state='active'"))
            for scope in ("file", "line")
        )

    def committed_count_drift(self) -> list[dict[str, object]]:
        """Profiles whose ``committed_vector_count`` disagrees with its payload — ``integrity.py:252-253``."""
        drift: list[dict[str, object]] = []
        for scope in ("file", "line"):
            for key, committed in self.rows(
                f"SELECT profile_key,committed_vector_count FROM code_vector_{scope}_profiles"
            ):
                actual = int(self.value(
                    f"SELECT COUNT(*) FROM code_vector_{scope}_f32 WHERE profile_key=?", (key,)
                ))
                if int(committed) != actual:
                    drift.append({"scope": scope, "profile_key": key,
                                  "committed": int(committed), "actual": actual})
        return drift


def seed_profile(
    funnel: InProcessFunnel,
    scope: str,
    key: int,
    state: str,
    *,
    profile_sha256: str,
    expected: int = 1,
    committed: int = 1,
    activated: bool = False,
    storage: str = "float32",
) -> None:
    from kaizen_components.code_vectors.profiles import _profile_spec

    spec = _profile_spec(scope, "1" * 40)
    funnel.execute(
        f"INSERT INTO code_vector_{scope}_profiles "
        "(profile_key,profile_id,generator_id,generator_revision,dimensions,storage_type,"
        "context_policy,distance_metric,generator_config_json,profile_sha256,state,"
        "expected_vector_count,committed_vector_count,validated_inventory_revision,"
        "created_at,updated_at,validated_at,activated_at) "
        "VALUES (?,?,?,?,4096,?,?,'cosine',?,?,?,?,?,1,?,?,?,?)",
        (key, f"{scope}-{key}", spec["generator_id"], spec["generator_revision"],
         storage, spec["context_policy"], spec["generator_config_json"], profile_sha256, state,
         expected, committed, EPOCH, EPOCH, EPOCH, EPOCH if activated else None),
    )


def seed_payload(
    funnel: InProcessFunnel,
    scope: str,
    key: int,
    owner_id: int,
    *,
    storage: str = "float32",
) -> None:
    owner = "file_id" if scope == "file" else "line_id"
    suffix = {"float32": "f32", "float64": "f64"}[storage]
    vector_constructor = {"float32": "vector32", "float64": "vector64"}[storage]
    funnel.execute(
        f"INSERT INTO code_vector_{scope}_{suffix} "
        f"(profile_key,{owner},vector) VALUES (?,?,{vector_constructor}(?))",
        (key, owner_id, vector_json()),
    )


def seed_build_control(funnel: InProcessFunnel, state: str, *, key: int, revision: int = 1) -> None:
    funnel.execute(
        "UPDATE code_vector_build_control SET state=?,file_profile_key=?,line_profile_key=?,"
        "fenced_inventory_revision=?,lease_token='lease',started_at=?,heartbeat_at=?,"
        "lease_expires_at=?,last_error_code=NULL,updated_at=? WHERE control_id=1",
        (state, key, key, revision, EPOCH, EPOCH, LATER, EPOCH),
    )


def seed_awaiting_promotion(funnel: InProcessFunnel, *, revision: int = 1) -> str:
    """A validated candidate pair with NO previously active pair, and its confirmation hash.

    No previous active pair is load-bearing: with one, a crash between the two promotion legs still
    leaves exactly one active profile per scope and ``active_scope_pair`` (``integrity.py:298``)
    stays silent. The initial promotion is where the torn pair is observable.
    """
    from kaizen_components.code_vectors.profiles import _sha

    hashes = {"file": "a" * 64, "line": "b" * 64}
    for scope in ("file", "line"):
        seed_profile(funnel, scope, 1, "ready", profile_sha256=hashes[scope])
        seed_payload(funnel, scope, 1, 1)
    funnel.execute(
        "INSERT INTO code_vector_file_status "
        "(profile_key,file_id,source_sha256,token_count,context_limit,state,reason_code,last_checked) "
        "VALUES (1,1,?,4,32768,'ready',NULL,?)",
        ("c" * 64, EPOCH),
    )
    seed_build_control(funnel, "awaiting_promotion", key=1, revision=revision)
    return _sha({
        "file_profile_sha256": hashes["file"],
        "line_profile_sha256": hashes["line"],
        "inventory_revision": revision,
    })


class FakeControlDatabase:
    """The control-plane inventory reads ``generation`` performs, on a throwaway in-memory database.

    ``bump_before`` raises ``inventory_revision`` immediately before the n-th ``read_retry`` call,
    which is how the inventory-fence rollback leg is reached deterministically.
    """

    def __init__(self, *, revision: int = 1, file_sha: str = "d" * 64,
                 line_shas: tuple[str, ...] = (), bump_before: frozenset[int] = frozenset()) -> None:
        self.file_sha = file_sha
        self.line_shas = line_shas
        self.bump_before = bump_before
        self.calls = 0
        self.conn = sqlite3.connect(":memory:")
        self.conn.executescript(
            """
            CREATE TABLE verification_code_inventory_state (
                state_id INTEGER PRIMARY KEY, inventory_revision INTEGER NOT NULL);
            CREATE TABLE verification_code_files (
                file_id INTEGER PRIMARY KEY, content_sha256 TEXT NOT NULL);
            CREATE TABLE verification_code_lines (
                line_id INTEGER PRIMARY KEY, file_id INTEGER NOT NULL,
                content_sha256 TEXT NOT NULL, is_blank INTEGER NOT NULL DEFAULT 0);
            """
        )
        self.conn.execute(
            "INSERT INTO verification_code_inventory_state VALUES (1,?)", (revision,))
        self.conn.execute("INSERT INTO verification_code_files VALUES (1,?)", (file_sha,))
        self.conn.executemany(
            "INSERT INTO verification_code_lines VALUES (?,1,?,0)",
            [(index + 1, sha) for index, sha in enumerate(line_shas)],
        )
        self.conn.commit()

    def read_retry(self, operation: Any) -> Any:
        self.calls += 1
        if self.calls in self.bump_before:
            self.conn.execute(
                "UPDATE verification_code_inventory_state "
                "SET inventory_revision=inventory_revision+1 WHERE state_id=1"
            )
            self.conn.commit()
        return operation(self.conn)

    def close(self) -> None:
        self.conn.close()
