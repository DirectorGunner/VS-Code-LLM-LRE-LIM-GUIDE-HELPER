"""SupervisorCapabilityStoragePart implementation fragment."""

from __future__ import annotations

from typing import Any, TYPE_CHECKING

from kaizen_components.orchestration.capability_display import retain_display as retain_capability_display

from ..supervisor_core import (
    Mapping,
    _CAPABILITY_DISCOVERY_PENDING,
    _LOCAL_LLM_CODE_FEATURE_EVIDENCE,
    policy,
    unavailable_workflow_capabilities,
)

if TYPE_CHECKING:
    from kaizen_components.orchestration.supervisor_shared import SupervisorShared
else:
    SupervisorShared = object


class SupervisorCapabilityStoragePart(SupervisorShared):
    def _publish_engine_capability(
        self,
        engine_id: str,
        descriptor: dict[str, Any],
        results: dict[str, dict[str, Any]],
        pass_seq: int,
    ) -> None:
        """Per-engine incremental publish: persist ONE engine's completed probe result, merge it
        into the served catalog under ``_capabilities_lock``, and emit its diff + completion stages NOW,
        during the pass or late, after the pass abandoned this probe's join. Persistence lands before the
        completion emission, and a result from a superseded pass is dropped so a stale late merge
        can never overwrite a newer pass's fresher descriptor."""
        with self._capabilities_lock:
            if self._capability_engine_publish_seq.get(engine_id, 0) > pass_seq:
                return  # a newer pass already published this engine; the stale late result is obsolete
        try:
            materialized = self._materialize_capabilities([descriptor])[0]
        except Exception as error:  # noqa: BLE001 (one engine's publish failure never kills its probe thread)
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
                    retain_capability_display(served, materialized)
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

    def _materialize_capabilities(self, descriptors: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Consume private evidence keys and inject validated public features into fresh descriptors."""
        # Opening an adapter, listing models, and proving teardown establishes basic-chat readiness, not
        # streaming/artifact/tool behavior. The in-process local lane proves its features with one exact
        # code-evidence map; a vendor lane proves none, so absent or malformed evidence stays dark.
        for descriptor in descriptors:
            descriptor.pop("_workflow_capabilities", None)
            descriptor.pop("workflow_capabilities", None)
            workflow_routes = unavailable_workflow_capabilities(
                "DENIED_WORKFLOW_ENGINE_UNSUPPORTED",
                "this engine does not expose the workflow boundary",
            )
            descriptor["workflow_capabilities"] = workflow_routes
            code_evidence = descriptor.pop("_code_proven_features", None)
            proven_features = set(_LOCAL_LLM_CODE_FEATURE_EVIDENCE) if (
                descriptor.get("id") == "local_llm"
                and isinstance(code_evidence, Mapping)
                and dict(code_evidence) == _LOCAL_LLM_CODE_FEATURE_EVIDENCE
            ) else set()
            drivable = descriptor.get("drivable") is True
            descriptor["features"] = {
                "streaming": drivable and "streaming" in proven_features,
                "image_attachments": drivable and "image_attachments" in proven_features,
                "governed_context": drivable and "governed_context" in proven_features,
                "diff_snapshots": drivable and "diff_snapshots" in proven_features,
                "writer_leasing": True,
                # No surviving probe proves the vendor login, so subscription authentication is never advertised.
                "subscription_auth": False,
                "controlled_tools": drivable and "controlled_tools" in proven_features,
                "process_execution": drivable and "process_execution" in proven_features,
                "workflows": (
                    drivable
                    and all(workflow_routes[route]["available"] is True for route in ("launch", "status", "stop"))
                ),
                # Audit output requires a model-I/O store proven writable and verified.
                # Nothing proves it, so the capability is never advertised and
                # `_audit_adapter_approval` denies in step with this.
                "audit_output": False,
            }
        # Write path: persist each engine that carries a REAL probed availability (never a
        # 'discovering' placeholder) as a durable snapshot, per-engine so one slow/failed engine never
        # blocks persisting the others. Best-effort: a record-plane failure must not dark the catalog.
        snapshot_started = self._stage_start("capability-refresh", "snapshot")
        try:
            self._persist_capability_snapshots(descriptors)
        except Exception:  # noqa: BLE001 (the ring records the failure; the catalog stays live)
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
        """Upsert every non-pending engine descriptor into capability_snapshots. Stamps each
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
            # A 'discovering' placeholder is not a real probe result, never persist it.
            if state == "discovering" or code == _CAPABILITY_DISCOVERY_PENDING:
                continue
            endpoint_config_hash = self._capability_endpoint_config_hash(descriptor)
            public = self._public_capability_value(descriptor)
            try:
                result = capability_snapshots.upsert_snapshot(
                    workspace_root, engine_id, public,
                    endpoint_config_hash=endpoint_config_hash,
                )
                descriptor["probed_at"] = result["probed_at"]
            except Exception as error:  # noqa: BLE001 (a record-plane failure keeps the live catalog)
                self.log(f"Capability snapshot persist failed ({engine_id}): {type(error).__name__}")

    def _hydrate_capabilities_from_snapshot(self) -> list[dict[str, Any]] | None:
        """Read path: reconstruct the engine catalog from the persisted snapshot, instantly and
        with no live probe. Returns the ordered [local_llm, codex, claude] descriptors (each stamped
        with probed_at), or None when no engine has a persisted snapshot yet. Engines missing a snapshot
        fall back to their pending placeholder so the catalog stays complete and truthful."""
        from ... import capability_snapshots

        try:
            persisted = capability_snapshots.read_snapshots(str(self.workspace_root))
        except Exception as error:  # noqa: BLE001 (a record-plane failure leaves the boot placeholders)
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

