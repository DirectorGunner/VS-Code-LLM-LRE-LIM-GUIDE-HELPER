"""SupervisorLocalPlatformProbePart implementation fragment."""

from __future__ import annotations

from typing import Any, Callable, TYPE_CHECKING

from kaizen_components.json_text import json_text
from ..supervisor_core import (
    Mapping,
    _LOCAL_CATALOG_MAX_BYTES,
    _LOCAL_CATALOG_MAX_MODELS,
    _LOCAL_CATALOG_TIMEOUT,
    _LOCAL_MODEL_CAPABILITIES,
    _LOCAL_MODEL_DETAIL_MAX_BYTES,
    _LOCAL_MODEL_DETAIL_WORKERS,
    _LOCAL_MODEL_ID_MAX_BYTES,
    _LOCAL_MODEL_ID_MAX_UTF16_UNITS,
    _LocalPlatformBinding,
    deque,
    hashlib,
    json,
    os,
    threading,
    time,
)

if TYPE_CHECKING:
    from kaizen_components.orchestration.supervisor_shared import SupervisorShared
else:
    SupervisorShared = object


class SupervisorLocalPlatformProbePart(SupervisorShared):
    @staticmethod
    def _llama_cpp_process_gate(binding: _LocalPlatformBinding):
        from ... import llama_cpp_availability
        from ..local_runtime_pointer import resolve_devroot

        if binding.platform_id != "openai_compatible":
            return None
        devroot = resolve_devroot()
        if devroot is None:
            raise llama_cpp_availability.RuntimeUnavailable("unknown", "DEVROOT is unavailable")
        return llama_cpp_availability.require_running(devroot, base_url=binding.base_url)

    @staticmethod
    def _local_platform_identity(platform_id: str) -> tuple[str, str]:
        if platform_id == "ollama":
            return "Ollama", "ollama"
        if platform_id == "openai_compatible":
            return "llama.cpp", "openai_compatible"
        raise ValueError("unknown local platform")

    def _local_platform_binding(
        self,
        platform_id: str,
        *,
        managed_only: bool = False,
    ) -> _LocalPlatformBinding | None:
        """Resolve one platform's endpoint and freeze its credential-free identity.

        Resolution order (EXT-302): explicit daemon-owned environment override -> validated
        DEVROOT-local active pointer written by Fleet & Engines. No unmanaged platform default exists.
        Activation authority is the DEVROOT pointer file, never Turso state; an invalid pointer is
        logged and treated as absent so discovery fails closed to the next tier.
        """

        from ...backends import canonical_local_text_base_url
        from ..local_runtime_pointer import read_active_pointer

        if platform_id == "ollama":
            raw_base = os.environ.get("KAIZEN_LLM_BASE_URL")
            env_var = "KAIZEN_LLM_BASE_URL"
            api_key = os.environ.get("KAIZEN_LLM_API_KEY") or None
            if not managed_only and isinstance(raw_base, str) and raw_base.strip():
                base_url = raw_base
                managed = False
            else:
                pointer = read_active_pointer("ollama", on_issue=self.log)
                if pointer is None:
                    return None
                base_url = pointer.base_url
                managed = True
        elif platform_id == "openai_compatible":
            raw_base = os.environ.get("KAIZEN_OPENAI_COMPAT_BASE_URL")
            env_var = "KAIZEN_OPENAI_COMPAT_BASE_URL"
            api_key = os.environ.get("KAIZEN_OPENAI_COMPAT_API_KEY") or None
            if not managed_only and isinstance(raw_base, str) and raw_base.strip():
                base_url = raw_base
                managed = False
            else:
                pointer = read_active_pointer("openai_compatible", on_issue=self.log)
                if pointer is None:
                    return None
                base_url = pointer.base_url
                managed = True
        else:
            return None
        canonical = canonical_local_text_base_url(platform_id, base_url, env_var)
        _label, protocol = self._local_platform_identity(platform_id)
        identity = json.dumps(
            {"base_url": canonical, "platform_id": platform_id, "protocol": protocol},
            ensure_ascii=True,
            separators=(",", ":"),
            sort_keys=True,
        ).encode("utf-8")
        return _LocalPlatformBinding(
            platform_id=platform_id,
            protocol=protocol,
            base_url=canonical,
            api_key=api_key,
            endpoint_config_hash=hashlib.sha256(identity).hexdigest(),
            managed=managed,
        )

    @staticmethod
    def _local_catalog_redirect_validator(base_url: str) -> Callable[[str], None]:
        """Return a same-origin redirect gate so catalog credentials cannot escape the accepted endpoint."""

        import urllib.parse

        accepted = urllib.parse.urlsplit(base_url)

        def origin(parsed: Any) -> tuple[str, str, int]:
            if parsed.scheme not in ("http", "https") or not parsed.hostname or "@" in parsed.netloc:
                raise ValueError("invalid catalog redirect")
            port = parsed.port or (443 if parsed.scheme == "https" else 80)
            return parsed.scheme, parsed.hostname.lower(), port

        accepted_origin = origin(accepted)

        def validate(target: str) -> None:
            if origin(urllib.parse.urlsplit(target)) != accepted_origin:
                raise ValueError("cross-origin catalog redirect denied")

        return validate

    @staticmethod
    def _probe_ollama_model_capabilities(
        opener: Callable[..., Any],
        base_url: str,
        model_ids: list[str],
        deadline: float,
    ) -> dict[str, tuple[str, ...]]:
        """Best-effort bounded /api/show fan-out; every absent/invalid result leaves all flags dark."""

        import urllib.request

        pending = deque(model_ids)
        lock = threading.Lock()
        results: dict[str, tuple[str, ...]] = {}
        show_url = f"{base_url.removesuffix('/v1')}/api/show"

        def worker() -> None:
            while True:
                with lock:
                    if not pending or time.monotonic() >= deadline:
                        return
                    model_id = pending.popleft()
                remaining = deadline - time.monotonic()
                if remaining <= 0.05:
                    return
                request = urllib.request.Request(
                    show_url,
                    data=json_text({"model": model_id}, separators=(",", ":")).encode("utf-8"),
                    headers={"Accept": "application/json", "Content-Type": "application/json"},
                    method="POST",
                )
                try:
                    with opener(request, timeout=min(0.5, remaining)) as response:
                        raw = response.read(_LOCAL_MODEL_DETAIL_MAX_BYTES + 1)
                    if len(raw) > _LOCAL_MODEL_DETAIL_MAX_BYTES:
                        continue
                    payload = json.loads(raw.decode("utf-8", "strict"))
                    raw_capabilities = payload.get("capabilities") if isinstance(payload, Mapping) else None
                    if not isinstance(raw_capabilities, list) or len(raw_capabilities) > 16 \
                            or any(not isinstance(item, str) for item in raw_capabilities) \
                            or len(set(raw_capabilities)) != len(raw_capabilities):
                        continue
                    capabilities = tuple(
                        name for name in _LOCAL_MODEL_CAPABILITIES if name in raw_capabilities
                    )
                    with lock:
                        results[model_id] = capabilities
                except Exception:
                    continue

        workers = [
            threading.Thread(
                target=worker,
                name=f"ollama-model-details-{index}",
                daemon=True,
            )
            for index in range(min(_LOCAL_MODEL_DETAIL_WORKERS, len(model_ids)))
        ]
        for thread in workers:
            thread.start()
        for thread in workers:
            thread.join(max(0.0, deadline - time.monotonic()))
        return dict(results)

    def _probe_local_platform_models_once(self, binding: _LocalPlatformBinding) -> list[dict[str, Any]]:
        """Fetch and strictly parse one platform catalog without retries or partial acceptance."""

        import unicodedata
        import urllib.parse
        import urllib.request
        from ... import llama_cpp_availability

        available = self._llama_cpp_process_gate(binding)
        detail_deadline = time.monotonic() + (_LOCAL_CATALOG_TIMEOUT * 0.9)
        if binding.platform_id == "ollama":
            url = f"{binding.base_url.removesuffix('/v1')}/api/tags"
        else:
            assert available is not None  # every platform but Ollama passed the llama.cpp gate
            url = f"{available.request_base_url}/models"
        headers: dict[str, str] = {"Accept": "application/json"}
        if binding.platform_id == "openai_compatible" and binding.api_key:
            headers["Authorization"] = f"Bearer {binding.api_key}"
        request = urllib.request.Request(url, headers=headers)
        redirect_validator = self._local_catalog_redirect_validator(binding.base_url)

        class _ValidatingRedirectHandler(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, req, fp, code, msg, headers, newurl):
                if available is not None:
                    raise ValueError("the verified runtime endpoint must not redirect")
                target = urllib.parse.urljoin(req.full_url, newurl)
                redirect_validator(target)
                return super().redirect_request(req, fp, code, msg, headers, target)

        handlers: list[urllib.request.BaseHandler] = [_ValidatingRedirectHandler()]
        if available is not None:
            handlers.insert(0, urllib.request.ProxyHandler({}))
        opener = urllib.request.build_opener(*handlers).open
        with opener(request, timeout=_LOCAL_CATALOG_TIMEOUT) as response:
            raw = response.read(_LOCAL_CATALOG_MAX_BYTES + 1)
        if available is not None:
            llama_cpp_availability.verify(available)
        if len(raw) > _LOCAL_CATALOG_MAX_BYTES:
            raise ValueError("catalog response exceeds byte limit")
        data = json.loads(raw.decode("utf-8", "strict"))
        if not isinstance(data, Mapping):
            raise ValueError("catalog response must be an object")
        entries = data.get("models") if binding.platform_id == "ollama" else data.get("data")
        if not isinstance(entries, list) or len(entries) > _LOCAL_CATALOG_MAX_MODELS:
            raise ValueError("catalog model list is malformed or oversized")
        models: list[dict[str, Any]] = []
        seen: set[str] = set()
        for entry in entries:
            if not isinstance(entry, Mapping):
                raise ValueError("catalog model entry must be an object")
            model_id = (entry.get("name") or entry.get("model")) \
                if binding.platform_id == "ollama" else entry.get("id")
            if not isinstance(model_id, str) or not model_id or model_id != model_id.strip() \
                    or len(model_id.encode("utf-8")) > _LOCAL_MODEL_ID_MAX_BYTES \
                    or len(model_id.encode("utf-16-le")) // 2 > _LOCAL_MODEL_ID_MAX_UTF16_UNITS \
                    or any(unicodedata.category(character) == "Cc" for character in model_id) \
                    or model_id in seen:
                raise ValueError("catalog model id is invalid or duplicated")
            seen.add(model_id)
            models.append({
                "id": model_id,
                "label": model_id,
                "reasoning_efforts": [],
                "default_effort": None,
                "capabilities": ["completion"] if binding.platform_id != "ollama" else [],
            })
        if binding.platform_id == "ollama" and models:
            capability_map = self._probe_ollama_model_capabilities(
                opener,
                binding.base_url,
                [str(model["id"]) for model in models],
                detail_deadline,
            )
            for model in models:
                capabilities = list(capability_map.get(str(model["id"]), ()))
                model["capabilities"] = capabilities
                if "thinking" in capabilities:
                    model["reasoning_efforts"] = ["none", "low", "medium", "high"]
        return models

    def _probe_local_platform_models(self, binding: _LocalPlatformBinding) -> list[dict[str, Any]]:
        """Single-flight + short-memo front for the bounded catalog probe.

        One pass's lanes (the engine probe and the forced provider-target probe) hit the same endpoint
        identity; a dead endpoint must cost ONE bounded timeout per pass, not two. Concurrent callers
        coalesce on the in-flight probe, and a completed outcome (models OR failure) is reused ONLY while
        the pass that recorded it is still in flight, any probe outside a pass (refresh:false self-heal,
        pre-boot serial build, a later forced re-discover) always probes fresh, so a runtime coming up is
        observed within one poll and a forced pass is never answered from a stale memo."""
        available = self._llama_cpp_process_gate(binding)
        key = binding.endpoint_config_hash
        if available is not None:
            key += f":{available.selection.fingerprint}:{available.process.pid}:{available.process.born}"

        def memoized_outcome() -> list[dict[str, Any]] | None:
            with self._local_catalog_probe_lock:
                entry = self._local_catalog_probe_memo.get(key)
                if entry is None:
                    return None
                entry_seq, outcome = entry
                if entry_seq != self._capability_publish_seq or self._capabilities_refresh_event is None:
                    return None
            if isinstance(outcome, BaseException):
                raise outcome
            return [dict(model) for model in outcome]

        memoized = memoized_outcome()
        if memoized is not None:
            return memoized
        with self._local_catalog_probe_lock:
            inflight = self._local_catalog_probe_inflight.get(key)
            leader = inflight is None
            if leader:
                inflight = threading.Event()
                self._local_catalog_probe_inflight[key] = inflight
        if not leader:
            inflight.wait(_LOCAL_CATALOG_TIMEOUT + 1.0)
            coalesced = memoized_outcome()
            if coalesced is not None:
                return coalesced
            # Degenerate: the in-flight probe landed no reusable outcome. Probe directly (bounded)
            # rather than wait again on a possibly leaked slot; skip memoization on this path.
            return self._probe_local_platform_models_bounded(binding)
        outcome: list[dict[str, Any]] | BaseException | None = None
        try:
            models = self._probe_local_platform_models_bounded(binding)
            outcome = models
        except Exception as error:  # noqa: BLE001 (the failure memoizes so the pass's second lane reuses it)
            outcome = error
            raise
        finally:
            with self._local_catalog_probe_lock:
                if outcome is not None:  # an interrupt that is not an Exception leaves nothing to reuse
                    self._local_catalog_probe_memo[key] = (self._capability_publish_seq, outcome)
                self._local_catalog_probe_inflight.pop(key, None)
            inflight.set()
        return models

    def _probe_local_platform_models_bounded(self, binding: _LocalPlatformBinding) -> list[dict[str, Any]]:
        """Apply a hard wall-clock bound around socket, DNS, redirect, and response parsing work."""

        result: dict[str, Any] = {}

        def probe() -> None:
            try:
                result["models"] = self._probe_local_platform_models_once(binding)
            except Exception as error:  # noqa: BLE001 (the caller maps every failure to a redacted descriptor)
                result["error"] = error

        worker = threading.Thread(
            target=probe,
            name=f"kaizen-{binding.platform_id}-catalog-probe",
            daemon=True,
        )
        worker.start()
        worker.join(_LOCAL_CATALOG_TIMEOUT)
        if worker.is_alive():
            raise TimeoutError("local platform catalog exceeded its wall-clock budget")
        error = result.get("error")
        if isinstance(error, Exception):
            raise error
        models = result.get("models")
        if not isinstance(models, list):
            raise ValueError("local platform catalog returned no model list")
        return models

    def _managed_ollama_model_descriptors(self) -> list[dict[str, Any]]:
        """Project exact stopped-runtime manifest identities without starting Ollama."""

        from ..local_runtime_pointer import read_managed_ollama_models

        return [{
            "id": model_id,
            "label": model_id,
            "reasoning_efforts": [],
            "default_effort": None,
            "capabilities": [],
        } for model_id in read_managed_ollama_models(on_issue=self.log)]
