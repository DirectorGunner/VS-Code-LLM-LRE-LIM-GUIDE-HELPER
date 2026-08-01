"""Bounded validation and profile preparation shared by session start and resume."""

from __future__ import annotations

from ..supervisor_core import (
    CONTINUATION_MAX_BYTES,
    ContinuationTooLarge,
    Mapping,
    WriterClaimBinding,
    _LOCAL_MODEL_CAPABILITIES,
    _SOURCE_WRITER_MODES,
    build_continuation_prompt,
    validate_resume_metadata,
)


class SupervisorSessionPreparationPart:
    def _normalize_session_start_target_args(
        self,
        args: dict[str, Any],
        engine: str,
        target: Mapping[str, Any] | None,
    ) -> tuple[dict[str, Any], dict[str, Any] | None]:
        if target is None or engine != "local_llm":
            return args, None
        expected_platform = {
            "ollama": "ollama",
            "llama_cpp": "openai_compatible",
            "transformers": "transformers",
        }[str(target["id"])]
        request_profile = args.get("profile")
        if request_profile is not None and not isinstance(request_profile, Mapping):
            return args, {
                "status": "DENIED",
                "code": "DENIED_PROFILE_INVALID",
                "required_action": "profile must be a JSON object",
            }
        supplied_platform = (request_profile or {}).get("platform")
        if supplied_platform is not None and supplied_platform != expected_platform:
            return args, {
                "status": "DENIED",
                "code": "DENIED_PROVIDER_TARGET_MISMATCH",
                "provider_target_id": target["id"],
                "field": "profile.platform",
                "required_action": (
                    "the selected local target and profile.platform must identify the same runtime"
                ),
            }
        normalized = dict(args)
        normalized["profile"] = {
            **dict(request_profile or {}),
            "platform": expected_platform,
        }
        return normalized, None

    def _prepare_session_start_profile(
        self,
        *,
        engine: str,
        target: Mapping[str, Any] | None,
        model: object,
        args: Mapping[str, Any],
        image_attachments_enabled: bool,
    ) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
        profile_capability = target
        if target is not None and engine == "local_llm":
            target_platform = {
                "ollama": "ollama",
                "llama_cpp": "openai_compatible",
                "transformers": "transformers",
            }[str(target["id"])]
            profile_capability = {
                "id": "local_llm",
                "default_platform": target_platform,
                "permission_modes": target.get("permission_modes", []),
                "auth_modes": target.get("auth_modes", []),
                "platforms": [{
                    "id": target_platform,
                    "availability": target.get("availability", {}),
                    "models": target.get("models", []),
                    "_endpoint_config_hash": target.get("_endpoint_config_hash"),
                    "_catalog_root_hash": target.get("_catalog_root_hash"),
                }],
            }
        profile = self._validate_profile(
            engine,
            model,
            args.get("profile"),
            args.get("full_opt_in") is True,
            capability_override=profile_capability,
        )
        if isinstance(profile, dict) and profile.get("status") == "DENIED":
            return None, profile
        local_backend_flags = profile.get("backend_flags") if engine == "local_llm" else None
        if engine == "local_llm":
            image_attachments_enabled = (
                image_attachments_enabled
                and isinstance(local_backend_flags, Mapping)
                and local_backend_flags.get("vision") is True
            )
        local_provider: Callable[..., dict[str, Any]] | None = None
        if engine == "local_llm":
            local_binding = self._prepare_local_provider(
                profile,
                refresh_catalog=False,
                managed_only=target is not None,
            )
            if local_binding.get("status") != "OK":
                return None, local_binding
            profile["endpoint_config_hash"] = local_binding["endpoint_config_hash"]
            local_provider = local_binding.get("provider")
        return {
            "profile": profile,
            "effective_model": profile["model"],
            "reasoning_effort": profile["reasoning_effort"],
            "permission_mode": profile["permission_mode"],
            "auth_mode": profile["auth_mode"],
            "local_backend_flags": local_backend_flags,
            "local_provider": local_provider,
            "image_attachments_enabled": image_attachments_enabled,
        }, None

    def _prepare_session_start_workspace(
        self,
        *,
        engine: str,
        permission_mode: str,
        continuation_session_id: str | None,
        continuation_run_id: str | None,
        args: Mapping[str, Any],
        image_attachments_enabled: bool,
        governed_context_enabled: bool,
    ) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
        snapshot = self._build_session_snapshot(engine, permission_mode)
        writer_claim: WriterClaim | None = None
        deferred_lineage_claim = False
        if permission_mode in _SOURCE_WRITER_MODES:
            writer_claim, writer_denial = self._acquire_writer_claim(
                permission_mode,
                **({"session_id": continuation_session_id} if continuation_session_id else {}),
            )
            if writer_denial is not None:
                holder = writer_denial.get("holder") if isinstance(writer_denial, Mapping) else None
                same_predecessor = (
                    continuation_run_id is not None
                    and isinstance(holder, Mapping)
                    and holder.get("session_id") == continuation_session_id
                    and holder.get("agent_run_id") == continuation_run_id
                )
                if not same_predecessor:
                    return None, writer_denial
                deferred_lineage_claim = True
        writer_claim_binding = WriterClaimBinding(
            writer_claim.claim_id if writer_claim is not None else None
        )
        try:
            materialized, denial = self._materialize_request_artifacts(
                engine=engine,
                snapshot=snapshot,
                scope_id=continuation_session_id or "session-start",
                args=args,
                image_enabled=image_attachments_enabled,
                context_enabled=governed_context_enabled,
            )
        except Exception:  # noqa: BLE001 - unexpected materializer faults are pre-record denials
            materialized, denial = None, {
                "status": "DENIED",
                "code": "DENIED_CONTEXT_INVALID",
                "required_action": "retry without invalid attachment or context references",
            }
        if denial is not None or materialized is None:
            if writer_claim is not None and not self._release_claim(writer_claim.claim_id):
                return None, self._writer_lease.recovery_denial()
            return None, denial or {
                "status": "DENIED",
                "code": "DENIED_CONTEXT_INVALID",
                "required_action": "retry without invalid attachment or context references",
            }
        return {
            "snapshot": snapshot,
            "profile_hash": snapshot.profile_hash,
            "writer_claim": writer_claim,
            "deferred_lineage_claim": deferred_lineage_claim,
            "writer_claim_binding": writer_claim_binding,
            "materialized": materialized,
        }, None

    def _session_start_profile_views(
        self,
        *,
        profile: Mapping[str, Any],
        model: object,
        permission_mode: str,
        auth_mode: str,
        max_turns: int | None,
        effective_model: object,
        reasoning_effort: object,
        target: Mapping[str, Any] | None,
        engine: str,
        local_backend_flags: Mapping[str, Any] | None,
    ) -> tuple[object, object, dict[str, Any], dict[str, Any]]:
        requested_model = (
            profile.get("profile_model")
            if profile.get("profile_model") is not None
            else model
        )
        requested_reasoning_effort = profile.get("profile_reasoning_effort")
        requested = {
            "model": requested_model,
            "reasoning_effort": requested_reasoning_effort,
            "permission_mode": permission_mode,
            "auth_mode": auth_mode,
            "max_turns": max_turns,
        }
        effective = {
            "model": effective_model,
            "reasoning_effort": reasoning_effort,
            "permission_mode": permission_mode,
            "auth_mode": auth_mode,
            "max_turns": max_turns,
        }
        if target is not None:
            requested["provider_target_id"] = target["id"]
            effective["provider_target_id"] = target["id"]
            effective["transport_id"] = target["transport_id"]
        if engine == "local_llm":
            requested["platform"] = profile.get("profile_platform")
            effective["platform"] = profile["platform"]
            effective["endpoint_config_hash"] = profile["endpoint_config_hash"]
            effective["backend_flags"] = dict(local_backend_flags or {})
        return requested_model, requested_reasoning_effort, requested, effective

    def _prepare_session_start_continuation(
        self,
        *,
        continuation_session_id: str | None,
        engine: str,
        prompt: str,
        materialized: Any,
        writer_claim: WriterClaim | None,
    ) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
        if continuation_session_id is None:
            return {
                "adapter_prompt": None,
                "resume_metadata": None,
                "retained_payload_ids": (),
                "retained_revision_ids": (),
            }, None
        history = self._driven_continuation_history(
            continuation_session_id,
            engine,
            force_legacy=True,
        )
        try:
            continuation_prompt = build_continuation_prompt(
                history.messages,
                prompt,
                materialized.runtime_context,
                already_omitted=history.invalid_message_count,
            )
        except ContinuationTooLarge:
            if writer_claim is not None and not self._release_claim(writer_claim.claim_id):
                return None, self._writer_lease.recovery_denial()
            return None, {
                "status": "DENIED",
                "code": "DENIED_CONTEXT_TOO_LARGE",
                "field": "prompt",
                "limit_bytes": CONTINUATION_MAX_BYTES,
                "required_action": (
                    "reduce the prompt or current governed context before retrying"
                ),
            }
        retained_payload_ids, retained_revision_ids = self._retained_context_ids(
            history,
            continuation_prompt.retained_message_count,
        )
        return {
            "adapter_prompt": continuation_prompt.adapter_prompt,
            "resume_metadata": validate_resume_metadata({
                "resume_fidelity": "reduced",
                "omitted_message_count": continuation_prompt.omitted_message_count,
                "expired_artifacts": list(history.expired_artifacts),
            }),
            "retained_payload_ids": retained_payload_ids,
            "retained_revision_ids": retained_revision_ids,
        }, None

    def _resolve_resume_provider_target(
        self,
        *,
        durable_profile: Mapping[str, Any] | None,
        engine: str,
        run_model: object,
        auth_mode: str,
        permission_mode: str,
    ) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
        provider_target: dict[str, Any] | None = None
        persisted_target_id = (
            durable_profile.get("provider_target_id")
            if isinstance(durable_profile, Mapping)
            else None
        )
        if persisted_target_id is not None:
            provider_target, target_denial = self._resolve_provider_target(
                persisted_target_id,
                engine,
            )
            if target_denial is not None:
                return None, target_denial
            if (
                provider_target is None
                or durable_profile.get("transport_id") != provider_target.get("transport_id")
            ):
                return None, {
                    "status": "DENIED",
                    "code": "DENIED_PROVIDER_TARGET_MISMATCH",
                    "provider_target_id": persisted_target_id,
                    "required_action": (
                        "start a new conversation after the provider transport changes"
                    ),
                }
        direct_claude_transport = bool(
            provider_target is not None
            and provider_target.get("transport_id") in ("claude-vscode", "claude-cli")
        )
        gate = self._gate_driven_engine(engine, provider_target=provider_target)
        if gate is not None:
            return None, gate
        if provider_target is not None:
            target_models = [
                item
                for item in provider_target.get("models", [])
                if isinstance(item, Mapping)
            ]
            if target_models and not any(item.get("id") == run_model for item in target_models):
                return None, {
                    "status": "DENIED",
                    "code": "DENIED_MODEL_UNAVAILABLE",
                    "field": "model",
                    "model": run_model,
                    "provider_target_id": provider_target["id"],
                    "required_action": (
                        "refresh capabilities and start a new conversation with an exact model "
                        "from this target"
                    ),
                }
            if engine != "local_llm" and (
                auth_mode not in provider_target.get("auth_modes", [])
                or permission_mode not in provider_target.get("permission_modes", [])
            ):
                return None, {
                    "status": "DENIED",
                    "code": "DENIED_PROFILE_UNSUPPORTED",
                    "provider_target_id": provider_target["id"],
                    "required_action": (
                        "start a new conversation with a profile supported by this exact target"
                    ),
                }
        return {
            "provider_target": provider_target,
            "direct_claude_transport": direct_claude_transport,
        }, None

    def _prepare_resume_local_profile(
        self,
        *,
        engine: str,
        durable_profile: Mapping[str, Any] | None,
        run_model: object,
        provider_target: Mapping[str, Any] | None,
        image_attachments_enabled: bool,
    ) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
        if engine != "local_llm":
            return {
                "durable_local_profile": None,
                "local_backend_flags": None,
                "local_provider": None,
                "image_attachments_enabled": image_attachments_enabled,
            }, None
        durable_local_profile = durable_profile
        if durable_local_profile is None or durable_local_profile.get("model") != run_model:
            return None, {
                "status": "DENIED",
                "code": "DENIED_MODEL_UNAVAILABLE",
                "field": "model",
                "required_action": (
                    "start a new conversation with one exact advertised model"
                ),
            }
        raw_backend_flags = durable_local_profile.get("backend_flags")
        if (
            not isinstance(raw_backend_flags, Mapping)
            or set(raw_backend_flags) != set(_LOCAL_MODEL_CAPABILITIES)
            or any(
                type(raw_backend_flags[name]) is not bool
                for name in _LOCAL_MODEL_CAPABILITIES
            )
            or raw_backend_flags.get("completion") is not True
        ):
            return None, {
                "status": "DENIED",
                "code": "DENIED_MODEL_CAPABILITY_UNAVAILABLE",
                "field": "model",
                "model": run_model,
                "required_action": (
                    "start a new conversation after refreshing exact model capabilities"
                ),
            }
        local_backend_flags = {
            name: raw_backend_flags[name]
            for name in _LOCAL_MODEL_CAPABILITIES
        }
        image_attachments_enabled = (
            image_attachments_enabled and local_backend_flags["vision"]
        )
        local_binding = self._prepare_local_provider(
            durable_local_profile,
            refresh_catalog=self._adapter_factory is None,
            require_persisted_hash=True,
            managed_only=provider_target is not None,
        )
        if local_binding.get("status") != "OK":
            return None, local_binding
        durable_local_profile["endpoint_config_hash"] = local_binding[
            "endpoint_config_hash"
        ]
        return {
            "durable_local_profile": durable_local_profile,
            "local_backend_flags": local_backend_flags,
            "local_provider": local_binding.get("provider"),
            "image_attachments_enabled": image_attachments_enabled,
        }, None

    def _resume_profile_views(
        self,
        *,
        agent_run_id: str,
        engine: str,
        run_row: Any,
        session_row: Any,
        snapshot: policy.PolicySnapshot,
        snapshot_rebuilt: bool,
        run_profile_hash: str,
        permission_mode: str,
        auth_mode: str,
        provider_target: Mapping[str, Any] | None,
        durable_local_profile: Mapping[str, Any] | None,
        local_backend_flags: Mapping[str, Any] | None,
    ) -> dict[str, Any]:
        effective_model = run_row[4]
        reasoning_effort = run_row[5]
        max_turns = self._durable_max_turns(agent_run_id, engine)
        requested_model = run_row[6] if run_row[6] is not None else session_row[7]
        requested_reasoning_effort = (
            run_row[7] if run_row[7] is not None else session_row[8]
        )
        profile_hash = (
            snapshot.profile_hash
            if snapshot_rebuilt
            else str(run_profile_hash or snapshot.profile_hash)
        )
        effective = {
            "model": effective_model,
            "reasoning_effort": reasoning_effort,
            "permission_mode": permission_mode,
            "auth_mode": auth_mode,
            "max_turns": max_turns,
        }
        requested = {
            "model": requested_model,
            "reasoning_effort": requested_reasoning_effort,
            "permission_mode": permission_mode,
            "auth_mode": auth_mode,
            "max_turns": max_turns,
        }
        if provider_target is not None:
            requested["provider_target_id"] = provider_target["id"]
            effective["provider_target_id"] = provider_target["id"]
            effective["transport_id"] = provider_target["transport_id"]
        if durable_local_profile is not None:
            requested["platform"] = None
            effective["platform"] = durable_local_profile["platform"]
            effective["endpoint_config_hash"] = durable_local_profile[
                "endpoint_config_hash"
            ]
            effective["backend_flags"] = dict(local_backend_flags or {})
        return {
            "effective_model": effective_model,
            "reasoning_effort": reasoning_effort,
            "max_turns": max_turns,
            "requested_model": requested_model,
            "requested_reasoning_effort": requested_reasoning_effort,
            "profile_hash": profile_hash,
            "effective": effective,
            "requested": requested,
        }
