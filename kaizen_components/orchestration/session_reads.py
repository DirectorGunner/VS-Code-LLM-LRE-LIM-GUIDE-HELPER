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

from .session_reads_support import (
    Any,
    HistoryService,
    MAX_LINE_BYTES,
    Mapping,
    ModelIOStore,
    _CAPABILITY_ENGINE_ORDER,
    _CLAUDE_MAX_TURNS_CEILING,
    _CLIENT_REQUEST_ID_RE,
    _ENGINE_ALIASES,
    _IdentityValidatedSessionReads,
    _LOOPBACK_RESPONSE_BUDGET,
    _PROVIDER_TARGET_SPECS,
    __all__,
    annotations,
    build_session_list,
    json,
    re,
    read_active_pointer,
    read_managed_ollama_models,
    shutil,
)
from .session_read_model.session_queries import (
    _db_exists,
    _durable_effective_profile,
    _durable_reply_attribution,
    _empty_session_list,
    _events_payload,
    _events_run_controller,
    _model_io_history_error,
    _model_io_unavailable,
    _normalize_engine,
    _profile_event_max_turns,
    _read_run_events,
    _validate_events_request,
    _validate_list_request,
    session_events_read,
    session_list_read,
    session_model_io_read,
)
from .session_read_model.capability_snapshots import (
    _offline_provider_targets as _offline_provider_targets_impl,
    _validate_workspace_root,
    capability_snapshot_read,
)


def _offline_provider_targets(
    engines: list[dict[str, Any]],
    persisted_targets: Mapping[str, Mapping[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """Preserve the facade's dependency-patching contract for focused offline-target tests."""
    return _offline_provider_targets_impl(
        engines,
        persisted_targets,
        which=shutil.which,
        active_pointer=read_active_pointer,
        managed_ollama_models=read_managed_ollama_models,
    )

__all__ = [
    "Any",
    "HistoryService",
    "MAX_LINE_BYTES",
    "Mapping",
    "ModelIOStore",
    "annotations",
    "build_session_list",
    "capability_snapshot_read",
    "json",
    "re",
    "read_active_pointer",
    "read_managed_ollama_models",
    "session_events_read",
    "session_list_read",
    "session_model_io_read",
    "shutil",
]
