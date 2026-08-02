"""SupervisorLifecyclePart implementation fragment."""

from __future__ import annotations

from ..supervisor_core import (
    ApprovalBroker,
    ArtifactCache,
    DiffSnapshotManager,
    HistoryService,
    KeepaliveRegistry,
    Mapping,
    ModelIOStore,
    OwnershipRegistry,
    OwnershipStateError,
    Path,
    ProviderChunkAssembler,
    ProviderIOStore,
    ProviderPairAssembler,
    REPO_ROOT,
    SessionArtifactMaterializer,
    SingleInstanceError,
    WorkflowJournal,
    WorkspacePathAuthority,
    WorkspacePathError,
    WorkspaceWriterLease,
    _LOGFILE_MAX_BYTES,
    _LOG_TRUNCATION_MARKER,
    _PIDFILE_MAX_BYTES,
    _SOURCE_WRITER_MODES,
    _TOKENFILE_MAX_BYTES,
    _public_value,
    agent_runs,
    children,
    deque,
    hashlib,
    json,
    os,
    secrets,
    sys,
    threading,
    time,
)


class SupervisorLifecyclePart:
    def __init__(self, repo_root: Path | None = None, *, workspace_root: Path | None = None) -> None:
        """Enumerate injectable test seams (`_adapter_factory`, `_dispatch_runner`, `_clock`, `_sleep`, `_live_test_authorized`)."""
        from ...database_lifecycle import integrity_report

        self.repo_root = Path(os.path.abspath(repo_root or REPO_ROOT)).resolve()
        workspace_candidate = Path(os.path.abspath(workspace_root or self.repo_root))
        workspace_preflight = WorkspacePathAuthority(workspace_candidate)
        try:
            self.workspace_root = workspace_candidate.resolve(strict=True)
        finally:
            workspace_preflight.close()
        self.runtime_dir = self.repo_root / "AI" / "runtime" / "orchestration" / "runtime"
        self.nonce = secrets.token_hex(16)
        self.token = secrets.token_hex(32)
        self._log_lock = threading.RLock()
        # UIX-035/016: bounded status-feed ring. Every _stage_start/_stage_finish appends one
        # sanitized {seq, scope, stage, state, code, elapsed_ms, at} entry under its own light lock,
        # monotonically increasing seq. The status op returns only entries newer than the caller's
        # since cursor so replies stay small; maxlen caps memory (older entries drop silently).
        self._progress_ring: deque[dict[str, Any]] = deque(maxlen=200)
        self._progress_ring_lock = threading.Lock()
        self._progress_seq = 0
        self._children: dict[str, children.OwnedChild] = {}
        self._event_counts_lock = threading.RLock()
        self._event_counts: dict[str, int] = {}
        self._loopback: loopback.LoopbackServer | None = None
        self._stop = threading.Event()
        self._shutdown_lock = threading.RLock()
        self._parent_ppid = os.getppid()
        # fix daemon-lifecycle: the OWNING extension-host pid the parent-death watch tracks when supplied
        # via --parent-watch <pid>. None => fall back to the construction-time ppid poll (manual runs).
        self._owner_pid: int | None = None
        self._booted = False
        self.policy: policy.PolicyEngine | None = None
        # v8 M9 fleet: the daemon-exclusive fleet.db handle, constructed at boot ONLY when distribution
        # is on. Off mode => stays None and no fleet.db file is ever created (off-unchanged invariant).
        self._fleet: Any = None
        self._dist_mode = "off"
        # v8 M11 HTTP control service (plan §C.2). Constructed at boot ONLY when the fleet is up AND
        # KAIZEN_CONTROL_BIND is set; otherwise stays None (no server, no listening socket).
        self._control: Any = None
        # v8 M14 dispatch executor runner (plan §B.5). DEFAULT None ⇒ the executor skips execution and
        # fail_dispatch("no runner configured") TRUTHFULLY. A real deployment wires an adapter runner
        # here (task, workdir) -> {artifact_text, branch?}; tests inject one. NO background thread: the
        # poll is loopback/CLI-driven (deterministic).
        self._dispatch_runner: Any = None
        # H0 driven-session spine. _driven maps agent_run_id -> DrivenSession (the live turn thread +
        # approval waiters). _driven_lock guards the registry across the loopback handler threads and the
        # turn threads. _adapter_factory is a test seam mirroring _dispatch_runner: DEFAULT None ⇒ a REAL
        # LocalLLMAdapter (default_chat_provider, lazy real Ollama); tests inject a factory returning an
        # adapter over a scripted provider. _clock/_sleep are injectable so session/events long-poll is
        # deterministic under test (default: real time).
        self._driven: dict[str, Any] = {}
        self._driven_lock = threading.RLock()
        # P1R on-demand engine (D21). parent_watch marks a silent extension-owned engine (owner
        # provenance "extension-silent"); the fleet daemon leaves it False ("visible-terminal"). The
        # keepalive registry tracks connected windows for the exit rule; _control_in_flight blocks
        # teardown while a control request is being served so a keepalive drop during a parked long-poll
        # defers until the poll settles. _stdin_watch is the parent-death (stdin-EOF) daemon thread.
        self._parent_watch = False
        self._keepalive = KeepaliveRegistry(on_change=self._on_keepalive_change)
        self._runtime_registrations_lock = threading.RLock()
        self._pending_runtime_registrations: dict[str, tuple[_ExtensionRuntimeRegistration, ...]] = {}
        self._runtime_registrations: dict[
            str, tuple[Callable[[], None], tuple[_ExtensionRuntimeRegistration, ...]]
        ] = {}
        self._exit_policy: EngineExitPolicy | None = None
        self._control_in_flight = 0
        self._control_in_flight_lock = threading.Lock()
        self._stdin_watch: threading.Thread | None = None
        self._resume_locks: dict[str, threading.RLock] = {}
        self._resume_locks_guard = threading.RLock()
        self._adapter_factory: Any = None
        # Private live-provider verification admission seam. Persistent product rows remain normal;
        # test isolation is owned by the runner's scratch database and retained tests table.
        self._live_test_authorized = False
        self._workflow_probe_stop_capabilities: dict[str, _WorkflowProbeStopBinding] = {}
        self._workflow_probe_stop_lock = threading.RLock()
        self._clock: Any = None
        self._sleep: Any = None
        self._approval_before_park: Callable[[dict[str, Any]], None] | None = None
        # H2.5 observed Claude lane. A vendor session id maps to one durable C1 envelope and the active
        # linked T5 host lifecycle. SessionEnd finalizes that T5; a later SessionStart/resume opens a new
        # linked T5 while reusing C1. DB lookup reconstructs both maps after daemon restart. The lock spans
        # lookup, dedupe, and append so concurrent loopback hook deliveries retain one total order.
        self._hook_sessions: dict[str, str] = {}
        self._hook_runs: dict[str, str] = {}
        self._hook_runs_lock = threading.RLock()
        # H2.1 session/capabilities cache. Boot publishes local truth plus inert vendor placeholders;
        # explicit refresh coalesces slow discovery without holding the cache lock.
        self._capabilities: list[dict[str, Any]] | None = None
        self._capabilities_built_at = 0.0
        self._capabilities_lock = threading.RLock()
        self._capabilities_refresh_lock = threading.RLock()
        self._capabilities_refresh_event: threading.Event | None = None
        # fix F3 #2 force-bit carry: whether the in-flight pass is itself forced, and whether a forced
        # request coalesced into an unforced in-flight pass and still owes one forced re-probe after it.
        self._capabilities_refresh_force = False
        self._capabilities_refresh_force_pending = False
        # fix F3 #1 per-engine incremental publish: a monotonically increasing probe-pass sequence plus the
        # last pass that published each engine, so a LATE result from an abandoned probe merges honestly but
        # can never overwrite a newer pass's fresher result for the same engine.
        self._capability_publish_seq = 0
        self._capability_engine_publish_seq: dict[str, int] = {}
        # fix F3 #4 dead-endpoint reuse: single-flight + short memo for the bounded local catalog probe,
        # keyed by endpoint identity (endpoint_config_hash).
        self._local_catalog_probe_lock = threading.Lock()
        self._local_catalog_probe_memo: dict[str, tuple[int, Any]] = {}
        self._local_catalog_probe_inflight: dict[str, threading.Event] = {}
        self._provider_target_capabilities: dict[str, dict[str, Any]] = {}
        self._provider_target_capabilities_lock = threading.RLock()
        self._local_capabilities_refresh_lock = threading.RLock()
        self._local_capabilities_refresh_event: threading.Event | None = None
        # fix glue-shutdown / PART A #2: monotonic ceiling for the widened refresh:false self-heal that
        # re-probes a persisted-UNAVAILABLE local descriptor. Rate-limits it to one such re-probe per window
        # so an idle poll heals the catalog seconds after a local runtime comes up, without click and without
        # hammering a down endpoint. 0.0 means no unavailable self-heal has run yet.
        self._local_self_heal_reprobe_at = 0.0
        self._local_self_heal_reprobe_lock = threading.Lock()
        self._claude_provider_target: _ClaudeProviderTarget | None = None
        self._claude_provider_target_frozen = False
        self._claude_provider_target_lock = threading.RLock()
        # H2.3 Codex PreToolUse defense-in-depth gates. The loopback token authenticates transport;
        # gate_id + profile_hash select exactly one frozen policy snapshot. Reverse ownership makes every
        # close/kill/finalize/start-failure/shutdown path able to unregister without trusting adapter state.
        self._session_policy_gates: dict[str, _SessionPolicyGate] = {}
        self._policy_gate_by_run: dict[str, str] = {}
        # ARC-065 post-action attestation state, a SIBLING of the frozen gate binding rather than a
        # field of it: the binding's frozen equality is the gate-id collision check, and attestation
        # is mutable per-turn data. Same lock, same lifetime, torn down at the same sites.
        self._session_policy_attestations: dict[str, dict[str, Any]] = {}
        self._session_policy_gates_lock = threading.RLock()
        # P0 writer serialization. The in-memory slot is authoritative while this daemon lives; its
        # reserved OWNERSHIP_FILE marker exists only to make pre-record crashes recoverable.
        ownership_file = self.repo_root / "AI" / "runtime" / "orchestration" / "runtime" / "owned_runs.json"
        self._ownership_registry = OwnershipRegistry(ownership_file, workspace_root=self.repo_root)
        self._instance_lock: Any = None
        try:
            self._runtime_relative = ownership_file.parent.relative_to(self.repo_root)
            self._instance_lock_relative = (self._runtime_relative / "supervisor.lock").as_posix()
            self._pidfile_relative = (self._runtime_relative / "supervisor.pid").as_posix()
            self._tokenfile_relative = (self._runtime_relative / "control.token").as_posix()
            self._logfile_relative = (self._runtime_relative / "supervisor.log").as_posix()
            self._ownership_registry.authority.ensure_directory(self._runtime_relative.as_posix())
            self._pidfile_bytes: bytes | None = None
            self._tokenfile_bytes: bytes | None = None
            self._writer_lease = WorkspaceWriterLease(
                self._ownership_registry, pid=os.getpid(), nonce=self.nonce, clock=agent_runs.now,
                workspace_root=self.workspace_root,
            )
            self._artifact_cache = ArtifactCache(self.workspace_root, logger=self.log)
            self._session_artifacts = SessionArtifactMaterializer(self.workspace_root, self._artifact_cache)
            diff_snapshot_manager = _public_value("DiffSnapshotManager", DiffSnapshotManager)
            self._diff_snapshots = diff_snapshot_manager(
                self.workspace_root,
                self._artifact_cache,
                workspace_path_authority=self._writer_lease.workspace_authority,
            )
            self._approved_broker_payloads: dict[tuple[str, str], Any] = {}
            self._approved_broker_payloads_lock = threading.RLock()
            self._approval_broker = ApprovalBroker(release_waiter=self._release_broker_waiter)
            self._model_io_store = ModelIOStore()
            self._history_service = HistoryService(self._model_io_store)
            self._provider_io_store = ProviderIOStore()
            self._provider_chunk_assembler = ProviderChunkAssembler()
            self._provider_pair_assembler = ProviderPairAssembler()
            self._provider_capture_sessions: dict[str, str] = {}
            self._provider_capture_runs: dict[str, str] = {}
            self._provider_capture_lock = threading.RLock()
            self._workflow_journal = WorkflowJournal()
            # Domain blocks whose gate is OPEN (`supervision/readiness.py`). Empty until a gate
            # measures its domain, so every consumer fails closed before boot rather than reading
            # an absent block as readiness.
            self._gate_domains: dict[str, dict[str, Any]] = {}
            self._model_io_status: dict[str, Any] = {
                "ready": False,
                # The plane this gate speaks for, named before it has measured anything: a denial
                # issued between construction and boot says which plane is dark like any other.
                "domain": integrity_report.GATED_OPERATIONS["supervisor.model_io_boot_gate"],
                "code": "DENIED_MODEL_IO_NOT_INITIALIZED",
                # Present on every gate path so a status/boot-report consumer never branches on absence.
                "invariants": [],
            }
            # Cache of the last read-only `integrity/recheck` (CLAUDE F-08 tail, CODEX I-05). Replaced
            # by ONE assignment of a fully built snapshot under this lock, so a concurrent status
            # reader sees the whole previous recheck or the whole new one and never a half-written
            # mix. Seeded unevaluated, carrying every field an evaluated snapshot carries.
            self._integrity_recheck_lock = threading.RLock()
            self._integrity_recheck: dict[str, Any] = self._unevaluated_integrity_recheck()
        except BaseException:
            writer_lease = getattr(self, "_writer_lease", None)
            if writer_lease is not None:
                writer_lease.close()
            self._ownership_registry.close()
            raise

    # --- logging (stderr + file; NEVER stdout) ----------------------------

    def log(self, message: str) -> None:
        line = f"{agent_runs.now()} {message}"
        logfile_max_bytes = _public_value("_LOGFILE_MAX_BYTES", _LOGFILE_MAX_BYTES)
        truncation_marker = _public_value("_LOG_TRUNCATION_MARKER", _LOG_TRUNCATION_MARKER)
        try:
            with self._log_lock:
                authority = self._ownership_registry.authority
                with authority.exclusive():
                    previous = self._read_private_runtime(
                        self._logfile_relative, logfile_max_bytes,
                    )
                    line_bytes = (line + "\n").encode("utf-8", errors="replace")
                    tail_limit = logfile_max_bytes - len(truncation_marker)
                    if len(line_bytes) > tail_limit:
                        line_bytes = line_bytes[-tail_limit:].decode("utf-8", errors="ignore").encode("utf-8")
                    prior_bytes = previous.data if previous is not None else b""
                    payload = prior_bytes + line_bytes
                    if len(payload) > logfile_max_bytes:
                        tail = payload[-tail_limit:].decode("utf-8", errors="ignore").encode("utf-8")
                        payload = truncation_marker + tail
                    authority.atomic_replace(
                        self._logfile_relative,
                        payload,
                        expected=previous,
                        max_bytes=logfile_max_bytes,
                    )
        except (OSError, WorkspacePathError):
            pass
        # stderr keeps stdout pristine for adapter stdio pass-through.
        print(line, file=sys.stderr, flush=True)

    @staticmethod
    def _progress_code(value: Any) -> str:
        """Return one bounded machine-readable progress code without relaying provider text."""
        candidate = value if isinstance(value, str) else "UNKNOWN"
        return candidate if 0 < len(candidate) <= 64 and all(
            character.isupper() or character.isdigit() or character == "_" for character in candidate
        ) else "UNKNOWN"

    def _progress_append(self, scope: str, stage: str, state: str, code: str, elapsed_ms: int) -> None:
        """Append one sanitized status-feed entry to the bounded ring under its own light lock.

        code is already _progress_code-sanitized by the caller (ids + params only, never prose);
        seq is monotonic so the extension can diff progress_seq and forward only new steps."""
        with self._progress_ring_lock:
            self._progress_seq += 1
            self._progress_ring.append({
                "seq": self._progress_seq,
                "scope": scope,
                "stage": stage,
                "state": state,
                "code": code,
                "elapsed_ms": elapsed_ms,
                "at": agent_runs.now(),
            })

    def _stage_start(self, scope: str, stage: str) -> float:
        """Emit immediate plain progress, append a ring entry, and return its monotonic timer."""
        started = time.perf_counter()
        self.log(f"progress scope={scope} stage={stage} state=start elapsed_ms=0 code=IN_PROGRESS")
        self._progress_append(scope, stage, "start", "IN_PROGRESS", 0)
        return started

    def _stage_finish(self, scope: str, stage: str, started: float, code: Any) -> None:
        """Emit one sanitized terminal stage result, append it to the ring, with bounded elapsed ms."""
        elapsed_ms = max(0, int(round((time.perf_counter() - started) * 1000)))
        sanitized = self._progress_code(code)
        self.log(
            f"progress scope={scope} stage={stage} state=finish elapsed_ms={elapsed_ms} "
            f"code={sanitized}"
        )
        self._progress_append(scope, stage, "finish", sanitized, elapsed_ms)

    # --- single-instance --------------------------------------------------

    def _read_private_runtime(self, relative: str, maximum: int) -> Any | None:
        """Read an identity-gated private runtime file, returning None when absent."""
        authority = self._ownership_registry.authority
        if authority.identity(relative) is None:
            return None
        return authority.read(relative, maximum)

    def _publish_private_runtime(self, relative: str, data: bytes, maximum: int) -> None:
        """Atomically publish private runtime bytes and verify the exact read-back."""
        authority = self._ownership_registry.authority
        previous = self._read_private_runtime(relative, maximum)
        authority.atomic_replace(relative, data, expected=previous, max_bytes=maximum)
        published = authority.read(relative, maximum)
        if published.data != data:
            raise WorkspacePathError("private daemon runtime publication could not be verified")

    def _remove_private_runtime(self, relative: str, data: bytes, maximum: int) -> bool:
        """Unlink a private runtime file only when its exact bytes still match."""
        return self._ownership_registry.authority.unlink_exact(
            relative,
            sha256=hashlib.sha256(data).hexdigest(),
            size=len(data),
            max_bytes=maximum,
        )

    def _read_pidfile(self) -> tuple[int, str] | None:
        stable = self._read_private_runtime(self._pidfile_relative, _PIDFILE_MAX_BYTES)
        if stable is None:
            return None
        try:
            data = json.loads(stable.data.decode("utf-8"))
            return int(data["pid"]), str(data["nonce"])
        except (UnicodeDecodeError, ValueError, KeyError, TypeError):
            return None

    def _read_pidfile_for_claim(self) -> tuple[int, str] | None:
        """Read claim state, translating unsafe pidfiles into a locked denial."""
        try:
            return self._read_pidfile()
        except (OSError, WorkspacePathError):
            raise SingleInstanceError(0, "locked") from None

    def _claim_single_instance(self) -> None:
        if self._instance_lock is not None:
            return
        try:
            instance_lock = self._ownership_registry.authority.acquire_process_lock(
                self._instance_lock_relative,
            )
        except (OSError, WorkspacePathError):
            existing = self._read_pidfile_for_claim()
            pid, nonce = existing if existing is not None else (0, "locked")
            raise SingleInstanceError(pid, nonce) from None
        pidfile_bytes: bytes | None = None
        tokenfile_bytes: bytes | None = None
        try:
            existing = self._read_pidfile_for_claim()
            if existing is not None:
                pid, nonce = existing
                if pid != os.getpid() and children.pid_alive(pid):
                    raise SingleInstanceError(pid, nonce)
            pidfile_bytes = json.dumps({
                "pid": os.getpid(), "nonce": self.nonce, "started_at": agent_runs.now(),
            }).encode("utf-8")
            self._publish_private_runtime(
                self._pidfile_relative, pidfile_bytes, _PIDFILE_MAX_BYTES,
            )
            tokenfile_bytes = self.token.encode("utf-8")
            self._publish_private_runtime(
                self._tokenfile_relative, tokenfile_bytes, _TOKENFILE_MAX_BYTES,
            )
        except BaseException:
            if tokenfile_bytes is not None:
                try:
                    self._remove_private_runtime(
                        self._tokenfile_relative, tokenfile_bytes, _TOKENFILE_MAX_BYTES,
                    )
                except (OSError, WorkspacePathError):
                    pass
            if pidfile_bytes is not None:
                try:
                    self._remove_private_runtime(
                        self._pidfile_relative, pidfile_bytes, _PIDFILE_MAX_BYTES,
                    )
                except (OSError, WorkspacePathError):
                    pass
            instance_lock.close()
            raise
        self._pidfile_bytes = pidfile_bytes
        self._tokenfile_bytes = tokenfile_bytes
        self._instance_lock = instance_lock

    def _release_single_instance(self) -> None:
        # Exact-byte unlinking is sufficient ownership proof even if pidfile decoding now fails.
        for relative, data, maximum in (
            (self._tokenfile_relative, self._tokenfile_bytes, _TOKENFILE_MAX_BYTES),
            (self._pidfile_relative, self._pidfile_bytes, _PIDFILE_MAX_BYTES),
        ):
            if data is None:
                continue
            try:
                self._remove_private_runtime(relative, data, maximum)
            except (OSError, WorkspacePathError):
                pass
        self._pidfile_bytes = None
        self._tokenfile_bytes = None
        instance_lock, self._instance_lock = self._instance_lock, None
        if instance_lock is not None:
            try:
                instance_lock.close()
            except Exception:
                pass

    # --- ownership registry (pid+start-nonce per owned run) ---------------

    def _load_ownership(self) -> dict[str, dict[str, Any]]:
        try:
            return self._ownership_registry.runs()
        except (OwnershipStateError, OSError) as error:
            self.log(f"ownership registry unreadable: {type(error).__name__}")
            return {}

    def _record_ownership(self, agent_run_id: str) -> None:
        self._ownership_registry.record_run(agent_run_id, pid=os.getpid(), nonce=self.nonce)

    def _clear_ownership(self, agent_run_id: str) -> None:
        self._ownership_registry.clear_run(agent_run_id)
        with self._event_counts_lock:
            self._event_counts.pop(agent_run_id, None)

    # --- one workspace-writer lease -----------------------------------------------------------

    def _acquire_writer_claim(self, permission_mode: str, *, session_id: str | None = None,
                              agent_run_id: str | None = None) -> tuple[WriterClaim | None, dict[str, Any] | None]:
        if permission_mode not in _SOURCE_WRITER_MODES and permission_mode != "plan":
            return None, {
                "status": "DENIED", "code": "DENIED_WORKSPACE_RECOVERY_REQUIRED", "retryable": False,
                "required_action": "repair the invalid permission mode before acquiring a writer lease",
            }
        return self._writer_lease.acquire(
            permission_mode, session_id=session_id, agent_run_id=agent_run_id,
        )

    def _release_claim(self, claim_id: str | None, *, termination_proven: bool = True) -> bool:
        released = self._writer_lease.release(claim_id, termination_proven=termination_proven)
        if claim_id is not None and not released and not self._writer_lease.recovery_required:
            self._writer_lease.require_recovery("writer claim release could not be proven")
        return released

    def _kill_adapter_proven(self, adapter: Any) -> bool:
        try:
            result = adapter.kill()
        except Exception:  # noqa: BLE001 -- uncertainty is represented by the retained recovery marker
            self._writer_lease.require_recovery("adapter termination raised before it could be proven")
            return False
        proven = (
            isinstance(result, Mapping) and result.get("status") == "OK"
            and result.get("killed") is True and result.get("termination_proven") is not False
        )
        if not proven:
            self._writer_lease.require_recovery("adapter termination returned without explicit proof")
        return proven

    @staticmethod
    def _adapter_child_proven_dead(adapter: Any) -> bool:
        missing = object()
        child = getattr(adapter, "_child", missing)
        if child is None:
            return True
        if child is missing:
            return False
        poll = getattr(child, "poll", None)
        if not callable(poll):
            return False
        try:
            return poll() is not None
        except Exception:  # noqa: BLE001 -- an unreadable child state is not proof
            return False

    def _close_adapter_proven(self, session: DrivenSession, result: Any) -> bool:
        if not isinstance(result, Mapping) or result.get("status") != "OK" or result.get("closed") is not True:
            return False
        return (
            result.get("termination_proven") is True
            or session.engine == "local_llm"
            or self._adapter_child_proven_dead(session.adapter)
        )

    def _writer_spawner(self, binding: WriterClaimBinding) -> Callable[..., children.OwnedChild]:
        """Wrap vendor spawning with evidence for whichever writer claim is current at spawn time."""

        def spawn(*args: Any, **kwargs: Any) -> children.OwnedChild:
            claim_id = binding.current()
            if claim_id is None:
                return children.spawn_owned(*args, **kwargs)
            self._writer_lease.begin_spawn(claim_id)
            try:
                child = children.spawn_owned(*args, **kwargs)
            except Exception:
                # A spawner may fail after CreateProcess/fork. With no returned handle, absence cannot
                # be proven; retain spawn_pending and require operator/restart reconciliation.
                self._writer_lease.require_recovery("vendor spawn failed with an unknown child outcome")
                raise
            try:
                self._writer_lease.track_spawned_child(claim_id, child.pid)
            except Exception:
                # Best-effort containment does not erase the durable uncertainty marker.
                try:
                    child.kill_tree()
                except Exception:
                    pass
                self._writer_lease.require_recovery("spawned vendor child could not be tracked durably")
                raise
            return child

        return spawn

