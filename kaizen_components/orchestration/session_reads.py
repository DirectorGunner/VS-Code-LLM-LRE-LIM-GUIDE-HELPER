"""The zero-process capability snapshot read that `kaizen.py capability-snapshot` serves.

It reads the persisted ``capability_snapshots`` rows for a casing-normalized ``workspace_root``
with no lock claim, no daemon import, no loopback token, and no telemetry. It emits the wire shape
``session/capabilities`` serves (``{status, engines:[...descriptors with probed_at...],
workspace_targeting}``), so the extension hydrates the catalog identically from the daemon or from
this daemon-less read. It reports only what the snapshot recorded: it never marks an engine available
for send beyond the persisted state, and Send still requires the live engine path.
"""

from __future__ import annotations

from .session_reads_support import (
    Any,
    Mapping,
    _CAPABILITY_ENGINE_ORDER,
    _PROVIDER_TARGET_SPECS,
    __all__,
    annotations,
    read_active_pointer,
    read_managed_ollama_models,
    shutil,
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
    "Mapping",
    "annotations",
    "capability_snapshot_read",
    "read_active_pointer",
    "read_managed_ollama_models",
    "shutil",
]
