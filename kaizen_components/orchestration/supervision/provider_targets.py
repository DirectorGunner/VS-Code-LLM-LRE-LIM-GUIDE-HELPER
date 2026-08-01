"""SupervisorProviderTargetsPart implementation fragment."""

from __future__ import annotations

from ..supervisor_core import (
    KaizenDenied,
    Mapping,
    Path,
    shutil,
)


class SupervisorProviderTargetsPart:
    def _codex_target_command(
        self,
        transport_id: str,
        *,
        revalidate_registration: bool = True,
    ) -> list[str] | None:
        """Resolve Codex transport command; execution paths revalidate extension bytes by default."""

        if transport_id == "codex-cli":
            executable = self._codex_cli_executable()
            if executable is None:
                return None
        elif transport_id == "codex-vscode":
            registration = self._runtime_registration_for(
                transport_id,
                revalidate=revalidate_registration,
            )
            if registration is None:
                return None
            executable = registration.extension_root.joinpath(
                *registration.executable_relative_path.split("/"),
            )
        else:
            return None
        try:
            executable = executable.resolve(strict=True)
        except OSError:
            return None
        return [str(executable), "app-server"] if executable.is_file() else None

    def _claude_target_command(
        self,
        transport_id: str,
        *,
        revalidate_registration: bool = True,
    ) -> list[str] | None:
        """Resolve Claude transport command; execution paths revalidate extension bytes by default."""

        if transport_id == "claude-cli":
            raw = shutil.which("claude")
            if raw is None:
                return None
            executable = Path(raw)
        elif transport_id == "claude-vscode":
            registration = self._runtime_registration_for(
                transport_id,
                revalidate=revalidate_registration,
            )
            if registration is None:
                return None
            executable = registration.extension_root.joinpath(
                *registration.executable_relative_path.split("/"),
            )
        else:
            return None
        try:
            executable = executable.resolve(strict=True)
        except OSError:
            return None
        return [str(executable)] if executable.is_file() else None

    def _cached_provider_target_capability(
        self,
        transport_id: str,
        command: list[str],
    ) -> dict[str, Any] | None:
        """Return a cache hit only for the same target and exact resolved command."""

        lock = getattr(self, "_provider_target_capabilities_lock", None)
        cache = getattr(self, "_provider_target_capabilities", None)
        if lock is None or not isinstance(cache, dict):
            return None
        with lock:
            descriptor = cache.get(transport_id)
            if not isinstance(descriptor, Mapping):
                return None
            provenance = descriptor.get("provenance")
            if descriptor.get("transport_id") != transport_id \
                    or not isinstance(provenance, Mapping) \
                    or provenance.get("transport_id") != transport_id \
                    or provenance.get("command_sha256") != self._provider_target_command_sha256(command):
                return None
            return self._public_capability_value(descriptor)

    def _cached_local_provider_target_capability(
        self,
        transport_id: str,
        binding: _LocalPlatformBinding,
    ) -> dict[str, Any] | None:
        """Return a managed catalog only when it belongs to the current active-pointer endpoint."""

        with self._provider_target_capabilities_lock:
            descriptor = self._provider_target_capabilities.get(transport_id)
            if not isinstance(descriptor, Mapping):
                return None
            provenance = descriptor.get("provenance")
            if descriptor.get("transport_id") != transport_id \
                    or descriptor.get("managed") is not True \
                    or not isinstance(provenance, Mapping) \
                    or provenance.get("transport_id") != transport_id \
                    or provenance.get("managed") is not True:
                return None
            endpoint_hash = provenance.get("endpoint_config_hash")
            catalog_hash = provenance.get("catalog_root_hash")
            if endpoint_hash != binding.endpoint_config_hash and not (
                isinstance(catalog_hash, str) and len(catalog_hash) == 64
            ):
                return None
            return self._public_capability_value(descriptor)

    @staticmethod
    def _provider_target_is_last_good(
        transport_id: str,
        descriptor: Any,
    ) -> bool:
        """True only for one successful exact catalog carrying structurally valid hashed provenance."""

        expected_id = {
            "codex-cli": "codex",
            "codex-vscode": "codex",
            "claude-cli": "claude",
            "claude-vscode": "claude",
            "ollama": "ollama",
            "llama-cpp": "openai_compatible",
            "transformers": "transformers",
        }.get(transport_id)
        if not isinstance(descriptor, Mapping) or descriptor.get("id") != expected_id \
                or descriptor.get("transport_id") != transport_id:
            return False
        availability = descriptor.get("availability")
        models = descriptor.get("models")
        provenance = descriptor.get("provenance")
        model_ids = [
            model.get("id")
            for model in models
            if isinstance(model, Mapping) and isinstance(model.get("id"), str) and model.get("id")
        ] if isinstance(models, list) else []
        if not isinstance(availability, Mapping) or availability.get("state") != "available" \
                or not model_ids or len(model_ids) != len(models) or len(set(model_ids)) != len(model_ids) \
                or not isinstance(provenance, Mapping) or provenance.get("transport_id") != transport_id:
            return False
        identity = provenance.get(
            "catalog_root_hash" if transport_id == "transformers" else
            "endpoint_config_hash" if transport_id in ("ollama", "llama-cpp") else "command_sha256"
        )
        if not isinstance(identity, str) or len(identity) != 64 \
                or any(character not in "0123456789abcdef" for character in identity):
            return False
        return transport_id not in ("ollama", "llama-cpp", "transformers") or (
            descriptor.get("managed") is True and provenance.get("managed") is True
        )

    def _refresh_provider_target_capabilities(self) -> None:
        """Probe exact targets and atomically retain any provenance-valid last-good catalog."""

        from ..adapters import claude_cli, codex

        with self._provider_target_capabilities_lock:
            previous = dict(self._provider_target_capabilities)
        discovered: dict[str, dict[str, Any]] = {}
        probes = (
            ("codex-cli", self._codex_target_command, codex.probe_exact_capability),
            ("codex-vscode", self._codex_target_command, codex.probe_exact_capability),
            ("claude-cli", self._claude_target_command, claude_cli.probe_exact_capability),
            ("claude-vscode", self._claude_target_command, claude_cli.probe_exact_capability),
        )
        for transport_id, resolver, probe in probes:
            command = resolver(transport_id)
            if command is None or self._stop.is_set():
                continue
            descriptor = probe(
                command,
                workspace_root=self.workspace_root,
                transport_id=transport_id,
                **({"logger": self.log} if transport_id.startswith("codex-") else {}),
            )
            provenance = descriptor.get("provenance") if isinstance(descriptor, Mapping) else None
            if isinstance(descriptor, Mapping) \
                    and descriptor.get("transport_id") == transport_id \
                    and isinstance(provenance, Mapping) \
                    and provenance.get("transport_id") == transport_id \
                    and provenance.get("command_sha256") == self._provider_target_command_sha256(command):
                discovered[transport_id] = dict(descriptor)
        for platform_id, transport_id in (("ollama", "ollama"), ("openai_compatible", "llama-cpp")):
            if self._stop.is_set():
                break
            try:
                binding = self._local_platform_binding(platform_id, managed_only=True)
                descriptor = (
                    self._local_platform_descriptor(platform_id, discover=True, managed_only=True)
                    if binding is not None else None
                )
            except Exception:  # noqa: BLE001 -- one managed runtime cannot poison the target catalog
                continue
            if not isinstance(descriptor, Mapping) \
                    or descriptor.get("_endpoint_config_hash") != binding.endpoint_config_hash:
                continue
            discovered[transport_id] = {
                **dict(descriptor),
                "transport_id": transport_id,
                "managed": True,
                "provenance": {
                    "transport_id": transport_id,
                    "managed": True,
                    "endpoint_config_hash": binding.endpoint_config_hash,
                },
            }
        try:
            from ...model_catalog import discover_target_descriptors, merge_runtime_descriptor, retain_previous_models

            local_catalogs = discover_target_descriptors()
            for transport_id, catalog in local_catalogs.items():
                catalog = retain_previous_models(catalog, previous.get(transport_id))
                live = discovered.get(transport_id)
                discovered[transport_id] = (
                    merge_runtime_descriptor(catalog, live)
                    if isinstance(live, Mapping) and transport_id in ("ollama", "llama-cpp")
                    else dict(catalog)
                )
        except Exception as error:  # noqa: BLE001 -- filesystem reconciliation cannot poison vendor catalogs
            self.log(f"Local model catalog refresh failed: {type(error).__name__}")
        with self._provider_target_capabilities_lock:
            merged = dict(discovered)
            for transport_id, descriptor in previous.items():
                if transport_id not in ("ollama", "llama-cpp", "transformers") \
                        and self._provider_target_is_last_good(transport_id, descriptor) \
                        and not self._provider_target_is_last_good(
                            transport_id, discovered.get(transport_id),
                        ):
                    merged[transport_id] = descriptor
            self._provider_target_capabilities = merged
        self._persist_provider_target_capabilities(merged)

    def _persist_provider_target_capabilities(
        self,
        descriptors: Mapping[str, Any],
    ) -> None:
        """Best-effort persist the exact target catalogs in one existing-table public envelope."""

        from ... import capability_snapshots

        try:
            snapshot = capability_snapshots.provider_target_snapshot(descriptors)
            if snapshot is None:
                self.log("Provider target snapshot persist skipped: invalid or oversized envelope")
                return
            capability_snapshots.upsert_provider_target_snapshot(
                str(self.workspace_root),
                snapshot,
                test=getattr(self, "_driven_test_records", False),
            )
        except Exception as error:  # noqa: BLE001 -- a record-plane failure keeps the live catalog
            self.log(f"Provider target snapshot persist failed: {type(error).__name__}")

    def _claude_hook_capture_available(self) -> bool:
        """True only when every marker-owned Claude hook points at the current local capture shim."""

        from .. import hooked

        try:
            settings = self._load_settings(self._claude_settings_path())
        except KaizenDenied:
            return False
        mode = self._marker_owned_mode(settings)
        if mode is None:
            return False
        desired = self._desired_hooks_block(mode)
        hooks = settings.get("hooks")
        if not isinstance(hooks, Mapping):
            return False
        return all(
            isinstance(hooks.get(event), list)
            and [
                entry for entry in hooks[event]
                if self._owned_hook_mode(event, entry) is not None
            ] == desired.get(event)
            for event in hooked.HOOK_EVENTS
        )

    def _codex_hook_capture_configured(self) -> bool:
        """True when exact project hook definitions exist; Codex trust remains unobservable."""

        try:
            result = self._codex_hooks_verify()
        except Exception:  # noqa: BLE001 -- capability projection does not mutate malformed config
            return False
        return bool(result.get("installed") and result.get("shim_present"))

    def _runtime_registration_for(
        self,
        transport_id: str,
        *,
        revalidate: bool = True,
    ) -> Any | None:
        """Return a live socket-owned registration; probe/turn callers revalidate bytes by default."""

        lock = getattr(self, "_runtime_registrations_lock", None)
        registrations = getattr(self, "_runtime_registrations", None)
        if lock is None or not isinstance(registrations, dict):
            return None
        with lock:
            candidates = [
                (window_id, closer, entry)
                for window_id, (closer, entries) in registrations.items()
                for entry in entries
                if entry.transport_id == transport_id
            ]
        for window_id, closer, entry in candidates:
            # The keepalive handler already validated package identity, containment, and the full executable
            # hash before installing this socket-owned registration. Read-only capability projection may use
            # that bounded fact without re-reading hundreds of megabytes; every probe/turn keeps the default
            # full revalidation immediately before provider execution.
            if not revalidate:
                return entry
            validated = self._revalidate_runtime_registration(entry)
            if validated is not None:
                return validated
            with lock:
                current = registrations.get(window_id)
                if current is not None and current[0] is closer:
                    registrations[window_id] = (
                        closer, tuple(item for item in current[1] if item is not entry),
                    )
        return None

    @classmethod
    def _public_capability_value(cls, value: Any) -> Any:
        """Detach capability values and remove daemon-private binding evidence recursively."""

        if isinstance(value, Mapping):
            return {
                str(key): cls._public_capability_value(item)
                for key, item in value.items()
                if not str(key).startswith("_")
            }
        if isinstance(value, list):
            return [cls._public_capability_value(item) for item in value]
        return value

