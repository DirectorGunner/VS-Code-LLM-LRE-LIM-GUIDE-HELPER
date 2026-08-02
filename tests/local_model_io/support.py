"""Local-lane D15 model-I/O binding: per-turn boundary rows, failure states, and non-interference."""

from __future__ import annotations

import hashlib
import json
import sqlite3
import sys
import unittest
from unittest import mock

from tests._harness import REPO_ROOT

sys.path.insert(0, str(REPO_ROOT))

from kaizen_components import db  # noqa: E402
from kaizen_components.backends.openai_compat import (  # noqa: E402
    STREAM_FRAME_CHECKPOINT,
    OpenAICompatClient,
)
from kaizen_components.db_schema import DDL, INDEXES  # noqa: E402
from kaizen_components.orchestration.adapters import local_llm as L  # noqa: E402
from kaizen_components.orchestration.adapters.local_model_io import (  # noqa: E402
    LocalModelIOBinder,
    LocalModelIOPersistenceError,
    LocalProviderIOPersistenceError,
    WIRE_CAPTURE_MARKER,
    WIRE_OBSERVER_OPTION,
    _StreamPersister,
)
from kaizen_components.orchestration.model_io_store import ModelIOStore  # noqa: E402
from kaizen_components.orchestration.provider_io_store import ProviderIOStore  # noqa: E402
from tests._local_llm_adapter_support import (  # noqa: E402
    deterministic_ids,
    engine,
    final_reply,
    make_adapter,
    scripted_provider,
)

class _BoundAdapterTest(unittest.TestCase):
    """A real LocalLLMAdapter bound to a real ModelIOStore over in-memory SQLite D15 DDL."""

    def setUp(self) -> None:
        """Create minimal parents plus the exact D15 table and bind deterministic DB primitives."""
        self.conn = sqlite3.connect(":memory:", check_same_thread=False)
        self.addCleanup(self.conn.close)
        self.conn.executescript(
            "CREATE TABLE agent_sessions(id TEXT PRIMARY KEY,controller TEXT NOT NULL,is_test INTEGER NOT NULL);"
            "CREATE TABLE agent_runs("
            "id TEXT PRIMARY KEY,session_id TEXT,state TEXT,failure_category TEXT,is_test INTEGER NOT NULL);"
            "CREATE TABLE agent_events("
            "id TEXT PRIMARY KEY,created_at TEXT NOT NULL,agent_run_id TEXT NOT NULL,sequence_no INTEGER NOT NULL,"
            "source_event_id TEXT,correlation_id TEXT,event_kind TEXT NOT NULL,marker TEXT NOT NULL,code TEXT,name TEXT,"
            "status_message TEXT,summary TEXT NOT NULL,body TEXT NOT NULL,content_hash TEXT NOT NULL);"
            "CREATE UNIQUE INDEX idx_agent_events_source ON agent_events(agent_run_id,source_event_id) "
            "WHERE source_event_id IS NOT NULL;"
        )
        self.conn.execute(next(stmt for stmt in DDL if "CREATE TABLE IF NOT EXISTS model_io_entries" in stmt))
        self.conn.execute(next(stmt for stmt in DDL if "CREATE TABLE IF NOT EXISTS provider_io_entries" in stmt))
        for stmt in INDEXES:
            if "idx_model_io_" in stmt or "idx_provider_io_" in stmt:
                self.conn.execute(stmt)
        self.conn.execute(
            "INSERT INTO agent_sessions(id,controller,is_test) VALUES ('session-1','driven',0)"
        )
        self.conn.execute(
            "INSERT INTO agent_runs(id,session_id,state,failure_category,is_test) "
            "VALUES ('run-1','session-1','running',NULL,0)"
        )
        self.conn.commit()
        self._clock_tick = 0
        self._event_tick = 0
        self._provider_id_tick = 0
        patches = (
            mock.patch.object(db, "write_tx", self._write_tx),
            mock.patch.object(db, "read_retry", lambda operation: operation(self.conn)),
            mock.patch.object(db, "fetch_one", lambda sql, params=(): self.conn.execute(sql, params).fetchone()),
            mock.patch.object(db, "fetch_all", lambda sql, params=(): self.conn.execute(sql, params).fetchall()),
            mock.patch.object(db, "new_id", self._provider_id),
            mock.patch.object(db, "now", self._clock),
        )
        for patcher in patches:
            patcher.start()
            self.addCleanup(patcher.stop)
        self.provider_store = ProviderIOStore()
        self.store = ModelIOStore(
            write_tx=self._write_tx,
            read_retry=lambda operation: operation(self.conn),
            ensure_schema=lambda: None,
            clock=self._clock,
            event_id_factory=self._event_id,
        )

    def _write_tx(self, operation):
        """Run one store operation in one SQLite transaction and roll back every exception."""
        self.conn.execute("BEGIN")
        try:
            result = operation(self.conn, 1)
            self.conn.commit()
            return result
        except Exception:
            self.conn.rollback()
            raise

    def _clock(self) -> str:
        """Return increasing fixture timestamps for stable history order."""
        self._clock_tick += 1
        return f"2026-07-21T00:00:{self._clock_tick:02d}+00:00"

    def _event_id(self) -> str:
        """Return unique deterministic event IDs."""
        self._event_tick += 1
        return f"ae-{self._event_tick}"

    def _provider_id(self, prefix: str) -> str:
        """Return unique provider-I/O IDs without colliding with model-I/O fixture events."""
        self._provider_id_tick += 1
        return f"{prefix}-provider-{self._provider_id_tick}"

    def bound_adapter(self, provider, **kwargs):
        """Build an adapter with the store bound through the production bind_model_io seam."""
        adapter = make_adapter(engine(), provider, tools={}, **kwargs)
        adapter.bind_session("session-1")
        adapter.bind_model_io(
            self.store,
            "run-1",
            provider_io_store=self.provider_store,
        )
        return adapter

    def rows(self):
        """Project every occurrence row ordered by creation."""
        return self.conn.execute(
            "SELECT source_event_id, boundary_kind, direction, delivery_state, payload "
            "FROM model_io_entries ORDER BY created_at, id",
        ).fetchall()

    def provider_rows(self):
        """Project exact provider occurrences in commit order."""
        return self.conn.execute(
            "SELECT ingress_event_id,transport_id,provider,source_sequence,capture_kind,"
            "visibility,payload,payload_sha256 FROM provider_io_entries ORDER BY rowid",
        ).fetchall()

__all__ = tuple(name for name in globals() if not name.startswith('__'))
