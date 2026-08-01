"""SupervisorCapabilityStoragePart implementation fragment."""

from __future__ import annotations

from . import readiness
from ..supervisor_core import (
    Mapping,
    _CAPABILITY_DISCOVERY_PENDING,
    _LOCAL_LLM_CODE_FEATURE_EVIDENCE,
    policy,
    unavailable_workflow_capabilities,
)


class SupervisorCapabilityStoragePart:
    def _publish_engine_capability(
        self,
        engine_id: str,
        descriptor: dict[str, Any],
        results: dict[str, dict[str, Any]],
        pass_seq: int,
    ) -> None:
        """fix F3 #1 per-engine incremental publish: persist ONE engine's completed probe result, merge it
        into the served catalog under ``_capabilities_lock``, and emit its diff + completion stages NOW --
        during the pass or late, after the pass abandoned this probe's join. Persistence lands before the
        completion emission (ARC-039), and a result from a superseded pass is dropped so a stale late merge
        can never overwrite a newer pass's fresher descriptor."""
        with self._capabilities_lock:
            if self._capability_engine_publish_seq.get(engine_id, 0) > pass_seq:
                return  # a newer pass already published this engine; the stale late result is obsolete
        try:
            materialized = self._materialize_capabilities([descriptor])[0]
        except Exception as error:  # noqa: BLE001 -- one engine's publish failure never kills its probe thread
            self.log(f"Capability publish failed ({engine_id}): {type(error).__name__}")
            return
        results[engine_id] = materialized
        if self._stop.is_set():
            return  # never mutate the served catalog or emit stages on a stopping daemon
        diff_started = self._stage_start("capability-refresh", "diff")
        with self._capabilities_lock:
            if self._capability_engine_publish_seq.get(engine_id, 0) > pass_seq:
                self._stage_finish("capability-refresh", "diff", diff_started, "CAPABILITY_DIFF_NONE")
                return
            self._capability_engine_publish_seq[engine_id] = pass_seq
            current = list(self._capabilities or [])
            changed = True
            for index, served in enumerate(current):
                if served.get("id") != engine_id:
                    continue
                if self._capability_public_signature(served) == self._capability_public_signature(materialized):
                    changed = False
                else:
                    current[index] = materialized
                break
            else:
                current.append(materialized)
            self._capabilities = current
        self._stage_finish(
            "capability-refresh", "diff", diff_started,
            f"CAPABILITY_DIFF_{engine_id.upper()}" if changed else "CAPABILITY_DIFF_NONE",
        )
        completion_started = self._stage_start("capability-refresh", "completion")
        self._stage_finish("capability-refresh", "completion", completion_started, "OK")

    def _claude_endpoint_changed(self) -> bool:
        """True when the frozen Claude provider fingerprint differs from the persisted snapshot's
        endpoint_config_hash (or no snapshot exists) -- the trigger for a full catalog re-list. Any
        record-plane failure fails OPEN (treat as changed) so we never serve a stale catalog silently."""
        from ... import capability_snapshots

        target = self._frozen_claude_provider_target()
        fingerprint = target.fingerprint if target is not None else None
        try:
            persisted = capability_snapshots.read_snapshots(str(self.workspace_root))
        except Exception:  # noqa: BLE001 -- fail open to a full refresh on a read failure
            return True
        entry = persisted.get("claude")
        if entry is None:
            return True
        return entry.get("endpoint_config_hash") != fingerprint

    def _materialize_capabilities(self, descriptors: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Consume private evidence keys and inject validated public features into fresh descriptors."""
        # Opaque vendor features require a targeted bounded probe of that exact feature. Legacy
        # ``_*_proven`` booleans are intentionally discarded: opening an adapter, listing models, and
        # proving teardown establishes basic-chat readiness, not streaming/artifact/tool behavior.
        # The Claude worker returns ``_probed_features`` only after one bounded operation per exact
        # feature. The in-process local lane instead supplies one exact code-evidence map. Neither
        # evidence form can enable the other descriptor class; absent/malformed/duplicate/unknown
        # evidence stays dark.
        from ..claude_worker_protocol import CAPABILITY_PROBE_FEATURES

        for descriptor in descriptors:
            engine_id = descriptor.get("id")
            raw_workflow_capabilities = descriptor.pop("_workflow_capabilities", None)
            if raw_workflow_capabilities is None and isinstance(descriptor.get("workflow_capabilities"), Mapping):
                candidate = descriptor.pop("workflow_capabilities")
                if isinstance(candidate, Mapping) and isinstance(candidate.get("routes"), list):
                    raw_workflow_capabilities = candidate
            if engine_id == "claude" and readiness.domain_ready(self, "model_provider_writes"):
                workflow_routes = self._project_truthful_workflow_routes(raw_workflow_capabilities)
            elif engine_id == "claude":
                workflow_routes = unavailable_workflow_capabilities(
                    str(self._model_io_status.get("code") or "DENIED_MODEL_IO_PERSISTENCE"),
                    "the authoritative model-I/O store is not writable and verified",
                )
            else:
                workflow_routes = unavailable_workflow_capabilities(
                    "DENIED_WORKFLOW_ENGINE_UNSUPPORTED",
                    "this engine does not expose the pinned Claude Workflow boundary",
                )
            descriptor["workflow_capabilities"] = workflow_routes
            probed = descriptor.pop("_probed_features", ())
            raw_probed = list(probed) if isinstance(probed, (list, tuple)) else []
            probed_features = {
                feature for feature in CAPABILITY_PROBE_FEATURES if raw_probed.count(feature) == 1
            }
            code_evidence = descriptor.pop("_code_proven_features", None)
            code_proven_features = set(_LOCAL_LLM_CODE_FEATURE_EVIDENCE) if (
                descriptor.get("id") == "local_llm"
                and isinstance(code_evidence, Mapping)
                and dict(code_evidence) == _LOCAL_LLM_CODE_FEATURE_EVIDENCE
            ) else set()
            proven_features = code_proven_features if descriptor.get("id") == "local_llm" \
                else probed_features
            for legacy_key in (
                "_streaming_proven", "_diff_snapshots_proven", "_image_attachments_proven",
                "_governed_context_proven", "_controlled_tools_proven", "_process_execution_proven",
            ):
                descriptor.pop(legacy_key, None)
            subscription_auth_proven = descriptor.pop("_subscription_auth_proven", False) is True
            drivable = descriptor.get("drivable") is True
            descriptor["features"] = {
                "streaming": drivable and "streaming" in proven_features,
                "image_attachments": drivable and "image_attachments" in proven_features,
                "governed_context": drivable and "governed_context" in proven_features,
                "diff_snapshots": drivable and "diff_snapshots" in proven_features,
                "writer_leasing": True,
                "subscription_auth": subscription_auth_proven and drivable,
                "controlled_tools": drivable and "controlled_tools" in proven_features,
                "process_execution": drivable and "process_execution" in proven_features,
                "workflows": (
                    drivable
                    and readiness.domain_ready(self, "model_provider_writes")
                    and all(workflow_routes[route]["available"] is True for route in ("launch", "status", "stop"))
                ),
                "audit_output": (
                    drivable
                    and readiness.domain_ready(self, "model_provider_writes")
                    and engine_id == "claude"
                ),
            }
        # ARC-039 write path: persist each engine that carries a REAL probed availability (never a
        # 'discovering' placeholder) as a durable snapshot, per-engine so one slow/failed engine never
        # blocks persisting the others. Best-effort: a record-plane failure must not dark the catalog.
        snapshot_started = self._stage_start("capability-refresh", "snapshot")
        try:
            self._persist_capability_snapshots(descriptors)
        except Exception:  # noqa: BLE001 -- the ring records the failure; the catalog stays live
            self._stage_finish("capability-refresh", "snapshot", snapshot_started, "ERROR_SNAPSHOT_PERSIST")
            raise
        self._stage_finish("capability-refresh", "snapshot", snapshot_started, "OK")
        return descriptors

    @staticmethod
    def _capability_endpoint_config_hash(descriptor: Mapping[str, Any]) -> str | None:
        """Extract the endpoint identity a probe observed (local platform binding hash), if any."""
        platforms = descriptor.get("platforms")
        if isinstance(platforms, list):
            for platform in platforms:
                if isinstance(platform, Mapping):
                    candidate = platform.get("_endpoint_config_hash")
                    if isinstance(candidate, str) and candidate:
                        return candidate
        candidate = descriptor.get("_endpoint_config_hash")
        return candidate if isinstance(candidate, str) and candidate else None

    def _persist_capability_snapshots(self, descriptors: list[dict[str, Any]]) -> None:
        """Upsert every non-pending engine descriptor into capability_snapshots (ARC-039). Stamps each
        persisted descriptor with ``probed_at`` so the served wire object can surface staleness."""
        from ... import capability_snapshots

        workspace_root = str(self.workspace_root)
        for descriptor in descriptors:
            engine_id = descriptor.get("id")
            if not isinstance(engine_id, str) or not engine_id:
                continue
            if engine_id == capability_snapshots.PROVIDER_TARGET_SNAPSHOT_ID:
                continue
            availability = descriptor.get("availability")
            code = availability.get("code") if isinstance(availability, Mapping) else None
            state = availability.get("state") if isinstance(availability, Mapping) else None
            # A 'discovering' placeholder is not a real probe result -- never persist it.
            if state == "discovering" or code == _CAPABILITY_DISCOVERY_PENDING:
                continue
            endpoint_config_hash = self._capability_endpoint_config_hash(descriptor)
            public = self._public_capability_value(descriptor)
            try:
                result = capability_snapshots.upsert_snapshot(
                    workspace_root, engine_id, public,
                    endpoint_config_hash=endpoint_config_hash,
                    test=self._driven_test_records,
                )
                descriptor["probed_at"] = result["probed_at"]
            except Exception as error:  # noqa: BLE001 -- a record-plane failure keeps the live catalog
                self.log(f"Capability snapshot persist failed ({engine_id}): {type(error).__name__}")

    def _hydrate_capabilities_from_snapshot(self) -> list[dict[str, Any]] | None:
        """ARC-039 read path: reconstruct the engine catalog from the persisted snapshot, instantly and
        with no live probe. Returns the ordered [local_llm, codex, claude] descriptors (each stamped
        with probed_at), or None when no engine has a persisted snapshot yet. Engines missing a snapshot
        fall back to their pending placeholder so the catalog stays complete and truthful."""
        from ... import capability_snapshots

        try:
            persisted = capability_snapshots.read_snapshots(str(self.workspace_root))
        except Exception as error:  # noqa: BLE001 -- a record-plane failure leaves the boot placeholders
            self.log(f"Capability snapshot read failed: {type(error).__name__}")
            return None
        if not persisted:
            return None
        target_entry = persisted.get(capability_snapshots.PROVIDER_TARGET_SNAPSHOT_ID)
        target_snapshot = target_entry.get("snapshot") if isinstance(target_entry, Mapping) else None
        hydrated_targets = capability_snapshots.parse_provider_target_snapshot(target_snapshot)
        if hydrated_targets is not None:
            with self._provider_target_capabilities_lock:
                self._provider_target_capabilities = hydrated_targets
        catalog: list[dict[str, Any]] = []
        for engine_id in ("local_llm", "codex", "claude"):
            entry = persisted.get(engine_id)
            if entry is not None and isinstance(entry.get("snapshot"), Mapping):
                descriptor = dict(entry["snapshot"])
                if entry.get("probed_at"):
                    descriptor["probed_at"] = entry["probed_at"]
                catalog.append(descriptor)
            elif engine_id == "local_llm":
                catalog.append(self._materialize_capabilities([self._local_llm_startup_capability()])[0])
            else:
                catalog.append(self._vendor_pending_capability(engine_id))
        return catalog

    _ALL_PERMISSION_MODES = list(policy.PERMISSION_MODES)

