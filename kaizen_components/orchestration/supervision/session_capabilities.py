"""SupervisorSessionCapabilitiesPart implementation fragment."""

from __future__ import annotations

from ..supervisor_core import (
    MODEL_CATALOG_TTL_SECONDS,
    Mapping,
    Path,
    _CAPABILITY_DISCOVERY_PENDING,
    _EXTENSION_PACKAGE_MAX_BYTES,
    _PROVIDER_TARGET_SPECS,
    copy,
    hashlib,
    json,
    os,
    platform,
    shutil,
    time,
)


class SupervisorSessionCapabilitiesPart:
    def _handle_session_capabilities(self, args: dict[str, Any]) -> dict[str, Any]:
        """Return per-engine capability descriptors (plan "Canonical engine names and capability
        discovery"). Engine ids on the wire are the canonical set (``local_llm``, ``codex``, ``claude``);
        the internal ``claude_cli`` lane key is normalized away here. Boot caches local truth plus
        fail-closed vendor placeholders; only ``refresh: true`` runs vendor discovery. Discovery never
        starts an authenticated turn and Codex schema scratch stays below the D-workspace runtime."""
        refresh = args.get("refresh") is True
        # fix glue-shutdown / PART A #1: force:true (only meaningful with refresh:true) bypasses the TTL
        # fresh-gate for this pass so an explicit user-driven discovery (Discover/Re-discover, runtime-start
        # glue) always re-probes even against a minutes-old snapshot recorded while the runtime was DOWN.
        force = refresh and args.get("force") is True
        observed_at = time.monotonic()
        loopback_ready = self._loopback is not None
        if refresh:
            self._refresh_capabilities(force=force)
        else:
            with self._capabilities_lock:
                missing = self._capabilities is None
                expired = self._capabilities_built_at > 0.0 and (
                    observed_at - self._capabilities_built_at >= MODEL_CATALOG_TTL_SECONDS
                )
                local_pending = any(
                    descriptor.get("id") == "local_llm"
                    and isinstance(descriptor.get("availability"), Mapping)
                    and descriptor["availability"].get("code") == _CAPABILITY_DISCOVERY_PENDING
                    for descriptor in (self._capabilities or [])
                )
                # PART A #2: a persisted-UNAVAILABLE local descriptor is ALSO re-probe-eligible on refresh:false
                # so an idle poll heals the catalog once a stopped local runtime comes back up (no click). This
                # is rate-limited below; the 'discovering' pending path above stays unthrottled (it is a one-shot
                # hydration, not a re-probe of a down endpoint).
                local_unavailable = any(
                    descriptor.get("id") == "local_llm"
                    and isinstance(descriptor.get("availability"), Mapping)
                    and (
                        descriptor["availability"].get("code") == "DENIED_PLATFORM_UNAVAILABLE"
                        or descriptor["availability"].get("state") == "unavailable"
                    )
                    for descriptor in (self._capabilities or [])
                )
            if (self._booted or loopback_ready) and (
                local_pending or (local_unavailable and self._local_self_heal_reprobe_due(observed_at))
            ):
                self._refresh_local_capability()
            # ARC-039: refresh:false MUST serve instantly and MUST NOT run a live probe. When the
            # in-memory cache is missing on a booted daemon, hydrate from the persisted snapshot instead
            # of probing; the snapshot carries probed_at so the wire object surfaces staleness.
            if missing and (self._booted or loopback_ready):
                hydrated = self._hydrate_capabilities_from_snapshot()
                if hydrated is not None:
                    with self._capabilities_lock:
                        if self._capabilities is None:
                            self._capabilities = hydrated
                            self._capabilities_built_at = time.monotonic()
            # Production callers cannot reach this path before boot. Preserve direct pre-boot test and
            # embedding behavior without making a booted daemon run implicit vendor probes.
            elif missing or expired and not (self._booted or loopback_ready):
                rebuilt = self._build_capabilities()
                with self._capabilities_lock:
                    self._capabilities = rebuilt
                    self._capabilities_built_at = time.monotonic()
        with self._capabilities_lock:
            # Keep the private endpoint hash long enough for the local Provider projection to prove that
            # the freshly probed platform is the selected DEVROOT-managed endpoint. Public output still
            # strips every private field below.
            projected_engines = copy.deepcopy(self._capabilities or [])
        engines = self._public_capability_value(projected_engines)
        return {
            "status": "OK",
            "engines": engines,
            "provider_targets": self._public_capability_value(self._provider_targets(projected_engines)),
            "workspace_targeting": {
                "available": True,
                "workspace_root": str(self.workspace_root),
            },
        }

    def _provider_targets(self, engines: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Project six direct surface choices from engine, registration, PATH, and managed-runtime truth."""

        by_engine = {
            item.get("id"): item for item in engines if isinstance(item, Mapping)
        }
        codex_hook_capture = self._codex_hook_capture_configured()
        claude_hook_capture = self._claude_hook_capture_available()
        targets: list[dict[str, Any]] = []
        for target_id, label, engine_id, provider_id, transport_id in _PROVIDER_TARGET_SPECS:
            if target_id == "transformers":
                with self._provider_target_capabilities_lock:
                    cached = self._provider_target_capabilities.get(transport_id)
                    descriptor = dict(cached) if isinstance(cached, Mapping) else None
                source = descriptor or {}
                models = [dict(model) for model in source.get("models", []) if isinstance(model, Mapping)]
                availability = dict(source.get("availability") or {
                    "state": "unavailable",
                    "code": "DENIED_TRANSFORMERS_RUNTIME_UNAVAILABLE",
                    "message": "No validated local Transformers catalog is available.",
                })
                provenance = source.get("provenance") if isinstance(source.get("provenance"), Mapping) else {}
                catalog_hash = provenance.get("catalog_root_hash")
                detected = any("transformers" in model.get("runtime_ids", []) for model in models)
                targets.append({
                    "id": target_id, "label": label, "engine_id": engine_id,
                    "provider_id": provider_id, "transport_id": transport_id,
                    "detected": detected,
                    "provider_default_preflight": False,
                    "availability": availability,
                    "observation": {
                        "state": "unavailable", "code": "DENIED_OBSERVE_NOT_APPLICABLE",
                        "message": "In-process local runtimes use governed direct transport.",
                    },
                    "drivable": bool(source.get("drivable") is True and availability.get("state") == "available"),
                    "auth_modes": list(source.get("auth_modes") or ["none"]),
                    "permission_modes": list(source.get("permission_modes") or self._ALL_PERMISSION_MODES),
                    "models": models,
                    "default_model": source.get("default_model") if isinstance(source.get("default_model"), str) else None,
                    **({"_catalog_root_hash": catalog_hash} if isinstance(catalog_hash, str) else {}),
                })
                continue
            if target_id in ("ollama", "llama_cpp"):
                platform_id = "ollama" if target_id == "ollama" else "openai_compatible"
                try:
                    binding = self._local_platform_binding(platform_id, managed_only=True)
                except Exception:  # noqa: BLE001 -- target output exposes no endpoint details
                    binding = None
                detected = binding is not None
                local_engine = by_engine.get("local_llm") or {}
                live_platform = next((
                    candidate for candidate in local_engine.get("platforms", [])
                    if isinstance(candidate, Mapping)
                    and candidate.get("id") == platform_id
                    and binding is not None
                    and candidate.get("_endpoint_config_hash") == binding.endpoint_config_hash
                ), None)
                # A live local-engine probe is the newest exact truth for the same managed endpoint. Prefer
                # it over the separately probed target cache so a slow vendor-target pass cannot leave Chat
                # showing "runtime selected" after Ollama and its model catalog are already available.
                platform = live_platform or (
                    self._cached_local_provider_target_capability(transport_id, binding)
                    if binding is not None else None
                )
                if platform is None and binding is not None:
                    platform = self._local_platform_descriptor(
                        platform_id, discover=False, managed_only=True,
                    )
                if not detected:
                    availability = {
                        "state": "unavailable",
                        "code": "DENIED_LOCAL_RUNTIME_NOT_MANAGED",
                        "message": f"No {label} runtime is selected.",
                    }
                    models = (
                        self._managed_ollama_model_descriptors()
                        if target_id == "ollama" else []
                    )
                    default_model = None
                elif platform is None:
                    availability = {
                        "state": "discovering",
                        "code": _CAPABILITY_DISCOVERY_PENDING,
                        "message": f"{label} is selected; model discovery is pending.",
                    }
                    models = (
                        self._managed_ollama_model_descriptors()
                        if target_id == "ollama" else []
                    )
                    default_model = None
                else:
                    availability = dict(platform.get("availability") or {})
                    models = [
                        dict(model) for model in platform.get("models", [])
                        if isinstance(model, Mapping)
                    ]
                    candidate = platform.get("default_model")
                    default_model = (
                        candidate
                        if isinstance(candidate, str)
                        and any(model.get("id") == candidate for model in models)
                        else None
                    )
                targets.append({
                    "id": target_id, "label": label, "engine_id": engine_id,
                    "provider_id": provider_id, "transport_id": transport_id,
                    "detected": detected,
                    "provider_default_preflight": False,
                    "availability": availability,
                    "observation": {
                        "state": "unavailable", "code": "DENIED_OBSERVE_NOT_APPLICABLE",
                        "message": "Local runtimes use governed direct transport.",
                    },
                    "drivable": bool(
                        detected and platform is not None
                        and availability.get("state") == "available" and models
                    ),
                    "auth_modes": ["none"],
                    "permission_modes": list(self._ALL_PERMISSION_MODES),
                    "models": models, "default_model": default_model,
                    **({"_endpoint_config_hash": binding.endpoint_config_hash} if binding is not None else {}),
                })
                continue
            engine = by_engine.get(engine_id) or {}
            extension_surface = transport_id.endswith("-vscode")
            resolver = (
                self._codex_target_command
                if provider_id == "codex"
                else self._claude_target_command
            )
            exact_command = (
                resolver(transport_id, revalidate_registration=False)
                if extension_surface else resolver(transport_id)
            )
            registered = exact_command is not None
            source = engine
            provider_default_preflight = False
            if not registered:
                availability = {
                    "state": "unavailable",
                    "code": (
                        "DENIED_EXTENSION_RUNTIME_UNREGISTERED"
                        if extension_surface else "DENIED_CLI_UNAVAILABLE"
                    ),
                    "message": f"{label} was not detected for this daemon window.",
                }
                models = []
            else:
                exact = self._cached_provider_target_capability(
                    transport_id, exact_command,
                ) if exact_command is not None else None
                source = exact if exact is not None else engine
                catalog_transport_id = (
                    source.get("transport_id")
                    if exact is not None else source.get("model_catalog_transport_id")
                )
                models = [
                    dict(model) for model in source.get("models", [])
                    if source.get("drivable") is True and isinstance(model, Mapping)
                    and catalog_transport_id == transport_id
                ]
                engine_availability = engine.get("availability")
                provider_default_preflight = bool(
                    exact is None
                    and transport_id == "codex-cli"
                    and isinstance(engine_availability, Mapping)
                    and engine_availability.get("code") == "DENIED_ENGINE_DEGRADED"
                    and engine.get("permission_modes")
                )
                if exact is not None and not models:
                    availability = dict(exact.get("availability") or {
                        "state": "unavailable",
                        "code": "DENIED_PROVIDER_MODEL_CATALOG_UNAVAILABLE",
                        "message": f"{label} exact model discovery failed.",
                    })
                elif models or provider_default_preflight:
                    availability = {
                        "state": "available",
                        "code": "PROVIDER_TRANSPORT_DETECTED",
                        "message": (
                            f"{label} transport and exact model catalog are detected."
                            if models else
                            f"{label} transport is detected; no-prompt preflight resolves its effective model."
                        ),
                    }
                else:
                    availability = {
                        "state": "unavailable",
                        "code": "DENIED_PROVIDER_MODEL_CATALOG_UNAVAILABLE",
                        "message": f"{label} is detected, but no attributable model catalog is available.",
                    }
            shared_claude_capture = provider_id == "claude" and claude_hook_capture
            shared_codex_capture = provider_id == "codex" and codex_hook_capture
            if shared_codex_capture:
                observation = {
                    "state": "partial",
                    "code": "CODEX_HOOK_CAPTURE_PARTIAL_TRUST_NOT_ATTESTED",
                    "message": (
                        "Project Codex lifecycle hooks are configured, but /hooks trust and execution are not attested. "
                        "Captured payloads are partial and cannot identify CLI versus IDE or recover transient UI/reasoning."
                    ),
                }
            elif shared_claude_capture:
                observation = {
                    "state": "partial",
                    "code": "CLAUDE_HOOK_CAPTURE_PARTIAL_SHARED_UNATTRIBUTED",
                    "message": (
                        "Shared Claude lifecycle hooks are configured with explicit gaps. Captures cannot identify CLI versus "
                        "Extension or recover transient or hidden reasoning between delivered hook events."
                    ),
                }
            else:
                observation = {
                    "state": "unavailable",
                    "code": "DENIED_OBSERVE_CAPTURE_UNAVAILABLE",
                    "message": f"{label} has no independent provider-UI capture channel.",
                }
            targets.append({
                "id": target_id, "label": label, "engine_id": engine_id,
                "provider_id": provider_id, "transport_id": transport_id,
                "detected": registered,
                "provider_default_preflight": provider_default_preflight,
                "availability": availability, "observation": observation,
                "drivable": bool(registered and (models or provider_default_preflight)),
                **({
                    "_command_sha256": self._provider_target_command_sha256(exact_command),
                } if exact_command is not None else {}),
                "models": models,
                "auth_modes": list(source.get("auth_modes") or engine.get("auth_modes") or []),
                "permission_modes": list(
                    source.get("permission_modes") or engine.get("permission_modes") or []
                ),
                "default_model": (
                    source.get("default_model")
                    if registered and isinstance(source.get("default_model"), str) and any(
                        model.get("id") == source.get("default_model") for model in models
                    ) else None
                ),
            })
        return targets

    @staticmethod
    def _provider_target_command_sha256(command: list[str]) -> str:
        """Match the adapter probe's exact command identity without exposing paths."""

        return hashlib.sha256(b"\0".join(value.encode("utf-8") for value in command)).hexdigest()

    @staticmethod
    def _codex_cli_executable() -> Path | None:
        """Resolve a directly spawnable Codex CLI binary without executing or parsing a Windows shim."""

        raw = shutil.which("codex")
        if raw is None:
            return None
        try:
            launcher = Path(raw).resolve(strict=True)
            if not launcher.is_file():
                return None
            if os.name != "nt" or launcher.suffix.casefold() == ".exe":
                return launcher
            architecture = {
                "amd64": ("win32-x64", "x64", "x86_64-pc-windows-msvc"),
                "x86_64": ("win32-x64", "x64", "x86_64-pc-windows-msvc"),
                "arm64": ("win32-arm64", "arm64", "aarch64-pc-windows-msvc"),
                "aarch64": ("win32-arm64", "arm64", "aarch64-pc-windows-msvc"),
            }.get(platform.machine().casefold())
            if architecture is None:
                return None
            package_suffix, cpu, triple = architecture
            package_root = launcher.parent / "node_modules" / "@openai" / "codex"
            package_json = package_root / "package.json"
            native_root = package_root / "node_modules" / "@openai" / f"codex-{package_suffix}"
            native_json = native_root / "package.json"
            for path in (package_root, native_root):
                if path.is_symlink() or not path.is_dir():
                    return None
            physical_package = package_root.resolve(strict=True)
            physical_native = native_root.resolve(strict=True)
            for path, root in ((package_json, physical_package), (native_json, physical_native)):
                if path.is_symlink() or not path.is_file() \
                        or path.stat().st_size > _EXTENSION_PACKAGE_MAX_BYTES \
                        or path.resolve(strict=True).parent != root:
                    return None
            package = json.loads(package_json.read_text(encoding="utf-8"))
            native = json.loads(native_json.read_text(encoding="utf-8"))
            if not isinstance(package, Mapping) or not isinstance(native, Mapping):
                return None
            version = package.get("version")
            dependency = (
                package.get("optionalDependencies", {}).get(f"@openai/codex-{package_suffix}")
                if isinstance(package.get("optionalDependencies"), Mapping) else None
            )
            if package.get("name") != "@openai/codex" or not isinstance(version, str) or not version \
                    or dependency != f"npm:@openai/codex@{version}-{package_suffix}" \
                    or native.get("name") != "@openai/codex" \
                    or native.get("version") != f"{version}-{package_suffix}" \
                    or native.get("os") != ["win32"] or native.get("cpu") != [cpu]:
                return None
            executable = native_root / "vendor" / triple / "codex" / "codex.exe"
            if executable.is_symlink() or not executable.is_file():
                return None
            physical_executable = executable.resolve(strict=True)
            physical_executable.relative_to(physical_native)
            return physical_executable
        except (OSError, ValueError, json.JSONDecodeError):
            return None

