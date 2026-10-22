"""The data members the Supervisor parts share, declared once so a type checker can follow them from part to part.

Each part imports these declarations only under TYPE_CHECKING and has object as its base while the code
runs, so nothing here ever runs.
"""

from __future__ import annotations

import threading
from _thread import LockType
from collections import deque
from pathlib import Path
from threading import Event, RLock
from typing import Any, Callable, ClassVar

from kaizen_components.orchestration import children, loopback, policy
from kaizen_components.orchestration.approvals import ApprovalBroker
from kaizen_components.orchestration.artifact_cache import ArtifactCache
from kaizen_components.orchestration.engine import KeepaliveRegistry
from kaizen_components.orchestration.session_artifacts import SessionArtifactMaterializer
from kaizen_components.orchestration.supervisor_core import _ExtensionRuntimeRegistration, _WorkflowProbeStopBinding
from kaizen_components.orchestration.workflow_history import WorkflowJournal
from kaizen_components.orchestration.writer_lease import WorkspaceWriterLease
from kaizen_components.orchestration.writer_lease_support import OwnershipRegistry


class SupervisorSharedState:
    _ALL_PERMISSION_MODES: ClassVar[list[str]]
    _PROFILE_FIELDS: ClassVar[tuple[str, ...]]
    _adapter_factory: Any
    _approval_before_park: Callable[[dict[str, Any]], None] | None
    _approval_broker: ApprovalBroker
    _approved_broker_payloads: dict[tuple[str, str], Any]
    _approved_broker_payloads_lock: RLock
    _artifact_cache: ArtifactCache
    _booted: bool
    _capabilities: list[dict[str, Any]] | None
    _capabilities_lock: RLock
    _capabilities_refresh_event: threading.Event | None
    _capabilities_refresh_lock: RLock
    _capability_engine_publish_seq: dict[str, int]
    _capability_publish_seq: int
    _children: dict[str, children.OwnedChild]
    _diff_snapshots: Any
    _dispatch_runner: Any
    _driven: dict[str, Any]
    _driven_lock: RLock
    _fleet: Any
    _keepalive: KeepaliveRegistry
    _keepalive_op: ClassVar[str]
    _local_capabilities_refresh_event: threading.Event | None
    _local_capabilities_refresh_lock: RLock
    _local_catalog_probe_inflight: dict[str, threading.Event]
    _local_catalog_probe_lock: LockType
    _local_catalog_probe_memo: dict[str, tuple[int, Any]]
    _local_self_heal_reprobe_lock: LockType
    _loopback: loopback.LoopbackServer | None
    _ownership_registry: OwnershipRegistry
    _parent_ppid: int
    _parent_watch: bool
    _pending_runtime_registrations: dict[str, tuple[_ExtensionRuntimeRegistration, ...]]
    _progress_ring: deque[dict[str, Any]]
    _progress_ring_lock: LockType
    _progress_seq: int
    _provider_target_capabilities: dict[str, dict[str, Any]]
    _provider_target_capabilities_lock: RLock
    _resume_locks: dict[str, threading.RLock]
    _resume_locks_guard: RLock
    _runtime_registrations: dict[str, tuple[Callable[[], None], tuple[_ExtensionRuntimeRegistration, ...]]]
    _runtime_registrations_lock: RLock
    _session_artifacts: SessionArtifactMaterializer
    _shutdown_lock: RLock
    _stop: Event
    _workflow_journal: WorkflowJournal
    _workflow_probe_stop_capabilities: dict[str, _WorkflowProbeStopBinding]
    _workflow_probe_stop_lock: RLock
    _writer_lease: WorkspaceWriterLease
    nonce: str
    policy: policy.PolicyEngine | None
    repo_root: Path
    runtime_dir: Path
    token: str
    workspace_root: Path
