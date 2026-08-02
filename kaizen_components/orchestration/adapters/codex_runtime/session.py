"""Bounded CodexAdapter implementation fragment."""

from __future__ import annotations

from ....workspace_allocation import (
    TestRunContext,
    allocate_test_component,
    cleanup_test_component,
    resolve_inherited_test_context,
)
from ..codex_support import (
    API_KEY_FILE_ENV,
    DENIED_CODEX_VERSION,
    DENIED_POLICY_GATE_UNAVAILABLE,
    MAX_CODEX_STDERR_BYTES,
    MAX_RPC_LINE_BYTES,
    RUNTIME_DIR,
    SUPPORTED_AUTH_MODES,
    VERSION_FLOOR,
    CodexAdapterError,
    Mapping,
    Path,
    _JsonRpcClient,
    _LeaseRegistry,
    _SENSITIVE_ENV,
    _SUBSCRIPTION_IDENTITY_ENV,
    _is_system_drive,
    _public_value,
    children,
    load_api_key_file,
    os,
    parse_user_agent_version,
    permission_modes_for_capabilities,
    sandbox_readiness_probe_exists,
    shutil,
    subprocess,
    sys,
    threading,
    uuid,
)

# Reserved containment sentinel: "no measurement was taken", never a measured vendor status. A Windows
# probe that answers with this literal is treated as malformed so the sentinel can never be forged.
UNMEASURED = "unmeasured"


class CodexAdapterSessionPart:
    """``codex app-server`` as a governed EngineAdapter (§A.1). Spawns the OWNED child, runs the
    handshake + version gate, drives thread/turn/steer/interrupt, and intercepts every approval through
    the M3 policy chokepoint per item. Below the version floor (or unparseable) it enters OBSERVE-ONLY:
    the observe APIs still work, but every orchestrate verb refuses with DENIED_CODEX_VERSION.

    Collaborators are injected: ``spawner`` (default children.spawn_owned -- the app-server child is
    OWNED), ``policy_engine`` (M3 PolicyEngine), ``recorder`` (callable(event_dict) -- tests capture
    in-memory; NO hard-wired DB writes), ``logger`` (default stderr; stdout stays pristine), ``clock``,
    ``env`` extras, and ``codex_home`` (per-agent CODEX_HOME isolation per P-B)."""

    def __init__(
        self,
        policy_engine: policy.PolicyEngine,
        *,
        cmd: list[str] | None = None,
        spawner: Callable[..., children.OwnedChild] | None = None,
        recorder: Callable[[dict[str, Any]], None] | None = None,
        logger: Callable[[str], None] | None = None,
        clock: Callable[[], float] | None = None,
        env: Mapping[str, str] | None = None,
        codex_home: str | None = None,
        lease_path: Path | None = None,
        engine_name: str = "codex",
        transport_id: str = "codex-cli",
        client_name: str = "agent-kaizen",
        client_version: str = "0.0.0",
        request_timeout: float = 30.0,
        approval_timeout: float = 30.0,
        turn_timeout: float = 300.0,
        hook_script: str | os.PathLike[str] | None = None,
        schema_capabilities: Mapping[str, Any] | None = None,
    ) -> None:
        self.policy_engine = policy_engine
        self._cmd_is_explicit = cmd is not None
        self._cmd = list(cmd) if cmd is not None else ["codex", "app-server"]
        if not self._cmd or any(not isinstance(value, str) or not value or "\x00" in value for value in self._cmd):
            raise ValueError("cmd must be a nonempty direct argv")
        self._spawner = spawner or children.spawn_owned
        self._recorder = recorder or (lambda _event: None)
        self._log = logger or (lambda msg: print(msg, file=sys.stderr, flush=True))
        self._clock = clock or __import__("time").monotonic
        self._env_extra = dict(env or {})
        self._codex_home = codex_home
        self._engine = engine_name
        if transport_id not in ("codex-cli", "codex-vscode"):
            raise ValueError("unsupported Codex transport")
        self.transport_id = transport_id
        self._client_name = client_name
        self._client_version = client_version
        self._request_timeout = request_timeout
        self._approval_timeout = approval_timeout
        self._turn_timeout = turn_timeout
        self._mutation_guard: MutationGuard | None = None
        repo_root = Path(__file__).resolve().parents[4]
        self._test_context_error: RuntimeError | None = None
        try:
            self._test_context = resolve_inherited_test_context(repo_root)
        except RuntimeError as error:
            if lease_path is None:
                raise
            self._test_context = None
            self._test_context_error = error
        if lease_path is None:
            lease_path = (
                self._test_context.root / "runtime" / "orchestration" / "codex-leases.json"
                if self._test_context is not None
                else RUNTIME_DIR / "codex-leases.json"
            )
        self._lease = _LeaseRegistry(lease_path)
        orchestration_root = repo_root / "kaizen_components" / "orchestration"
        self._hook_script = Path(hook_script) if hook_script else orchestration_root / "codex_hook_shim.py"
        self._scrubber_script = orchestration_root / "vendor_env_scrub.py"
        self._schema_capabilities = dict(schema_capabilities) if schema_capabilities is not None else None
        self._runtime_dir: Path | None = None
        self._runtime_home: Path | None = None
        self._runtime_temp: Path | None = None
        self._runtime_test_context: TestRunContext | None = None

        self._child: children.OwnedChild | None = None
        self._rpc: _JsonRpcClient | None = None
        self._nonce = __import__("secrets").token_hex(8)
        self._hook_gate_id = __import__("secrets").token_hex(24)
        self._closing = False
        self._disconnected = False
        self._capture_lock = threading.RLock()
        self._capture_sequence = 0
        self._capture_root_id = "codex-app-server-" + uuid.uuid4().hex
        self._capture_failure: str | None = None

        # Version gate state.
        self.user_agent: str | None = None
        self.server_version: tuple[int, int, int] | None = None
        self.observe_only = False

        # Session/thread/turn state. Span bookkeeping is touched by BOTH the client thread (start_turn/
        # interrupt/kill) and the reader thread (turn/started, item/*, turn/completed notifications), so
        # a lock guards it and open/close emission is IDEMPOTENT (dedupe via the *_opened / *_closed
        # sets) -- the wire ordering vs the request-result return is a race, and either side may emit an
        # open/close first.
        self.session_id: str | None = None       # bound C1 session id (for record_ask), if any
        self.thread_id: str | None = None
        self.vendor_session_root_id: str | None = None
        self.current_epoch = 0
        self._span_lock = threading.RLock()
        self._active_turn: str | None = None
        self._turn_opened: set[str] = set()       # turn ids that already emitted `turn open`
        self._turn_closed: set[str] = set()       # turn ids that already emitted a terminal marker
        self._open_items: set[str] = set()        # item ids with an open (unclosed) child span
        self._item_details: dict[str, dict[str, Any]] = {}
        self._leased_thread: str | None = None

        # H2.3 logical-conversation state. One connection + thread remains alive until close/kill.
        # Terminal notifications can arrive before turn/start's result returns, so rendezvous state is
        # keyed by vendor turn id and retained until run_turn consumes it.
        self._turn_condition = threading.Condition(self._span_lock)
        self._turn_terminal: dict[str, dict[str, Any]] = {}
        self._turn_final_text: dict[str, str] = {}
        self._turn_partial_text: dict[str, str] = {}
        self._profile: dict[str, Any] = {}
        self._effective_profile: dict[str, Any] = {}
        self._policy_snapshot: policy.PolicySnapshot | None = None
        self._runtime_models: list[dict[str, Any]] = []
        self._runtime_config: dict[str, Any] = {}
        self._runtime_readiness: dict[str, Any] = {"status": UNMEASURED}
        self._pre_tool_hook_registered = False
        self._post_tool_hook_registered = False
        self._last_attestation: dict[str, Any] | None = None
        self._recovery_required = False
        self._boundary: dict[str, Any] = {}
        self._opened = False

        # Callbacks (on_event / on_approval).
        self._event_cb: Callable[[dict[str, Any]], None] | None = None
        self._approval_cb: Callable[[dict[str, Any]], str] | None = None
        self._approval_broker_cb: ApprovalBrokerCallback | None = None

    # --- capabilities --------------------------------------------------------------------------

    @property
    def sandbox_mode(self) -> str:
        """The MEASURED sandbox summary (ARC-065), derived only from the readiness probe result.

        Two states, because only two are ever evidenced: the probe measured a ready sandbox, or it did
        not. It is deliberately NOT inferred from ``os.name`` -- and it reads ``unmeasured`` until
        ``_probe_runtime_catalog`` runs, which is after ``start_session``. ``containment_status`` is the
        full report; this label is a lossy summary of one field of it."""
        return "vendor-sandboxed" if self._runtime_readiness.get("status") == "ready" else UNMEASURED

    def containment_status(self) -> dict[str, Any]:
        """The ARC-065 containment report: measured runtime state, or the exact string ``unmeasured``.

        Every field is a measurement taken by this adapter -- the readiness probe result, the boundary
        actually selected for the thread/turn, and the live hook registration read back from the
        app-server. No field is inferred from the platform, from history, or from what was requested.
        ``post_tool_use_hook.supported`` reads ``None`` until a schema probe runs; ``last_attestation``
        reads ``None`` until the daemon publishes one through ``record_attestation``.

        ``mutation_capable`` here is the EFFECTIVE value, not the selected boundary: once an attestation
        mismatch has made the run recovery-required, every mutation is refused, and reporting the
        boundary's ambition instead of the daemon's behaviour would be exactly the aspirational label
        ARC-065 forbids. The ``mutation_capable`` property keeps meaning the selected boundary, because
        the open-time containment preconditions are decided against the boundary.

        What ``post_tool_use_hook`` is NOT: it runs after the vendor has already acted, so it detects a
        containment fault and stops the next one -- it cannot undo the effect it observed, and it is not
        ToolGateway parity for a path the vendor sandbox executes on its own."""
        turn_sandbox = self._boundary.get("turn_sandbox") or {}
        bounded_reads = turn_sandbox.get("readOnlyAccess") or turn_sandbox.get("access") or {}
        schema = self._schema_capabilities or {}
        return {
            "sandbox_readiness": dict(self._runtime_readiness),
            "sandbox_mode": self.sandbox_mode,
            "turn_policy": self._boundary.get("thread_sandbox") or UNMEASURED,
            "network_access": turn_sandbox.get("networkAccess"),
            "read_roots": list(bounded_reads.get("readableRoots") or []),
            "write_roots": list(turn_sandbox.get("writableRoots") or []),
            "pre_tool_use_hook": {
                "supported": schema.get("pre_tool_command_hook"),
                "registered": self._pre_tool_hook_registered,
            },
            "post_tool_use_hook": {
                "supported": schema.get("post_tool_command_hook"),
                "registered": self._post_tool_hook_registered,
            },
            "last_attestation": self._last_attestation,
            "recovery_required": self._recovery_required,
            "mutation_capable": self.mutation_capable and not self._recovery_required,
        }

    def record_attestation(self, record: Mapping[str, Any]) -> None:
        """Publish one bounded post-action attestation the daemon classified (ARC-065 sentence 1).

        The adapter never sees hook traffic -- the shim reaches the daemon directly -- so the last
        attestation is pushed here rather than measured locally, and ``containment_status`` stays the
        single ARC-065 report instead of splitting across two surfaces.

        Recovery-required LATCHES: it is set here and never cleared, because ARC-065 blocks "until owner
        reconciliation" and a later clean attestation is not owner reconciliation. The authoritative
        state is the daemon's durable writer lease; this copy makes the report truthful and refuses the
        mutation-capable continuation locally even if the daemon could not be reached."""
        self._last_attestation = dict(record)
        if record.get("recovery_required"):
            self._recovery_required = True

    @property
    def active_turn_id(self) -> str | None:
        with self._span_lock:
            return self._active_turn

    @property
    def hook_registration(self) -> dict[str, str]:
        """Opaque registration material the supervisor binds to this session's immutable snapshot.

        The gate id is not an approval secret: the authenticated daemon token remains the transport
        credential. It prevents one driven session from asking the daemon to evaluate against another
        session's snapshot.
        """
        return {
            "gate_id": self._hook_gate_id,
            "profile_hash": self._policy_snapshot.profile_hash if self._policy_snapshot else "",
        }

    @property
    def effective_profile(self) -> dict[str, Any]:
        return dict(self._effective_profile)

    def capabilities(self) -> dict[str, Any]:
        """Capability report. ``sandbox_mode`` and ``containment`` carry MEASURED containment state
        (ARC-065) and read ``unmeasured`` until the readiness probe runs; ``orchestrate`` flips false
        once the version gate has put the adapter in observe-only."""
        permission_modes = (
            permission_modes_for_capabilities(
                self._schema_capabilities,
                runtime_readiness=self._runtime_readiness,
            )
            if self._schema_capabilities is not None and not self.observe_only
            else []
        )
        return {
            "containment": self.containment_status(),
            "engine": self._engine,
            "session": True,
            "turn": True,
            "steer": True,
            "approval": True,
            "subagent": True,
            "resume": True,
            "sandbox_mode": self.sandbox_mode,
            "orchestrate": not self.observe_only,
            "version_floor": ".".join(str(x) for x in VERSION_FLOOR),
            "server_version": ".".join(str(x) for x in self.server_version) if self.server_version else None,
            "models": [dict(model) for model in self._runtime_models],
            "permission_modes": permission_modes,
            "auth_modes": list(SUPPORTED_AUTH_MODES),
        }

    # --- lifecycle: spawn + handshake + version gate -------------------------------------------

    def _test_runtime_context(self) -> TestRunContext | None:
        """Return the constructor-pinned test authority, or replay its fail-closed validation error."""
        if self._test_context_error is not None:
            raise RuntimeError(str(self._test_context_error)) from self._test_context_error
        return self._test_context

    def _schema_runtime_dir(self) -> Path:
        """Project the schema probe into the inherited run without creating its parent."""
        context = self._test_runtime_context()
        if context is None:
            return RUNTIME_DIR
        return context.root / "runtime" / "orchestration" / "schema-probe"

    def _create_private_runtime(self, cwd: str | None) -> None:
        """Create one bounded off-system-drive workspace runtime for CODEX_HOME and temp variables."""
        if self._runtime_dir is not None:
            return
        workspace = Path(cwd or Path.cwd()).resolve()
        if _is_system_drive(workspace):
            raise CodexAdapterError(
                DENIED_POLICY_GATE_UNAVAILABLE,
                required_action="Codex driven runtime must be inside an off-system-drive workspace",
            )
        test_context = self._test_runtime_context()
        if test_context is not None and self._codex_home is None:
            runtime = allocate_test_component(test_context, "runtime", "codex-driving-")
            try:
                home = runtime / "codex-home"
                temp = runtime / "tmp"
                home.mkdir(exist_ok=False)
                temp.mkdir(exist_ok=False)
            except BaseException:
                cleanup_test_component(test_context, runtime)
                raise
            self._runtime_dir = runtime
            self._runtime_home = home
            self._runtime_temp = temp
            self._runtime_test_context = test_context
            return
        default_parent = workspace / "AI" / "runtime" / "orchestration" / "runtime" / "codex-driving"
        parent = Path(self._codex_home).resolve() if self._codex_home else default_parent
        try:
            parent.relative_to(workspace)
        except ValueError as error:
            raise CodexAdapterError(
                DENIED_POLICY_GATE_UNAVAILABLE,
                required_action="CODEX_HOME runtime base must remain inside the active workspace",
            ) from error
        runtime = parent / __import__("uuid").uuid4().hex
        home = runtime / "codex-home"
        temp = runtime / "tmp"
        home.mkdir(parents=True, exist_ok=False)
        temp.mkdir(parents=True, exist_ok=False)
        self._runtime_dir = runtime
        self._runtime_home = home
        self._runtime_temp = temp

    def _stop_runtime(self) -> list[str]:
        """Remove only the verified bounded runtime; return non-secret cleanup error codes."""
        runtime = self._runtime_dir
        if runtime is None:
            return []
        test_context = self._runtime_test_context
        if test_context is not None:
            try:
                cleanup_test_component(test_context, runtime)
            except (OSError, RuntimeError) as error:
                self._log(f"codex runtime cleanup failed ({type(error).__name__})")
                return ["runtime_remove_failed"]
            self._runtime_dir = None
            self._runtime_home = None
            self._runtime_temp = None
            self._runtime_test_context = None
            return []
        workspace = Path(self._policy_snapshot.workspace_root if self._policy_snapshot else Path.cwd()).resolve()
        expected = workspace / "AI" / "runtime" / "orchestration" / "runtime" / "codex-driving"
        if self._codex_home:
            expected = Path(self._codex_home).resolve()
        try:
            resolved = runtime.resolve()
            resolved.relative_to(expected.resolve())
        except (OSError, ValueError):
            return ["runtime_outside_boundary"]
        try:
            shutil.rmtree(resolved)
        except OSError as error:
            self._log(f"codex runtime cleanup failed ({type(error).__name__})")
            return ["runtime_remove_failed"]
        if resolved.exists():
            return ["runtime_still_present"]
        self._runtime_dir = None
        self._runtime_home = None
        self._runtime_temp = None
        self._runtime_test_context = None
        return []

    def _compose_child_env(self, profile: Mapping[str, Any] | None) -> dict[str, str]:
        """Build the one child environment immediately before spawn.

        Both vendor keys are always removed first. Subscription mode relies only on Codex's installed
        login; API-key mode reads the owner file at this last possible point and injects OPENAI_API_KEY
        into this child only. The token is never retained on the adapter.
        """
        child_env = children.compose_child_env()
        child_env.update(self._env_extra)
        credential_path = self._env_extra.get(API_KEY_FILE_ENV) or os.environ.get(API_KEY_FILE_ENV)
        for key in _SENSITIVE_ENV:
            child_env.pop(key, None)
        auth_mode = str((profile or {}).get("auth_mode") or "")
        if auth_mode == "api-key":
            child_env["OPENAI_API_KEY"] = load_api_key_file(credential_path)
        if self._runtime_home is None or self._runtime_temp is None:
            raise CodexAdapterError(
                DENIED_POLICY_GATE_UNAVAILABLE,
                required_action="create the private Codex runtime before spawning app-server",
            )
        if auth_mode == "api-key":
            # api-key: fully private sealed CODEX_HOME (no ambient login reachable).
            child_env["CODEX_HOME"] = str(self._runtime_home)
        else:
            # subscription: installed Codex login. Restore ambient identity behind any vendor-runtime
            # masks; the thread/turn sandbox+approval config stays the boundary regardless of CODEX_HOME.
            for key in _SUBSCRIPTION_IDENTITY_ENV:
                child_env.pop(key, None)
                ambient = os.environ.get(key)
                if ambient:
                    child_env[key] = ambient
        for name in ("TEMP", "TMP", "TMPDIR", "SQLITE_TMPDIR"):
            child_env[name] = str(self._runtime_temp)
        return child_env

    def start_session(self, cwd: str | None = None, profile: Mapping[str, Any] | None = None) -> dict[str, Any]:
        """Spawn the OWNED app-server child, run initialize/initialized, and enforce the version floor.

        Returns a session-ref dict (userAgent, server_version, observe_only). Below the floor or an
        unparseable userAgent => observe-only (recorded), and every orchestrate verb subsequently
        refuses; the observe APIs still function. Emits a ``session open`` recorder event carrying the
        measured sandbox_mode -- which reads ``unmeasured`` here, because the readiness probe runs in
        ``_probe_runtime_catalog`` AFTER this method returns (ARC-065: report what was measured)."""
        self._create_private_runtime(cwd)
        child_env = self._compose_child_env(profile)
        self._closing = False
        self._disconnected = False
        self._capture_failure = None
        # An explicit command has already crossed the supervisor's executable-validation boundary and
        # must remain byte-for-byte argv-identical. Only the legacy default resolves through PATH/PATHEXT.
        cmd = list(self._cmd) if self._cmd_is_explicit else [
            shutil.which(self._cmd[0]) or self._cmd[0], *self._cmd[1:],
        ]
        self._child = self._spawner(
            cmd, cwd=cwd, env=child_env,
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        )
        self._rpc = _JsonRpcClient(
            self._child,
            on_notification=self._handle_notification,
            on_server_request=self._handle_server_request,
            on_wire=self._capture_wire,
            on_gap=self._capture_gap,
            on_disconnect=self._handle_disconnect,
            logger=self._log,
            request_timeout=self._request_timeout,
        )
        self._rpc.start()
        # NEVER optional: codex logs verbosely to child stderr (a line per skill/session event). An
        # undrained stderr pipe fills (~64KB) and wedges the child MID-REQUEST -- live thread/start
        # hung exactly this way in the M4 live leg (the fake writes too little stderr to catch it).
        threading.Thread(target=self._drain_stderr, name="codex-stderr", daemon=True).start()

        result = self._rpc.request(
            "initialize",
            {
                "clientInfo": {"name": self._client_name, "version": self._client_version},
                "capabilities": {"experimentalApi": True},
            },
        )
        self.user_agent = result.get("userAgent")
        self.server_version = parse_user_agent_version(self.user_agent)
        # Complete the handshake regardless (so observe-mode reads still work over a live channel).
        self._rpc.notify("initialized")

        if self.server_version is None or self.server_version < VERSION_FLOOR:
            self.observe_only = True
            self._log(
                f"codex version gate: userAgent={self.user_agent!r} parsed={self.server_version} "
                f"floor={VERSION_FLOOR} -> OBSERVE-ONLY"
            )

        self._emit(
            "session", "open",
            correlation_id=self.thread_id or "session",
            summary="codex app-server session started",
            payload={
                "engine": self._engine,
                "user_agent": self.user_agent,
                "server_version": list(self.server_version) if self.server_version else None,
                "observe_only": self.observe_only,
                "sandbox_mode": self.sandbox_mode,
                "codex_home_isolated": self._runtime_home is not None,
                "temp_isolated": self._runtime_temp is not None,
            },
        )
        return {
            "status": "OK",
            "user_agent": self.user_agent,
            "server_version": list(self.server_version) if self.server_version else None,
            "observe_only": self.observe_only,
            "sandbox_mode": self.sandbox_mode,
        }

    def _drain_stderr(self) -> None:
        """Boundedly drain non-chat stderr without persisting possible credentials or vendor diagnostics."""
        child = self._child
        if child is None or child.process.stderr is None:
            return
        count = 0
        total = 0
        stream_text = child.process.stderr
        stream = getattr(stream_text, "buffer", stream_text)
        try:
            while True:
                line_limit = _public_value("MAX_RPC_LINE_BYTES", MAX_RPC_LINE_BYTES)
                line = stream.readline(line_limit + 1)
                if line in ("", b""):
                    break
                raw = line if isinstance(line, bytes) else line.encode("utf-8")
                if len(raw) > line_limit:
                    self._capture_gap("stderr_line_limit_exceeded")
                    child.kill_tree()
                    break
                total += len(raw)
                if total > MAX_CODEX_STDERR_BYTES:
                    self._capture_gap("stderr_payload_limit_exceeded")
                    child.kill_tree()
                    break
                count += 1
        except CodexAdapterError:
            try:
                child.kill_tree()
            except Exception:
                pass
        except (ValueError, OSError):
            if not self._closing:
                try:
                    self._capture_gap("stderr_read_failed")
                except CodexAdapterError:
                    pass
                try:
                    child.kill_tree()
                except Exception:
                    pass
        if count:
            try:
                self._capture_gap("vendor_stderr_withheld_by_credential_boundary")
            except CodexAdapterError:
                pass
            self._log(f"codex stderr suppressed ({count} lines)")

    def bind_session(self, session_id: str | None) -> None:
        """Bind a C1 ``agent_sessions`` id so ``ask`` decisions persist via the engine's record_ask.
        An unbound adapter cannot surface interactive asks; C4 persistence is mandatory before UI open."""
        self.session_id = session_id

    def _require_orchestrate(self, verb: str) -> None:
        if self.observe_only:
            raise CodexAdapterError(
                DENIED_CODEX_VERSION,
                verb=verb,
                user_agent=self.user_agent,
                server_version=list(self.server_version) if self.server_version else None,
                floor=list(VERSION_FLOOR),
                required_action="upgrade codex-cli to >= 0.130.0; adapter is observe-only",
            )

    # --- H2.3 common adapter contract ----------------------------------------------------------

    def _assert_schema_safety(self, capabilities: Mapping[str, Any]) -> None:
        """Refuse an installed build that cannot carry the H2.3 boundary.

        The PostToolUse leg is scoped to the SELECTED boundary (ARC-065 sentence 2): a build without
        post-action attestation loses the mutation-capable path and keeps Plan/Ask, rather than being
        silently downgraded or refused outright."""
        missing = list(capabilities.get("missing_methods") or [])
        if missing:
            raise CodexAdapterError(
                DENIED_POLICY_GATE_UNAVAILABLE,
                missing_methods=sorted(str(method) for method in missing),
                required_action="upgrade Codex to an app-server build exposing the complete H2.3 method surface",
            )
        if not capabilities.get("pre_tool_command_hook"):
            raise CodexAdapterError(
                DENIED_POLICY_GATE_UNAVAILABLE,
                required_action="upgrade Codex to a build with session-flag PreToolUse command hooks",
            )
        if not capabilities.get("bounded_read_access"):
            raise CodexAdapterError(
                DENIED_POLICY_GATE_UNAVAILABLE,
                read_only_fields=list(capabilities.get("read_only_fields") or []),
                workspace_write_fields=list(capabilities.get("workspace_write_fields") or []),
                required_action=(
                    "upgrade Codex to a build whose SandboxPolicy supports bounded outside-workspace reads "
                    "(readOnly.access + workspaceWrite.readOnlyAccess); PreToolUse is defense-in-depth only"
                ),
            )
        if not capabilities.get("post_tool_command_hook") and self.mutation_capable:
            raise CodexAdapterError(
                DENIED_POLICY_GATE_UNAVAILABLE,
                mutation_capable=True,
                required_action=(
                    "drive Codex in plan or ask; a mutation-capable turn requires a build with "
                    "session-flag PostToolUse command hooks for post-action attestation"
                ),
            )

    @property
    def mutation_capable(self) -> bool:
        """Whether the boundary SELECTED for this session admits a workspace write."""
        return self._boundary.get("thread_sandbox") == "workspace-write"

    def _measure_sandbox_readiness(self) -> dict[str, Any]:
        """Measure sandbox readiness; never infer it (ARC-065).

        Where the platform exposes no readiness probe the result is the ``unmeasured`` sentinel rather
        than a claim about a control nothing checked. A probe that answers with a non-object, a missing
        status, or the reserved sentinel is ``malformed`` -- a measured failure, not an absent
        measurement, so it denies rather than degrading to the weaker unmeasured rule."""
        if not sandbox_readiness_probe_exists():
            return {"status": UNMEASURED, "detail": "no sandbox readiness probe exists on this platform"}
        result = self._rpc.request("windowsSandbox/readiness", {})
        if not isinstance(result, Mapping):
            return {"status": "malformed"}
        status = result.get("status")
        if not isinstance(status, str) or status in ("", UNMEASURED):
            return {"status": "malformed"}
        return dict(result)

    def _assert_sandbox_containment(self) -> None:
        """ARC-065: an unavailable containment control makes the mutation-capable path unavailable.

        Decided on the MEASUREMENT and the selected boundary, never on ``os.name``. ``ready`` admits
        every path. Any other measured status denies every path -- a probe that ran and reported a
        failure is stronger evidence than no probe, and this is the landed Windows rule unchanged.
        ``unmeasured`` denies only the mutation-capable path, and REFUSES it rather than silently
        downgrading it to read-only."""
        status = str(self._runtime_readiness.get("status") or UNMEASURED)
        if status == "ready":
            return
        mutation_capable = self.mutation_capable
        if status == UNMEASURED and not mutation_capable:
            return
        raise CodexAdapterError(
            DENIED_POLICY_GATE_UNAVAILABLE,
            sandbox_readiness=status,
            mutation_capable=mutation_capable,
            required_action=(
                "drive Codex in plan or ask; a mutation-capable turn requires a measured ready sandbox"
                if status == UNMEASURED
                else "configure/update the Codex sandbox before driving a session"
            ),
        )

    def _probe_runtime_catalog(self) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        if self._rpc is None:
            raise RuntimeError("codex app-server is not connected")
        model_result = self._rpc.request("model/list", {"includeHidden": True})
        config_result = self._rpc.request("config/read", {"includeLayers": False})
        self._runtime_readiness = self._measure_sandbox_readiness()
        self._assert_sandbox_containment()
        raw_models = model_result.get("data") if isinstance(model_result, Mapping) else None
        models: list[dict[str, Any]] = []
        for entry in raw_models if isinstance(raw_models, list) else []:
            if not isinstance(entry, Mapping):
                continue
            model_id = entry.get("id") or entry.get("model")
            if not isinstance(model_id, str) or not model_id:
                continue
            efforts: list[str] = []
            for option in entry.get("supportedReasoningEfforts") or []:
                if isinstance(option, Mapping) and isinstance(option.get("reasoningEffort"), str):
                    efforts.append(str(option["reasoningEffort"]))
                elif isinstance(option, str):
                    efforts.append(option)
            models.append({
                "id": model_id,
                "label": str(entry.get("displayName") or model_id),
                "reasoning_efforts": efforts,
                "default_effort": entry.get("defaultReasoningEffort"),
                "is_default": bool(entry.get("isDefault")),
            })
        config = config_result.get("config") if isinstance(config_result, Mapping) else {}
        return models, dict(config) if isinstance(config, Mapping) else {}

