"""SupervisorCapabilityRefreshPart implementation fragment."""

from __future__ import annotations

from ..supervisor_core import (
    MODEL_CATALOG_TTL_SECONDS,
    Mapping,
    _CAPABILITY_DISCOVERY_FAILED,
    _CAPABILITY_DISCOVERY_PENDING,
    _CAPABILITY_PROBE_JOIN_SECONDS,
    _CAPABILITY_PROBE_PASS_BUDGET_SECONDS,
    _CLAUDE_DEFAULT_MAX_TURNS,
    _CLAUDE_MAX_TURNS_CEILING,
    _LOCAL_SELF_HEAL_REPROBE_SECONDS,
    _public_value,
    json,
    threading,
    time,
)


class SupervisorCapabilityRefreshPart:
    def _refresh_capabilities(self, *, wait: bool = False, force: bool = False) -> None:
        """ARC-040 background revalidation: run one coalesced probe pass on a LEADER THREAD and return
        immediately so refresh:true NEVER gates composer readiness. The pass probes engines concurrently,
        respects the catalog TTL (a snapshot fresher than MODEL_CATALOG_TTL_SECONDS short-circuits the
        re-probe), diffs new vs the served cache per engine, and publishes only the changed engines.

        ``force=True`` (fix glue-shutdown / PART A #1) bypasses the TTL fresh-gate for this pass -- an explicit
        user-driven discovery re-probes even a snapshot fresher than the TTL (it may have been recorded while a
        local runtime was down). Automatic paths (progressive one-shot, poll self-heal) pass force=False.
        A forced request that coalesces into an in-flight UNFORCED pass carries its force bit across the
        leader latch (fix F3 #2): exactly one forced re-probe re-arms when that pass releases, so the force
        semantics hold in all orderings.

        ``wait=True`` blocks until the in-flight pass finishes (used by internal callers/tests that need
        the completed catalog); production session/capabilities callers pass wait=False."""
        if self._stop.is_set():
            return
        with self._capabilities_refresh_lock:
            refresh_event = self._capabilities_refresh_event
            leader = refresh_event is None
            if leader:
                refresh_event = threading.Event()
                self._capabilities_refresh_event = refresh_event
                self._capabilities_refresh_force = force
            elif force and not self._capabilities_refresh_force:
                # fix F3 #2: a forced request coalescing into an in-flight UNFORCED pass must not lose its
                # force bit. Record it; the leader re-arms exactly one forced pass when this one releases.
                self._capabilities_refresh_force_pending = True
        assert refresh_event is not None
        if not leader:
            if wait:
                refresh_event.wait()
            return
        # TTL short-circuit: a snapshot fresher than the catalog TTL needs no re-probe. Release the
        # leader slot and return the served snapshot instantly. force bypasses this gate (PART A #1).
        observed_at = time.monotonic()
        fresh = not force and self._capabilities is not None and self._capabilities_built_at > 0.0 and (
            observed_at - self._capabilities_built_at < MODEL_CATALOG_TTL_SECONDS
        )
        if fresh:
            with self._capabilities_refresh_lock:
                if self._capabilities_refresh_event is refresh_event:
                    self._capabilities_refresh_event = None
                self._capabilities_refresh_force = False
                carry_force = self._capabilities_refresh_force_pending
                self._capabilities_refresh_force_pending = False
            refresh_event.set()
            if carry_force:
                # A forced request coalesced during the fresh-gate window: force bypasses the TTL in ALL
                # orderings (fix F3 #3), so re-enter as a forced leader instead of dropping the bit.
                self._refresh_capabilities(wait=wait, force=True)
            return
        worker = threading.Thread(
            target=self._run_capability_refresh_pass,
            args=(refresh_event, force),
            name="capability-refresh",
            daemon=True,
        )
        worker.start()
        if wait:
            refresh_event.wait()

    def _run_capability_refresh_pass(
        self,
        refresh_event: threading.Event,
        refresh_provider_targets: bool = False,
    ) -> None:
        """Leader-thread body: probe concurrently, publish each engine as its probe completes (fix F3 #1),
        then reconcile placeholders for still-running probes at pass end. A probe that outlives its join
        cap merges LATE through the same per-engine publish path instead of being discarded."""
        completion_started: float | None = None
        if refresh_provider_targets:
            threading.Thread(
                target=self._refresh_provider_target_capabilities,
                name="cap-probe-codex-targets",
                daemon=True,
            ).start()
        try:
            try:
                catalog = self._build_capabilities(refresh_claude_catalog=True)
            except Exception:  # noqa: BLE001 -- retain the prior fail-closed catalog on unexpected failure
                completion_started = self._stage_start("capability-refresh", "completion")
                self._stage_finish(
                    "capability-refresh", "completion", completion_started, _CAPABILITY_DISCOVERY_FAILED,
                )
                return
            completion_started = self._stage_start("capability-refresh", "completion")
            outcome = "CAPABILITY_DISCOVERY_CANCELED" if self._stop.is_set() else "OK"
            if not self._stop.is_set():
                diff_started = self._stage_start("capability-refresh", "diff")
                with self._capabilities_lock:
                    # An engine that PUBLISHED during this pass (its probe completed -- possibly between
                    # its join timeout and this merge, e.g. while the target lane was still joining) keeps
                    # its served descriptor; only a genuinely still-running probe's engine falls back to
                    # the composed pending placeholder. This closes the demote race a per-engine publish
                    # otherwise opens.
                    pass_seq = self._capability_publish_seq
                    served_by_id = {
                        descriptor.get("id"): descriptor
                        for descriptor in (self._capabilities or [])
                        if isinstance(descriptor.get("id"), str)
                    }
                    final: list[dict[str, Any]] = []
                    for item in catalog:
                        engine_id = item.get("id")
                        published = (
                            isinstance(engine_id, str)
                            and self._capability_engine_publish_seq.get(engine_id) == pass_seq
                            and engine_id in served_by_id
                        )
                        final.append(served_by_id[engine_id] if published else item)
                    merged, changed = self._merge_capability_diff(self._capabilities, final)
                    self._capabilities = merged
                    self._capabilities_built_at = time.monotonic()
                self._stage_finish(
                    "capability-refresh", "diff", diff_started,
                    ("CAPABILITY_DIFF_" + "_".join(sorted(changed)).upper()) if changed else "CAPABILITY_DIFF_NONE",
                )
            self._stage_finish("capability-refresh", "completion", completion_started, outcome)
        finally:
            with self._capabilities_refresh_lock:
                if self._capabilities_refresh_event is refresh_event:
                    self._capabilities_refresh_event = None
                self._capabilities_refresh_force = False
                carry_force = self._capabilities_refresh_force_pending
                self._capabilities_refresh_force_pending = False
                refresh_event.set()
            if carry_force and not self._stop.is_set():
                # fix F3 #2: honor the forced request that coalesced into this unforced pass with exactly
                # one forced re-probe (force bypasses the TTL fresh-gate this pass just stamped).
                self._refresh_capabilities(force=True)

    @classmethod
    def _merge_capability_diff(
        cls,
        served: list[dict[str, Any]] | None,
        probed: list[dict[str, Any]],
    ) -> tuple[list[dict[str, Any]], set[str]]:
        """Per-engine diff (ARC-040): keep the served descriptor when the probe result is unchanged
        (comparing the public value, ignoring the volatile probed_at stamp), else adopt the fresh one.
        Returns (merged catalog in probe order, set of engine ids whose public value changed)."""
        prior = {
            descriptor.get("id"): descriptor
            for descriptor in (served or [])
            if isinstance(descriptor.get("id"), str)
        }
        merged: list[dict[str, Any]] = []
        changed: set[str] = set()
        for descriptor in probed:
            engine_id = descriptor.get("id")
            previous = prior.get(engine_id)
            if previous is None:
                merged.append(descriptor)
                if isinstance(engine_id, str):
                    changed.add(engine_id)
                continue
            if cls._capability_public_signature(previous) == cls._capability_public_signature(descriptor):
                merged.append(previous)
            else:
                merged.append(descriptor)
                if isinstance(engine_id, str):
                    changed.add(engine_id)
        return merged, changed

    @classmethod
    def _capability_public_signature(cls, descriptor: Mapping[str, Any]) -> str:
        """Stable signature of a descriptor's public value, excluding the volatile probed_at stamp."""
        public = {
            key: value
            for key, value in cls._public_capability_value(descriptor).items()
            if key != "probed_at"
        }
        return json.dumps(public, ensure_ascii=False, sort_keys=True, separators=(",", ":"))

    def _local_self_heal_reprobe_due(self, observed_at: float) -> bool:
        """True at most once per rate window (fix glue-shutdown / PART A #2): the widened refresh:false
        self-heal that re-probes a persisted-UNAVAILABLE local descriptor. Stamps the ceiling on a granted
        turn so an idle poll re-probes a down endpoint no more than once per _LOCAL_SELF_HEAL_REPROBE_SECONDS."""
        with self._local_self_heal_reprobe_lock:
            if self._local_self_heal_reprobe_at > 0.0 and (
                observed_at - self._local_self_heal_reprobe_at < _LOCAL_SELF_HEAL_REPROBE_SECONDS
            ):
                return False
            self._local_self_heal_reprobe_at = observed_at
            return True

    def _refresh_local_capability(self) -> None:
        """Coalesce the first local-only discovery and replace no cached vendor descriptor."""

        if self._stop.is_set():
            return
        with self._local_capabilities_refresh_lock:
            refresh_event = self._local_capabilities_refresh_event
            leader = refresh_event is None
            if leader:
                refresh_event = threading.Event()
                self._local_capabilities_refresh_event = refresh_event
        assert refresh_event is not None
        if not leader:
            refresh_event.wait()
            return
        try:
            try:
                local = self._discover_local_capability("local-capability-refresh")
            except Exception:  # noqa: BLE001 -- retain the placeholder on an unexpected aggregate failure
                return
            if self._stop.is_set():
                return
            local = self._materialize_capabilities([local])[0]
            with self._capabilities_lock:
                current = list(self._capabilities or [])
                vendors = {
                    descriptor.get("id"): descriptor
                    for descriptor in current
                    if descriptor.get("id") in ("codex", "claude")
                }
                self._capabilities = [
                    local,
                    vendors.get("codex") or self._vendor_pending_capability("codex"),
                    vendors.get("claude") or self._vendor_pending_capability("claude"),
                ]
                self._capabilities_built_at = time.monotonic()
        finally:
            with self._local_capabilities_refresh_lock:
                if self._local_capabilities_refresh_event is refresh_event:
                    self._local_capabilities_refresh_event = None
                refresh_event.set()

    @staticmethod
    def _capability_outcome(descriptor: Mapping[str, Any]) -> str:
        availability = descriptor.get("availability")
        code = availability.get("code") if isinstance(availability, Mapping) else None
        if isinstance(code, str) and code:
            return code
        return "OK" if descriptor.get("drivable") is True else "DENIED_ENGINE_UNAVAILABLE"

    def _discover_local_capability(self, scope: str) -> dict[str, Any]:
        started = self._stage_start(scope, "local")
        try:
            descriptor = self._local_llm_capability()
        except BaseException:
            self._stage_finish(scope, "local", started, "ERROR_LOCAL_CAPABILITY")
            raise
        self._stage_finish(scope, "local", started, self._capability_outcome(descriptor))
        return descriptor

    def _discover_vendor_capability(
        self,
        engine: str,
        discover: Callable[[], dict[str, Any]],
    ) -> dict[str, Any]:
        started = self._stage_start("capability-refresh", engine)
        try:
            descriptor = discover()
        except Exception:  # noqa: BLE001 -- one failed provider must not suppress the other descriptor
            descriptor = self._vendor_failure_capability(engine)
        self._stage_finish(
            "capability-refresh", engine, started, self._capability_outcome(descriptor),
        )
        return descriptor

    @staticmethod
    def _vendor_pending_capability(engine: str) -> dict[str, Any]:
        common = {
            "id": engine,
            "label": "Codex" if engine == "codex" else "Claude",
            "drivable": False,
            "availability": {
                "state": "discovering",
                "code": _CAPABILITY_DISCOVERY_PENDING,
                "message": "Capability discovery is pending; run Refresh capabilities after the daemon connects.",
            },
            "models": [],
            "default_model": None,
            "default_reasoning_effort": None,
            "warnings": [],
        }
        if engine == "codex":
            return {**common, "auth_modes": ["subscription", "api-key"], "permission_modes": []}
        return {
            **common,
            "auth_modes": ["subscription"],
            "permission_modes": ["plan", "ask", "agent", "full"],
            "runtime": {"kind": "claude-agent-sdk", "version": None, "status": "unavailable"},
            "max_turns": {"min": 1, "default": _CLAUDE_DEFAULT_MAX_TURNS, "max": _CLAUDE_MAX_TURNS_CEILING},
        }

    @classmethod
    def _vendor_failure_capability(cls, engine: str) -> dict[str, Any]:
        descriptor = cls._vendor_pending_capability(engine)
        descriptor["availability"] = {
            "state": "unavailable",
            "code": "DENIED_ENGINE_UNAVAILABLE" if engine == "codex" else "DENIED_SDK_UNAVAILABLE",
            "message": f"{descriptor['label']} capability discovery failed; inspect the daemon stage log and retry Refresh capabilities.",
        }
        return descriptor

    def _build_startup_capabilities(self) -> list[dict[str, Any]]:
        """Publish bounded local truth plus inert vendor placeholders without starting vendor processes."""
        started = self._stage_start("daemon-start", "local")
        local = self._local_llm_startup_capability()
        self._stage_finish("daemon-start", "local", started, self._capability_outcome(local))
        pending: list[dict[str, Any]] = []
        for engine in ("codex", "claude"):
            started = self._stage_start("daemon-start", engine)
            descriptor = self._vendor_pending_capability(engine)
            pending.append(descriptor)
            self._stage_finish("daemon-start", engine, started, _CAPABILITY_DISCOVERY_PENDING)
        return self._materialize_capabilities([local, *pending])

    def _build_capabilities(self, *, refresh_claude_catalog: bool = False) -> list[dict[str, Any]]:
        """Discover every engine CONCURRENTLY without holding the cache lock; isolate vendor failures.

        ARC-040 / fix F3 #1: the three engines probe on separate threads, and EACH probe publishes its
        materialized descriptor into the served catalog the moment it completes (persist -> merge under
        the cache lock -> per-engine completion emission), so the local catalog publishes in ~2s instead
        of waiting for the slowest join slice. Each join stays bounded per-thread within the overall pass
        budget; an engine still probing at pass end falls back to its pending/startup placeholder, and the
        outlived probe MERGES LATE through the same publish path instead of being discarded -- a real
        result or an explicit demotion, never an invented entry.
        ARC-039/change 4: the Claude forced catalog refresh is CUT when the persisted snapshot's
        endpoint_config_hash (the provider fingerprint) is unchanged -- the six feature probes and full
        catalog re-list run only on a full pass (endpoint changed, or the caller explicitly refreshed)."""
        claude_refresh = refresh_claude_catalog and self._claude_endpoint_changed()

        results: dict[str, dict[str, Any]] = {}
        # fix F3 #4: every pass probes local endpoints fresh (a forced re-discover after a runtime start
        # must never be answered from a previous pass's dead-endpoint memo), then reuses its own outcomes.
        with self._local_catalog_probe_lock:
            self._local_catalog_probe_memo.clear()
        with self._capabilities_lock:
            self._capability_publish_seq += 1
            pass_seq = self._capability_publish_seq

        def probe_local() -> None:
            self._publish_engine_capability(
                "local_llm", self._discover_local_capability("capability-refresh"), results, pass_seq,
            )

        def probe_codex() -> None:
            self._publish_engine_capability(
                "codex", self._discover_vendor_capability("codex", self._codex_capability), results, pass_seq,
            )

        def probe_claude() -> None:
            self._publish_engine_capability(
                "claude",
                self._discover_vendor_capability(
                    "claude", lambda: self._claude_capability(refresh_catalog=claude_refresh),
                ),
                results,
                pass_seq,
            )

        # fix glue-shutdown / PART B #1+#2: probe threads are DAEMON so an abandoned probe can never keep the
        # interpreter alive, and a Stop observed between engines abandons the un-started probes. Each join is
        # bounded per-thread within an overall pass budget; an abandoned probe's engine keeps its prior/pending
        # descriptor (a missing result never crashes -- the fallback fills it in) until its late merge lands.
        specs = (
            ("local_llm", probe_local, "cap-probe-local"),
            ("codex", probe_codex, "cap-probe-codex"),
            ("claude", probe_claude, "cap-probe-claude"),
        )
        threads: list[threading.Thread] = []
        for _engine, target, name in specs:
            if self._stop.is_set():
                break  # a Stop mid-pass abandons the remaining un-started probes and returns immediately
            thread = threading.Thread(target=target, name=name, daemon=True)
            thread.start()
            threads.append(thread)
        pass_deadline = time.monotonic() + _CAPABILITY_PROBE_PASS_BUDGET_SECONDS
        for thread in threads:
            remaining = min(
                _public_value("_CAPABILITY_PROBE_JOIN_SECONDS", _CAPABILITY_PROBE_JOIN_SECONDS),
                pass_deadline - time.monotonic(),
            )
            if self._stop.is_set() or remaining <= 0.0:
                break  # Stop or pass budget exhausted: abandon the join; the daemon probe never blocks teardown
            thread.join(remaining)
        # Completed probes were already materialized (and persisted) by their per-engine publish; only the
        # placeholders for engines still probing need materialization here. Pending placeholders are never
        # persisted (ARC-039), so a still-running probe leaves no dishonest snapshot row.
        fallbacks: list[dict[str, Any]] = []
        if results.get("local_llm") is None:
            fallbacks.append(self._local_llm_startup_capability())
        for engine in ("codex", "claude"):
            if results.get(engine) is None:
                fallbacks.append(self._vendor_pending_capability(engine))
        if fallbacks:
            self._materialize_capabilities(fallbacks)
        by_id = {descriptor["id"]: descriptor for descriptor in fallbacks}
        return [
            results.get("local_llm") or by_id["local_llm"],
            results.get("codex") or by_id["codex"],
            results.get("claude") or by_id["claude"],
        ]

