"""SupervisorLocalCapabilitiesPart implementation fragment."""

from __future__ import annotations

from . import readiness
from ..supervisor_core import (
    MODEL_CATALOG_TTL_SECONDS,
    Mapping,
    _CAPABILITY_DISCOVERY_PENDING,
    _CLAUDE_CAPABILITY_PROBE_SUMMARY,
    _LOCAL_CATALOG_TIMEOUT,
    _LOCAL_LLM_CODE_FEATURE_EVIDENCE,
    _LOCAL_PLATFORM_IDS,
    _Namespace,
    _validated_claude_provider_target,
    agent_runs,
    json,
    normalize_engine,
    os,
    pack_session_policy_snapshot,
    policy,
    secrets,
    threading,
    time,
)


class SupervisorLocalCapabilitiesPart:
    def _local_platform_descriptor(
        self,
        platform_id: str,
        *,
        discover: bool,
        managed_only: bool = False,
    ) -> dict[str, Any] | None:
        label, protocol = self._local_platform_identity(platform_id)
        if not discover:
            configured = platform_id == "ollama" or bool(
                isinstance(os.environ.get("KAIZEN_OPENAI_COMPAT_BASE_URL"), str)
                and os.environ.get("KAIZEN_OPENAI_COMPAT_BASE_URL", "").strip()
            )
            if not configured:
                return None
            models = self._managed_ollama_model_descriptors() if platform_id == "ollama" else []
            return {
                "id": platform_id,
                "label": label,
                "protocol": protocol,
                "availability": {
                    "state": "discovering",
                    "code": _CAPABILITY_DISCOVERY_PENDING,
                    "message": "Model discovery is pending; refresh capabilities after the daemon connects.",
                },
                "models": models,
                "default_model": None,
            }
        try:
            binding = self._local_platform_binding(platform_id, managed_only=managed_only)
        except Exception:  # noqa: BLE001 -- capability payloads expose no endpoint or exception text
            binding = None
            configured = platform_id == "ollama" or bool(
                isinstance(os.environ.get("KAIZEN_OPENAI_COMPAT_BASE_URL"), str)
                and os.environ.get("KAIZEN_OPENAI_COMPAT_BASE_URL", "").strip()
            )
            if not configured:
                return None
            return {
                "id": platform_id,
                "label": label,
                "protocol": protocol,
                "availability": {
                    "state": "unavailable",
                    "code": "DENIED_PLATFORM_UNAVAILABLE",
                    "message": "Platform configuration is invalid; repair the daemon-owned endpoint and refresh capabilities.",
                },
                "models": [],
                "default_model": None,
            }
        if binding is None:
            return None
        try:
            managed_binding = (
                binding if binding.managed
                else self._local_platform_binding(platform_id, managed_only=True)
            )
        except Exception:
            managed_binding = None
        managed = managed_binding is not None and secrets.compare_digest(
            managed_binding.endpoint_config_hash, binding.endpoint_config_hash,
        )
        try:
            if platform_id == "ollama" and not managed_only:
                models, _warnings, state = self._probe_ollama_models()
                if state != "available":
                    raise ValueError("Ollama catalog unavailable")
            else:
                models = self._probe_local_platform_models(binding)
        except Exception:  # noqa: BLE001 -- capability payloads expose no endpoint, credentials, or response bytes
            offline_models = self._managed_ollama_model_descriptors() if platform_id == "ollama" else []
            return {
                "id": platform_id,
                "label": label,
                "protocol": protocol,
                "_managed": managed,
                "availability": {
                    "state": "unavailable",
                    "code": "DENIED_PLATFORM_UNAVAILABLE",
                    "message": "Model catalog is unavailable; check the daemon-owned platform configuration and refresh capabilities.",
                },
                "models": offline_models,
                "default_model": None,
                "_endpoint_config_hash": binding.endpoint_config_hash,
            }
        return {
            "id": platform_id,
            "label": label,
            "protocol": protocol,
            "_managed": managed,
            "availability": {"state": "available", "code": None, "message": ""},
            "models": models,
            "default_model": None,
            "_endpoint_config_hash": binding.endpoint_config_hash,
        }

    def _compose_local_capability(self, *, discover: bool) -> dict[str, Any]:
        if discover:
            # fix F3 #4: probe the two local platforms CONCURRENTLY so a dead endpoint's bounded timeout
            # overlaps the live platform's catalog fetch instead of serializing in front of or behind it.
            # Each probe is internally bounded (_LOCAL_CATALOG_TIMEOUT); the outer join is a backstop only.
            outcomes: dict[str, dict[str, Any] | None] = {}
            errors: dict[str, BaseException] = {}

            def probe(platform_id: str) -> None:
                try:
                    outcomes[platform_id] = self._local_platform_descriptor(platform_id, discover=True)
                except BaseException as error:  # noqa: BLE001 -- re-raised on the composing thread below
                    errors[platform_id] = error

            probes = [
                threading.Thread(
                    target=probe, args=(platform_id,),
                    name=f"local-platform-probe-{platform_id}", daemon=True,
                )
                for platform_id in _LOCAL_PLATFORM_IDS
            ]
            for thread in probes:
                thread.start()
            deadline = time.monotonic() + _LOCAL_CATALOG_TIMEOUT + 2.0
            for thread in probes:
                thread.join(max(0.0, deadline - time.monotonic()))
            for platform_id in _LOCAL_PLATFORM_IDS:
                if platform_id in errors:
                    raise errors[platform_id]
            platforms = [
                descriptor
                for platform_id in _LOCAL_PLATFORM_IDS
                if (descriptor := outcomes.get(platform_id)) is not None
            ]
        else:
            platforms = [
                descriptor
                for platform_id in _LOCAL_PLATFORM_IDS
                if (descriptor := self._local_platform_descriptor(platform_id, discover=discover)) is not None
            ]
        ollama = next((item for item in platforms if item["id"] == "ollama"), None)
        primary = ollama or (platforms[0] if platforms else None)
        primary_availability = dict(primary["availability"]) if primary is not None else {
            "state": "unavailable",
            "code": "DENIED_LOCAL_RUNTIME_NOT_MANAGED",
            "message": "No DEVROOT-managed local runtime is selected.",
        }
        warnings = [] if primary_availability["state"] == "available" else [
            "A DEVROOT-managed local model runtime is not currently ready."
        ]
        return {
            "id": "local_llm",
            "label": "Local Model",
            "drivable": bool(platforms),
            "availability": primary_availability,
            "platforms": platforms,
            "default_platform": primary["id"] if primary is not None else None,
            "models": list(primary["models"]) if primary is not None else [],
            "default_model": primary.get("default_model") if primary is not None else None,
            "default_reasoning_effort": None,
            "auth_modes": ["none"],
            "permission_modes": list(self._ALL_PERMISSION_MODES),
            "warnings": warnings,
            "_code_proven_features": dict(_LOCAL_LLM_CODE_FEATURE_EVIDENCE),
        }

    def _local_llm_startup_capability(self) -> dict[str, Any]:
        """Publish configured platform identities without any HTTP or provider probe."""

        return self._compose_local_capability(discover=False)

    def _local_llm_capability(self) -> dict[str, Any]:
        """Discover exact model catalogs for configured local platforms."""

        return self._compose_local_capability(discover=True)

    def _codex_capability(self) -> dict[str, Any]:
        """Run Codex's non-turn installed-schema probe with D-workspace runtime scratch."""

        from ..adapters import codex

        root = (self.runtime_dir / "capability-cache" / "codex").resolve()
        descriptor = dict(codex.installed_capability(runtime_dir=root / "schema"))
        descriptor["model_catalog_transport_id"] = "codex-cli"
        return descriptor

    def _claude_capability(self, *, refresh_catalog: bool = False) -> dict[str, Any]:
        """Probe the pinned SDK catalog through a durable no-prompt C1/T5/D15 authority."""

        from ..adapters import claude_sdk
        target = self._frozen_claude_provider_target()
        if target is None:
            return dict(claude_sdk.unavailable_capability())
        if not readiness.domain_ready(self, "model_provider_writes"):
            return dict(claude_sdk.unavailable_capability(
                str(self._model_io_status.get("code") or "DENIED_MODEL_IO_PERSISTENCE"),
                runtime_ready=True,
            ))
        snapshot = self._build_session_snapshot("claude", "plan")
        try:
            session_id, agent_run_id = self._open_claude_capability_probe(snapshot)
        except Exception as error:  # noqa: BLE001 -- a record-plane failure keeps Claude capability dark
            self.log(f"Claude capability authority unavailable: {type(error).__name__}")
            return dict(claude_sdk.unavailable_capability(
                "DENIED_MODEL_IO_PERSISTENCE", runtime_ready=True,
            ))
        kwargs: dict[str, Any] = {
            "runtime_root": self.repo_root,
            "worker_command": list(target.command),
            "model_io_store": self._model_io_store,
            "session_id": session_id,
            "agent_run_id": agent_run_id,
            "context_manifest": self._context_manifest_inputs(snapshot),
        }
        if refresh_catalog:
            kwargs["refresh_models"] = True
        descriptor: dict[str, Any]
        try:
            descriptor = dict(claude_sdk.probe_capability(self.workspace_root, logger=self.log, **kwargs))
            conclusion = "success" if descriptor.get("drivable") is True else "failed"
            # ARC-039 change 4: stamp the frozen provider fingerprint as the endpoint identity so the
            # persisted snapshot records it and a later pass with an UNCHANGED endpoint can cut the
            # forced catalog refresh + the six feature probes.
            if descriptor.get("drivable") is True:
                descriptor["_endpoint_config_hash"] = target.fingerprint
            return descriptor
        except Exception as error:  # noqa: BLE001 -- capability probes always finalize their authority
            conclusion = "failed"
            self.log(f"Claude capability probe failed: {type(error).__name__}")
            return dict(claude_sdk.unavailable_capability(
                "DENIED_SDK_UNAVAILABLE", runtime_ready=True,
            ))
        finally:
            self._finalize_claude_capability_probe(session_id, agent_run_id, conclusion)

    def _open_claude_capability_probe(
        self,
        snapshot: policy.PolicySnapshot,
    ) -> tuple[str, str]:
        """Create one hidden no-prompt capability authority before constructing a provider Query."""

        from ... import session_records

        session_payload = {
            "engine": "claude",
            "policy_snapshot": pack_session_policy_snapshot(policy.snapshot_to_json(snapshot), {}),
        }
        session = session_records.session_start(_Namespace(
            payload_json=json.dumps(session_payload),
            controller="kaizen",
            mode="observe",
            auth_mode="subscription",
            engine="claude",
            permission_mode="plan",
            requested_model=None,
            requested_reasoning_effort=None,
            profile_hash=snapshot.profile_hash,
            title=None,
            summary=_CLAUDE_CAPABILITY_PROBE_SUMMARY,
            id=None,
            task_id=None,
            test=self._driven_test_records,
        ))
        session_id = str(session["id"])
        try:
            run = agent_runs.agent_run_start(_Namespace(
                payload_json=json.dumps({
                    "agent_type": "other",
                    # ARC-041: a capability probe run carries the 'capability_probe' surface marker so
                    # session_digest_sections excludes it from the R0 active-run surface. Its audit rows
                    # stay durable in agent_runs/agent_events.
                    "surface": "capability_probe",
                    "session_id": session_id,
                    "engine": "claude",
                    "auth_mode": "subscription",
                    "permission_mode": "plan",
                    "profile_hash": snapshot.profile_hash,
                }),
                summary=_CLAUDE_CAPABILITY_PROBE_SUMMARY,
                body="",
                task_id=None,
                agent_type="other",
                surface="capability_probe",
                test=self._driven_test_records,
            ))
        except Exception:
            self._close_session_record(session_id, "failed")
            raise
        agent_run_id = str(run["id"])
        self._record_ownership(agent_run_id)
        return session_id, agent_run_id

    def _finalize_claude_capability_probe(
        self,
        session_id: str,
        agent_run_id: str,
        conclusion: str,
    ) -> None:
        """Terminalize one capability authority and remove its orphan-sweep marker."""

        try:
            agent_runs.agent_run_finalize(_Namespace(
                agent_run_id=agent_run_id,
                conclusion=conclusion,
                summary=f"Claude capability probe {conclusion}",
                body="",
            ))
            self._close_session_record(session_id, conclusion)
            self._clear_ownership(agent_run_id)
        except Exception as error:  # noqa: BLE001 -- retained ownership lets the next boot sweep it
            self.log(f"Claude capability finalization failed ({agent_run_id}): {type(error).__name__}")

    def _frozen_claude_provider_target(self) -> _ClaudeProviderTarget | None:
        """Validate and cache the external provider pointer exactly once under the lock, including a validated-None result; every session uses that frozen target."""
        with self._claude_provider_target_lock:
            if not self._claude_provider_target_frozen:
                self._claude_provider_target = _validated_claude_provider_target(self.repo_root)
                self._claude_provider_target_frozen = True
            return self._claude_provider_target

    def _capability_for_engine(self, engine: str) -> dict[str, Any] | None:
        """Return cached engine truth; only direct pre-boot embeddings retain implicit TTL rebuilding."""

        wire_id = normalize_engine(engine)
        observed_at = time.monotonic()
        with self._capabilities_lock:
            missing = self._capabilities is None
            expired = self._capabilities_built_at > 0.0 and (
                observed_at - self._capabilities_built_at >= MODEL_CATALOG_TTL_SECONDS
            )
        if missing or expired and not self._booted:
            rebuilt = self._build_capabilities()
            with self._capabilities_lock:
                self._capabilities = rebuilt
                self._capabilities_built_at = time.monotonic()
        with self._capabilities_lock:
            for descriptor in self._capabilities or []:
                if descriptor.get("id") == wire_id:
                    return dict(descriptor)
        return None

    def _engine_feature(self, engine: str, name: str) -> bool:
        """True iff the engine's cached descriptor has feature `name` enabled."""
        descriptor = self._capability_for_engine(engine)
        features = descriptor.get("features") if isinstance(descriptor, Mapping) else None
        return isinstance(features, Mapping) and features.get(name) is True

