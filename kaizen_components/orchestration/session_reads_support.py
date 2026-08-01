"""Zero-process session reads for the C7/C8/C9/C10 CLI ops (plan D21 / P1R; ARC-023 / ARC-039).

These are pure DB reads: no lock claim, no daemon import, no loopback token, and no telemetry. They exist so
the extension (and a user at the CLI) can browse session lists and model-I/O history -- and hydrate the
composer capability catalog after an extension reinstall/reload -- with zero processes running, returning the
byte-identical JSON shape the live loopback handlers return. The daemon reuses
:func:`history_service.build_session_list`, :class:`history_service.HistoryService`, and
:func:`kaizen_components.capability_snapshots.read_snapshots` for the same shapes; this module supplies the
small pure helpers those need without importing the supervisor daemon runtime.

C9 ``capability-snapshot`` reads the persisted ``capability_snapshots`` rows for a casing-normalized
``workspace_root`` and emits the SAME wire shape ``session/capabilities`` serves
(``{status, engines:[...descriptors with probed_at...], workspace_targeting}``), so the extension hydrates the
catalog identically from the daemon or from this daemon-less read. It reports only what the snapshot recorded
(truthful availability, UIX-034): it never marks an engine available-for-send beyond the persisted state, and
Send still requires the live engine path.
"""

from __future__ import annotations

from collections.abc import Mapping
import json
import re
import shutil
from typing import Any

# The loopback response budget is the sole supervisor constant the session/list projection needs. It is a
# transport-frame ceiling, not daemon state, so it is recomputed here from the loopback frame limit rather
# than imported from the supervisor (which would drag in the daemon runtime).
from .history_service import HistoryService, build_session_list
from .local_runtime_pointer import read_active_pointer, read_managed_ollama_models
from .loopback import MAX_LINE_BYTES
# The Claude max_turns ceiling is the one supervisor constant this projection must agree with. It lives in
# .modes (a light, supervisor-free config module) so importing the single source of truth here does NOT drag
# in the daemon runtime, preserving the zero-process invariant.
from .modes import CLAUDE_MAX_TURNS_CEILING as _CLAUDE_MAX_TURNS_CEILING
from .model_io_store import ModelIOStore

_LOOPBACK_RESPONSE_BUDGET = MAX_LINE_BYTES - 4096

# Pure engine-id normalization (mirrors supervisor.ENGINE_ALIASES / normalize_engine without importing the
# daemon). The boundary never emits the `claude_cli` alias.
_ENGINE_ALIASES: dict[str, str] = {"claude_cli": "claude"}
_CLIENT_REQUEST_ID_RE = re.compile(r"[A-Za-z0-9._:-]{1,128}\Z")

class _IdentityValidatedSessionReads:
    """Run history reads only after validating the fixed v1 identity on the same connection."""

    def __init__(self, db: Any) -> None:
        self._db = db

    def _run(self, operation: Any) -> Any:
        from ..db_schema import MIGRATION_ID, SCHEMA_VERSION
        from ..denials import KaizenDenied

        identity_mismatch = object()

        def query(conn: Any) -> Any:
            identity = conn.execute(
                "SELECT schema_version, migration_id FROM schema_version WHERE id = 'current'"
            ).fetchone()
            if identity is None or identity[0] != SCHEMA_VERSION or identity[1] != MIGRATION_ID:
                return identity_mismatch
            return operation(conn)

        result = self._db.read_retry(query)
        if result is identity_mismatch:
            raise KaizenDenied(
                "DENIED_SCHEMA_STATUS",
                {
                    "reason": "unknown or unsupported schema version",
                    "db_path": str(self._db.DB_PATH),
                    "required_action": "inspect with K2; do not write until schema is repaired or migrated",
                },
            )
        return result

    def ensure_schema(self) -> None:
        self._run(lambda _conn: None)

    def read_retry(self, operation: Any) -> Any:
        return self._run(operation)

    def fetch_one(self, sql: str, params: tuple[Any, ...] = ()) -> tuple[Any, ...] | None:
        return self._run(lambda conn: conn.execute(sql, params).fetchone())

    def fetch_all(self, sql: str, params: tuple[Any, ...] = ()) -> list[tuple[Any, ...]]:
        return self._run(lambda conn: list(conn.execute(sql, params).fetchall()))

# The canonical wire order the daemon emits (supervisor._hydrate_capabilities_from_snapshot). C9 mirrors it so
# the extension renders engines in the same order whether it hydrated from the daemon or from this read.
_CAPABILITY_ENGINE_ORDER = ("local_llm", "codex", "claude")
_PROVIDER_TARGET_SPECS: tuple[tuple[str, str, str, str, str], ...] = (
    ("codex_extension", "Codex Extension", "codex", "codex", "codex-vscode"),
    ("claude_code_extension", "Claude Code Extension", "claude", "claude", "claude-vscode"),
    ("codex_cli", "Codex CLI", "codex", "codex", "codex-cli"),
    ("claude_cli", "Claude CLI", "claude", "claude", "claude-cli"),
    ("ollama", "Ollama (DEVROOT managed)", "local_llm", "ollama", "ollama"),
    ("llama_cpp", "llama.cpp (DEVROOT managed)", "local_llm", "llama.cpp", "llama-cpp"),
    ("transformers", "Transformers (DEVROOT models)", "local_llm", "transformers", "transformers"),
)

__all__ = ["session_list_read", "session_model_io_read", "capability_snapshot_read", "session_events_read"]
