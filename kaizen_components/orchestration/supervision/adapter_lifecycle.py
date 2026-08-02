"""SupervisorAdapterLifecyclePart implementation fragment."""

from __future__ import annotations

from ..supervisor_core import (
    DRIVEN_APPROVAL_TIMEOUT_DEFAULT,
    KaizenDenied,
    Mapping,
    _Namespace,
    _SessionPolicyGate,
    agent_runs,
    children,
    deque,
    json,
    normalize_engine,
    policy,
    secrets,
    shutil,
    time,
    validate_provider_event,
)

from .codex_attestation import (
    ATTEST_DEADLINE_SECONDS,
    ATTEST_HISTORY_LIMIT,
    ATTEST_MAX_TARGETS,
    ATTEST_PENDING_LIMIT,
    ATTEST_TIMEOUT,
    attestation_identity,
    attestation_write_roots,
    classify_attestation,
)


def attestation_targets(payload: Mapping[str, Any]) -> tuple[str, ...]:
    """Canonical targets of one hook payload, through the SAME extractor the pre-gate uses.

    One extractor across both planes is what makes "the post targets differ from the pre targets" mean
    a real difference rather than two parsers disagreeing. It lives here rather than beside the
    classifier because the M-CLAUDE ``hooked`` governor has a closed consumer lane that this module is
    already inside."""
    from .. import hooked

    return hooked.action_from_pretooluse(payload, engine="codex", epoch=0).canonical_targets()


class SupervisorAdapterLifecyclePart:
    def _build_driven_adapter(self, agent_run_id: str, adapter_kwargs: dict[str, Any],
                              snapshot: Any = None,
                              recorder_override: Callable[[dict[str, Any]], None] | None = None,
                              writer_claim_binding: WriterClaimBinding | None = None) -> Any:
        """Build the driven adapter with the recorder bridged to the T6 funnel. DEFAULT (no factory): a
        real LocalLLMAdapter over default_chat_provider() (lazy real Ollama) carrying the exact five-tool
        provider-neutral ToolGateway. The gateway decides from the PER-SESSION ``snapshot`` (H2.1), uses
        the daemon approval broker and mutation guard bound before ``open``, and owns process descendants
        through the current writer-aware spawner. Explicit test factories keep their injected ToolSpec
        registries unchanged.

        A test seam factory (_adapter_factory, mirroring _dispatch_runner) receives (agent_run_id, recorder,
        kwargs) and returns an adapter over a scripted provider -- the recorder MUST be the passed bridge so
        events still funnel to T6. The factory seam builds its OWN engine (snapshot is NOT threaded into
        it), so existing offline flows are unchanged."""
        from ..adapters import create_adapter

        engine_name = normalize_engine(str(adapter_kwargs.get("engine_name") or "local_llm"))
        recorder = recorder_override or self._make_recorder(agent_run_id)
        writer_lease = getattr(self, "_writer_lease", None)
        workspace_path_authority = getattr(writer_lease, "workspace_authority", None)
        vendor_runtime: Path | None = None
        if engine_name == "local_llm":
            constructor_kwargs = dict(adapter_kwargs)
            constructor_kwargs["workspace_root"] = self.workspace_root
            constructor_kwargs["workspace_path_authority"] = workspace_path_authority
        else:
            # model/max_turns/tools are LocalLLM constructor concepts. Vendor model/effort belong to
            # open(profile, snapshot), never constructor kwargs where they can silently diverge.
            constructor_kwargs = {
                "engine_name": engine_name,
                "approval_timeout": adapter_kwargs.get("approval_timeout", DRIVEN_APPROVAL_TIMEOUT_DEFAULT),
            }
            transport_id = adapter_kwargs.get("transport_id")
            direct_claude = engine_name == "claude" and transport_id in ("claude-vscode", "claude-cli")
            command = (
                self._codex_target_command(transport_id)
                if transport_id in ("codex-vscode", "codex-cli") else
                self._claude_target_command(transport_id)
                if transport_id in ("claude-vscode", "claude-cli") else None
            )
            if transport_id in ("codex-vscode", "codex-cli", "claude-vscode", "claude-cli"):
                expected_command_sha256 = adapter_kwargs.get("_command_sha256")
                if command is None:
                    raise RuntimeError("Selected provider transport is no longer available")
                if not isinstance(expected_command_sha256, str) or not secrets.compare_digest(
                    expected_command_sha256,
                    self._provider_target_command_sha256(command),
                ):
                    raise RuntimeError("Selected provider command changed after target validation")
                constructor_kwargs["cmd"] = command
            if direct_claude:
                constructor_kwargs["transport_id"] = transport_id
            if writer_claim_binding is not None:
                constructor_kwargs["spawner"] = self._writer_spawner(writer_claim_binding)
            vendor_runtime, vendor_env = self._new_vendor_runtime(engine_name)
            constructor_kwargs["env"] = vendor_env
            constructor_kwargs["workspace_root"] = self.workspace_root
            constructor_kwargs["runtime_root"] = self.repo_root
            if engine_name == "claude" and not direct_claude:
                provider_target = self._frozen_claude_provider_target()
                if provider_target is not None:
                    constructor_kwargs["worker_command"] = list(provider_target.command)
                # fix glue-shutdown / PART B #3: hand the adapter the daemon's stop predicate so its kill path
                # skips record-plane relaunch/turn settlement while the supervisor is tearing down.
                constructor_kwargs["stop_condition"] = self._stop.is_set
            if engine_name == "codex":
                constructor_kwargs["codex_home"] = vendor_env["CODEX_HOME"]
        if self._adapter_factory is not None:
            try:
                adapter = self._adapter_factory(agent_run_id, recorder, constructor_kwargs)
            except Exception:
                if vendor_runtime is not None:
                    shutil.rmtree(vendor_runtime)
                raise
            if vendor_runtime is not None:
                setattr(adapter, "_kaizen_vendor_runtime", str(vendor_runtime))
            return adapter
        recovery_callback_factory = self._writer_apply_recovery_factory(writer_claim_binding) \
        if writer_claim_binding is not None else None
        direct_claude = engine_name == "claude" \
            and constructor_kwargs.get("transport_id") in ("claude-vscode", "claude-cli")
        if engine_name == "claude" and not direct_claude:
            constructor_kwargs["apply_recovery_callback_factory"] = recovery_callback_factory
            constructor_kwargs["workspace_path_authority"] = workspace_path_authority
        if engine_name in ("codex", "claude"):
            try:
                if engine_name == "codex":
                    if not isinstance(snapshot, policy.PolicySnapshot):
                        raise ValueError("Codex adapter construction requires an immutable PolicySnapshot")
                    adapter = create_adapter(
                        "codex",
                        snapshot.build_engine(),
                        recorder=recorder,
                        logger=self.log,
                        **constructor_kwargs,
                    )
                elif direct_claude:
                    from ..adapters.claude_cli import ClaudeCliAdapter

                    adapter = ClaudeCliAdapter(
                        recorder=recorder,
                        logger=self.log,
                        **constructor_kwargs,
                    )
                else:
                    adapter = create_adapter(
                        "claude",
                        recorder=recorder,
                        logger=self.log,
                        **constructor_kwargs,
                    )
            except Exception:
                if vendor_runtime is not None:
                    shutil.rmtree(vendor_runtime)
                raise
            setattr(adapter, "_kaizen_vendor_runtime", str(vendor_runtime))
            return adapter
        if snapshot is not None:
            engine = policy.PolicyEngine.from_snapshot(snapshot)
        else:
            engine = self.policy or policy.build_engine_from_db()
        tool_spawner = self._writer_spawner(writer_claim_binding) \
            if writer_claim_binding is not None else children.spawn_owned
        return create_adapter(
            "local_llm",
            engine,
            recorder=recorder,
            logger=self.log,
            tool_spawner=tool_spawner,
            apply_recovery_callback_factory=recovery_callback_factory,
            **constructor_kwargs,
        )

    def _make_recorder(self, agent_run_id: str) -> Callable[[dict[str, Any]], None]:
        """A recorder sink that bridges the adapter's normalized events to the T6 funnel (supervisor.py
        funnel_event). The recorder payload becomes the T6 body (body=json.dumps(payload)) so the full
        event detail is preserved on the run's authoritative stream and replays to the webview."""
        from ...schemas.registry import AGENT_EVENT_KIND_MARKERS

        def sink(event: dict[str, Any]) -> None:
            event = dict(event)
            provider_capture = event.pop("provider_capture", None)
            if provider_capture is not None:
                self._record_driven_provider_capture(agent_run_id, provider_capture)
            # The adapter vocabulary is wider than the T6 (kind x marker) matrix (session open, turn
            # close_canceled): those are not stream events -- skip quietly instead of funnel-denying.
            if event.get("marker") not in AGENT_EVENT_KIND_MARKERS.get(str(event.get("event_kind")), ()):
                return
            payload = event.get("payload") or {}
            persistence_required = event.get("persistence_required") is True
            try:
                self.funnel_event(
                    agent_run_id,
                    event["event_kind"],
                    event["marker"],
                    summary=event.get("summary", ""),
                    correlation_id=event.get("correlation_id"),
                    code=event.get("code"),
                    body=json.dumps(payload, ensure_ascii=False, separators=(",", ":")) if payload else "",
                )
            except Exception as error:  # noqa: BLE001 -- critical apply evidence must fail closed
                self.log(f"driven recorder funnel failed ({agent_run_id}): {error}")
                if persistence_required:
                    self._writer_lease.require_recovery("critical apply evidence could not be persisted")
                    raise

        return sink

    def _record_driven_provider_capture(self, agent_run_id: str, value: Any) -> dict[str, Any]:
        """Commit one adapter-supplied exact provider occurrence before its normalized T6 projection."""

        if not isinstance(value, Mapping):
            raise KaizenDenied(
                "DENIED_PROVIDER_EVENT_INVALID",
                {
                    "field": "provider_capture",
                    "required_action": "provider_capture must be one flat provider-event-v1 mapping with payload bytes",
                },
                exit_code=2,
            )
        event_value = dict(value)
        payload = event_value.pop("payload", None)
        if not isinstance(payload, bytes):
            raise KaizenDenied(
                "DENIED_PROVIDER_EVENT_INVALID",
                {
                    "field": "provider_capture.payload",
                    "required_action": "provider_capture.payload must contain the exact provider bytes",
                },
                exit_code=2,
            )
        event = validate_provider_event(event_value)
        from ... import db

        row = db.fetch_one(
            "SELECT session_id FROM agent_runs WHERE id = ? AND is_test = 0",
            (agent_run_id,),
        )
        if row is None:
            raise KaizenDenied(
                "DENIED_PROVIDER_IO_RUN",
                {
                    "agent_run_id": agent_run_id,
                    "required_action": "capture into one existing provider run",
                },
                exit_code=2,
            )
        return self._provider_io_store.record(
            event, payload, session_id=str(row[0]), agent_run_id=agent_run_id,
        )

    def _register_codex_policy_gate(self, adapter: Any, snapshot: policy.PolicySnapshot,
                                    agent_run_id: str, session_id: str) -> None:
        """Bind the adapter-generated opaque gate id to this run's exact immutable snapshot."""

        registration = getattr(adapter, "hook_registration", None)
        if not isinstance(registration, Mapping):
            raise ValueError("Codex adapter did not expose hook registration material")
        gate_id = str(registration.get("gate_id") or "")
        profile_hash = str(registration.get("profile_hash") or "")
        if not gate_id or not profile_hash or not secrets.compare_digest(profile_hash, snapshot.profile_hash):
            raise ValueError("Codex hook registration does not match the immutable policy snapshot")
        binding = _SessionPolicyGate(
            gate_id=gate_id,
            profile_hash=profile_hash,
            agent_run_id=agent_run_id,
            session_id=session_id,
            snapshot=snapshot,
        )
        with self._session_policy_gates_lock:
            existing = self._session_policy_gates.get(gate_id)
            if existing is not None and existing != binding:
                raise ValueError("Codex hook gate id collision")
            previous = self._policy_gate_by_run.get(agent_run_id)
            if previous is not None and previous != gate_id:
                self._session_policy_gates.pop(previous, None)
            self._session_policy_gates[gate_id] = binding
            self._policy_gate_by_run[agent_run_id] = gate_id

    def _unregister_session_policy_gate(self, agent_run_id: str) -> None:
        with self._session_policy_gates_lock:
            gate_id = self._policy_gate_by_run.pop(agent_run_id, None)
            if gate_id is not None:
                self._session_policy_gates.pop(gate_id, None)
                self._session_policy_attestations.pop(gate_id, None)

    # --- ARC-065 post-action attestation ---------------------------------------------------------

    def _attestation_state(self, gate_id: str) -> dict[str, Any]:
        """The bounded attestation state for one gate, created on first use."""
        with self._session_policy_gates_lock:
            state = self._session_policy_attestations.get(gate_id)
            if state is None:
                state = {
                    "pending": {},
                    "history": deque(maxlen=ATTEST_HISTORY_LIMIT),
                    "mismatch_count": 0,
                    "last": None,
                }
                self._session_policy_attestations[gate_id] = state
            return state

    def _append_attestation(self, gate_id: str, record: dict[str, Any]) -> dict[str, Any]:
        """Append one attestation record, keeping the mismatch COUNT outside the bounded history.

        The history is a ring, so an old record is eventually evicted; the count is monotone, so the
        fact that a mismatch happened survives its detail. Containment must not destroy the evidence a
        human needs to diagnose it, and a bound that silently reset the count would do exactly that.

        This is also the ONE place a recorded mismatch turns into ARC-065's recovery requirement AND the
        one place the live adapter's report is refreshed, because it is the one place every producer
        meets: the attest handler, the deadline sweep, and the pending-bound eviction. Hooking only the
        handler would leave the strongest containment failure -- a sanctioned mutation the post-hook
        never reported at all -- detected but neither blocking nor reported."""
        state = self._attestation_state(gate_id)
        with self._session_policy_gates_lock:
            if record.get("mismatches"):
                state["mismatch_count"] += 1
            state["history"].append(record)
            state["last"] = record
        # OUTSIDE the gates lock: require_recovery takes the workspace/registry authority locks, and the
        # daemon's one lock order never puts the gate map above them.
        if record.get("mismatches"):
            self._require_attestation_recovery(gate_id, record)
        # AFTER the recovery mark, never before: the published record carries recovery_required, which
        # is what latches the adapter's own refusal and drops mutation_capable from its report.
        self._publish_attestation(gate_id, record)
        return record

    def _bound_pending_attestations(self, gate_id: str) -> None:
        """Evict the oldest pending intents past the bound, each recorded as an unattested mutation."""
        state = self._attestation_state(gate_id)
        with self._session_policy_gates_lock:
            overflow = len(state["pending"]) - ATTEST_PENDING_LIMIT
            expired = list(state["pending"])[:overflow] if overflow > 0 else []
            for tool_use_id in expired:
                state["pending"].pop(tool_use_id, None)
        for tool_use_id in expired:
            self._append_attestation(gate_id, {
                "tool_use_id": tool_use_id, "mismatches": (ATTEST_TIMEOUT,), "attested": False,
            })

    def _sweep_expired_attestations(self, gate_id: str, *, now: float) -> None:
        """A sanctioned mutation that was never attested before its bound is a detected timeout."""
        state = self._attestation_state(gate_id)
        with self._session_policy_gates_lock:
            expired = [
                key for key, intent in state["pending"].items()
                if now > float(intent.get("deadline") or 0.0)
            ]
            for key in expired:
                state["pending"].pop(key, None)
        for key in expired:
            self._append_attestation(gate_id, {
                "tool_use_id": key, "mismatches": (ATTEST_TIMEOUT,), "attested": False,
            })

    def _record_policy_intent(self, binding: _SessionPolicyGate, payload: Mapping[str, Any], *,
                              now: float | None = None) -> None:
        """Record what the pre-gate sanctioned, so the post-hook has something to be compared against."""
        moment = time.monotonic() if now is None else now
        state = self._attestation_state(binding.gate_id)
        self._sweep_expired_attestations(binding.gate_id, now=moment)
        with self._session_policy_gates_lock:
            state["pending"][str(payload.get("tool_use_id") or "")] = {
                "tool_use_id": str(payload.get("tool_use_id") or ""),
                "identity": attestation_identity(payload),
                "targets": attestation_targets(payload)[:ATTEST_MAX_TARGETS],
                "permission_mode": binding.snapshot.permission_mode,
                "deadline": moment + ATTEST_DEADLINE_SECONDS,
            }
        self._bound_pending_attestations(binding.gate_id)

    def _require_attestation_recovery(self, gate_id: str, record: dict[str, Any]) -> None:
        """ARC-065 sentence 3: mark the run recovery-required and record a durable recovery event.

        Blocking needs no new gate. ``WorkspaceWriterLease.verify`` and ``acquire`` already refuse every
        writer while recovery is required, and the refusal is durable because the reason rides the
        on-disk writer marker -- so it survives the session close that drops this gate, and the daemon
        restart that drops the whole map.

        The mark lands FIRST and the event SECOND. The contract lists them the other way round; this is
        the fail-closed order, because an interruption between the two leaves a blocked workspace
        carrying its reason rather than an unblocked one carrying evidence. Both are recorded, not one:
        the marker is the recovery evidence and the T6 event is the run history, and the proof
        obligation requires both to stay readable after the block.

        The lease answers whether the mark reached the marker, and that answer is NEVER discarded. The
        lease persists it without a held claim too, so the only False left is a marker that could not be
        written at all -- the one case where the durability promised above genuinely does not hold. It
        rides both the published record and the event, because a guarantee that quietly stopped holding
        is worse than one never made: readers rely on this one."""
        codes = tuple(str(code) for code in record.get("mismatches") or ())
        record["recovery_required"] = True
        marked = self._writer_lease.require_recovery(
            "codex post-action attestation mismatch: " + ",".join(codes),
        )
        record["recovery_marked_durably"] = bool(marked)
        if not marked:
            self.log(f"attestation recovery mark was not persisted ({gate_id}): {','.join(codes)}")
        with self._session_policy_gates_lock:
            binding = self._session_policy_gates.get(gate_id)
        if binding is None:  # the block is durable regardless; only the run stream needs the run id
            return
        try:
            self.funnel_event(
                binding.agent_run_id, "verification", "point",
                summary="codex post-action attestation mismatch",
                correlation_id=str(record.get("tool_use_id") or "")[:128] or None,
                code="DENIED_WORKSPACE_RECOVERY_REQUIRED",
                body=json.dumps(
                    {"mismatches": list(codes), "recovery_marked_durably": bool(marked)},
                    separators=(",", ":"),
                ),
            )
        except Exception as error:  # noqa: BLE001 -- the block is already durable; history is additive
            self.log(f"attestation recovery event failed ({gate_id}): {type(error).__name__}")

    def _handle_session_policy_attest(self, args: dict[str, Any]) -> dict[str, Any]:
        """Classify one authenticated Codex PostToolUse payload against the decision that sanctioned it.

        Deliberately NOT the decision op: it returns evidence, never allow/deny. A mismatch still stops
        the next mutation, but it does so by poisoning the writer lease rather than by answering this
        hook with a denial -- so a post-action evidence fault can never render as a permission decision."""
        gate_id = str(args.get("gate_id") or "")
        supplied_hash = str(args.get("profile_hash") or "")
        payload = args.get("payload")
        if not gate_id or not supplied_hash or not isinstance(payload, dict):
            return {"status": "DENIED", "code": "DENIED_POLICY_GATE_UNAVAILABLE",
                    "required_action": "provide a registered gate_id, profile_hash, and hook payload"}
        with self._session_policy_gates_lock:
            binding = self._session_policy_gates.get(gate_id)
        if binding is None:
            return {"status": "DENIED", "code": "DENIED_POLICY_GATE_UNAVAILABLE",
                    "required_action": "the driven Codex session gate is unknown or already closed"}
        if not secrets.compare_digest(supplied_hash, binding.profile_hash):
            return {"status": "DENIED", "code": "DENIED_PROFILE_MISMATCH",
                    "required_action": "the hook profile hash must match its registered immutable snapshot"}
        now = time.monotonic()
        state = self._attestation_state(gate_id)
        with self._session_policy_gates_lock:
            sanctioned = state["pending"].pop(str(payload.get("tool_use_id") or ""), None)
        mismatches = classify_attestation(
            sanctioned, payload,
            targets=attestation_targets(payload),
            write_roots=attestation_write_roots(binding.snapshot),
            now=now,
        )
        record = self._append_attestation(gate_id, {
            "tool_use_id": str(payload.get("tool_use_id") or ""),
            "mismatches": mismatches,
            "attested": not mismatches,
            "recovery_required": False,
        })
        return {
            "status": "OK", "attested": not mismatches, "mismatches": list(mismatches),
            "recovery_required": bool(mismatches),
        }

    def _publish_attestation(self, gate_id: str, record: Mapping[str, Any]) -> None:
        """Push the last attestation onto the live adapter so ARC-065 status stays one report.

        Reached from ``_append_attestation`` rather than from the attest handler, because the handler is
        only ONE of the three producers. The deadline sweep and the pending-bound eviction detect the
        strongest containment failure there is -- a sanctioned mutation the post-hook never reported at
        all -- and a report that stayed silent for those two would keep advertising the mutation-capable
        path and no last attestation while the daemon refuses every mutation, which is exactly the
        aspirational label ARC-065 sentence 1 forbids.

        Keyed by gate id, not by binding, so the one producer that has no binding in hand does not need
        to find one. No binding means no live run to report to; the block is durable regardless."""
        with self._session_policy_gates_lock:
            binding = self._session_policy_gates.get(gate_id)
        if binding is None:
            return
        session = self._get_driven(binding.agent_run_id)
        adapter = getattr(session, "adapter", None) if session is not None else None
        recorder = getattr(adapter, "record_attestation", None)
        if callable(recorder):
            try:
                recorder(record)
            except Exception as error:  # noqa: BLE001 -- reporting must not break the hook handler
                self.log(f"attestation publish failed ({gate_id}): {type(error).__name__}")

    def _handle_session_policy_check(self, args: dict[str, Any]) -> dict[str, Any]:
        """Evaluate one authenticated Codex PreToolUse payload against its bound frozen snapshot."""

        from .. import hooked

        gate_id = str(args.get("gate_id") or "")
        supplied_hash = str(args.get("profile_hash") or "")
        payload = args.get("payload")
        if not gate_id or not supplied_hash or not isinstance(payload, dict):
            return {"status": "DENIED", "code": "DENIED_POLICY_GATE_UNAVAILABLE",
                    "required_action": "provide a registered gate_id, profile_hash, and hook payload"}
        with self._session_policy_gates_lock:
            binding = self._session_policy_gates.get(gate_id)
        if binding is None:
            return {"status": "DENIED", "code": "DENIED_POLICY_GATE_UNAVAILABLE",
                    "required_action": "the driven Codex session gate is unknown or already closed"}
        if not secrets.compare_digest(supplied_hash, binding.profile_hash):
            return {"status": "DENIED", "code": "DENIED_PROFILE_MISMATCH",
                    "required_action": "the hook profile hash must match its registered immutable snapshot"}

        normalized = dict(payload)
        normalized["session_id"] = binding.session_id
        normalized["permission_mode"] = binding.snapshot.permission_mode
        epoch_value = normalized.get("epoch")
        epoch = int(epoch_value) if str(epoch_value or "").lstrip("-").isdigit() else 0
        action = hooked.action_from_pretooluse(
            normalized,
            engine=binding.snapshot.engine,
            epoch=epoch,
        )
        decision = binding.snapshot.build_engine().decide(action, current_epoch=epoch)
        if decision.result == policy.ALLOW and action.verb in policy.MUTATING_VERBS:
            # ARC-065: a mutation sanctioned earlier and never attested is a detected containment fault.
            # Sweep BEFORE the writer guard, never after, so an outstanding one blocks THIS mutation
            # rather than the one after it. _record_policy_intent sweeps too, but only once this
            # mutation has already been let through -- which is one mutation too late.
            self._sweep_expired_attestations(gate_id, now=time.monotonic())
            session = self._get_driven(binding.agent_run_id)
            if session is None:
                return {
                    "status": "OK", "result": policy.DENY,
                    "reason": "DENIED_WORKSPACE_RECOVERY_REQUIRED: live writer session unavailable",
                    "code": "DENIED_WORKSPACE_RECOVERY_REQUIRED",
                }
            writer_denial = self._guard_session_mutation(session, binding.snapshot, action)
            if writer_denial is not None:
                return {
                    "status": "OK", "result": policy.DENY,
                    "reason": str(writer_denial.get("code") or "DENIED_WORKSPACE_RECOVERY_REQUIRED"),
                    "code": writer_denial.get("code"),
                    "holder": writer_denial.get("holder"),
                }
            # ARC-065: record what this decision sanctioned, so the PostToolUse attestation has an
            # exact pre-state to be classified against. Only sanctioned MUTATIONS are attested.
            self._record_policy_intent(binding, normalized)
        return {
            "status": "OK",
            "result": decision.result,
            "reason": decision.reason,
            "dedupe_key": decision.dedupe_key,
            "rule_id": decision.rule_id,
            "invariant_id": decision.invariant_id,
        }

    def _finalize_driven(self, agent_run_id: str, conclusion: str, result: dict[str, Any], *,
                         termination_proven: bool = False) -> None:
        """Write the conversation's sole T8 and clean up its live ownership.

        Normal turn completion never calls this method. It is reserved for explicit close, fatal adapter
        failure, kill, or shutdown and is idempotent-tolerant against races.
        """

        if not termination_proven:
            self._writer_lease.require_recovery("driven adapter termination could not be proven")
        session = self._get_driven(agent_run_id)
        self._diff_snapshots.discard_run(agent_run_id)
        with self._approved_broker_payloads_lock:
            self._approved_broker_payloads = {
                key: value for key, value in self._approved_broker_payloads.items()
                if key[0] != agent_run_id
            }
        self._unregister_session_policy_gate(agent_run_id)
        if session is not None:
            session.mark_terminal()
        summary = f"driven session {conclusion}"
        # Kept for compatibility; chat_message is the authoritative transcript source. The worker has
        # already replaced rejected assistant text with a safe placeholder before it reaches here.
        body = (
            result.get("final_text") or result.get("final") or result.get("error_code")
            or result.get("code") or ""
        )
        # UIX-035: the terminal turn step. This is reached on fatal/close/kill/shutdown finalization;
        # the conclusion (a bounded enum: success/failed/canceled) is the sanitized step code.
        finalize_started = self._stage_start(f"turn:{agent_run_id}", "finalization")
        try:
            ns = _Namespace(agent_run_id=agent_run_id, conclusion=conclusion, summary=summary, body=str(body))
            agent_runs.agent_run_finalize(ns)
        except KaizenDenied as denied:
            if denied.code != "DENIED_AGENT_RUN_ALREADY_FINALIZED":
                self.log(f"driven finalize denied ({agent_run_id}): {denied.code}")
        except Exception as error:  # noqa: BLE001 -- finalize failure must not leave the thread hung
            self.log(f"driven finalize error ({agent_run_id}): {type(error).__name__}")
        self._stage_finish(
            f"turn:{agent_run_id}", "finalization", finalize_started, str(conclusion).upper(),
        )
        session_id = session.session_id if session is not None else self._session_id_for_run(agent_run_id)
        self._close_session_record(session_id, conclusion)
        deregistered = self._deregister_driven(agent_run_id)
        if deregistered is not None:
            deregistered.deny_all_waiters()  # any still-parked ask fails closed on terminal
            approvals_reconciled = self._reconcile_approval_orphans()
            self._cleanup_vendor_runtime(deregistered.adapter)
            token = deregistered.writer_claim_token
            if token is not None and self._release_claim(
                token, termination_proven=termination_proven and approvals_reconciled,
            ):
                deregistered.clear_writer_claim(token)
        self._clear_ownership(agent_run_id)

    @staticmethod
    def _session_id_for_run(agent_run_id: str) -> str | None:
        """Recover the C1 link when startup failed before the live session registry was populated."""

        from ... import db

        try:
            row = db.fetch_one(
                "SELECT session_id FROM agent_runs WHERE id = ? AND is_test = 0",
                (agent_run_id,),
            )
        except Exception:  # noqa: BLE001 -- T8 remains authoritative if the cache lookup fails
            return None
        return str(row[0]) if row and row[0] else None

    def _close_session_record(self, session_id: str | None, conclusion: str) -> None:
        """Close the C1 envelope through trusted daemon bookkeeping (no public schema mutation)."""

        if not session_id:
            return
        from ... import db

        state = {"success": "closed", "canceled": "canceled"}.get(conclusion, "failed")

        def op(conn: Any, _attempt: int) -> None:
            conn.execute(
                "UPDATE agent_sessions SET state = ? WHERE id = ? AND is_test = 0",
                (state, session_id),
            )

        try:
            db.write_tx(op)
        except Exception as error:  # noqa: BLE001 -- T8 remains authoritative if C1 cache update fails
            self.log(f"driven session row close failed ({session_id}): {type(error).__name__}")

    def _deregister_driven(self, agent_run_id: str) -> Any:
        with self._driven_lock:
            return self._driven.pop(agent_run_id, None)

