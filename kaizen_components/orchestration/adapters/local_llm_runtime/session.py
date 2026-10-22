"""Bounded LocalLLMAdapter implementation fragment."""

from __future__ import annotations

from typing import Any, Callable, Sequence, TYPE_CHECKING

from kaizen_components.language_text import word
from ..local_llm_support import (
    CANONICAL_TOOL_NAMES,
    DENIED_ATTACHMENT_INVALID,
    DENIED_ATTACHMENT_UNSUPPORTED,
    DENIED_CLOSED,
    DENIED_MODEL_CAPABILITY_UNAVAILABLE,
    DENIED_NO_RESUME,
    DENIED_SESSION_NOT_IDLE,
    DENIED_TOOL_GATEWAY_UNAVAILABLE,
    LOCAL_BACKEND_FLAGS,
    LOCAL_PROVIDER_TARGETS,
    LocalLLMAdapterError,
    LocalModelIOBinder,
    Mapping,
    Path,
    ToolSpec,
    _CANONICAL_TOOL_PROMPT,
    _IMAGE_MAX_BYTES,
    _IMAGE_MAX_COUNT,
    _IMAGE_MEDIA_TYPES,
    _MAX_HISTORY_MESSAGES,
    base64,
    children,
    deque,
    hashlib,
    os,
    policy,
    sys,
    threading,
    uuid,
)

if TYPE_CHECKING:
    from kaizen_components.orchestration.adapters import ApprovalBrokerCallback, MutationGuard
    from kaizen_components.orchestration.adapters.local_llm_shared import LocalLLMAdapterShared
else:
    LocalLLMAdapterShared = object


class LocalLLMAdapterSessionPart(LocalLLMAdapterShared):
    """A local model as a governed EngineAdapter with Kaizen owning the whole loop.

    Collaborators are injected (codex.CodexAdapter parity): ``chat_provider`` (the "engine", a
    callable, NOT a child process; default built lazily by :func:`default_chat_provider`), ``tools``
    (the trusted registry; default :func:`build_default_tools` needs a workspace root, so with no tools
    injected the registry is empty and every intent is unknown-tool), ``recorder`` (callable(event_dict),,
    tests capture in-memory; NO hard-wired DB writes), ``logger`` (default stderr; stdout stays
    pristine), ``clock``, and ``id_factory`` (deterministic ids in tests). Records use
    ``agent_type='other'`` (no native session type).
    """

    def __init__(
        self,
        policy_engine: policy.PolicyEngine,
        *,
        chat_provider: Callable[..., dict[str, Any]] | None = None,
        tools: Mapping[str, ToolSpec] | None = None,
        recorder: Callable[[dict[str, Any]], None] | None = None,
        logger: Callable[[str], None] | None = None,
        clock: Callable[[], float] | None = None,
        id_factory: Callable[[str], str] | None = None,
        engine_name: str = "local-llm",
        model: str | None = None,
        max_turns: int = 8,
        approval_timeout: float = 30.0,
        workspace_root: str | Path | None = None,
        data_root: str | Path | None = None,
        tool_spawner: Callable[..., children.OwnedChild] | None = None,
        gateway_factory: Callable[..., Any] | None = None,
        apply_recovery_callback_factory: Callable[
            [], Callable[[Mapping[str, Any] | None], bool] | None
        ] | None = None,
        workspace_path_authority: Any | None = None,
        provider_target_id: str | None = None,
        transport_id: str | None = None,
        backend_flags: Mapping[str, bool] | None = None,
        reasoning_effort: str | None = None,
        machine_rules_context: str = "",
    ) -> None:
        """Configure bounded turns/history, approval timing, tool/gateway seams, and workspace authority."""
        target_identity = LOCAL_PROVIDER_TARGETS.get(provider_target_id or "")
        if (
            (provider_target_id is None) != (transport_id is None)
            or (target_identity is not None and target_identity[0] != transport_id)
            or (provider_target_id is not None and target_identity is None)
        ):
            raise LocalLLMAdapterError(
                "DENIED_PROVIDER_TARGET_MISMATCH",
                required_action=word('runtime.orchestration.adapters.required_action.construct_adapter_exact_ollama'),
            )
        self.policy_engine = policy_engine
        self._chat_provider = chat_provider
        self._tools: dict[str, ToolSpec] = dict(tools or {})
        self._recorder = recorder or (lambda _event: None)
        self._log = logger or (lambda msg: print(msg, file=sys.stderr, flush=True))
        self._clock = clock or __import__("time").monotonic
        self._id_factory = id_factory or (lambda prefix: f"{prefix}-{uuid.uuid4().hex[:12]}")
        self._engine = engine_name
        self._model = model
        self._max_turns = max_turns
        self._approval_timeout = approval_timeout
        self._workspace_root = Path(os.path.abspath(workspace_root)) if workspace_root is not None else None
        # The project data root whose runtime folder holds the tool gateway's process home; the source
        # workspace never gains one.
        self._data_root = Path(os.path.abspath(data_root)) if data_root is not None else None
        self._tool_spawner = tool_spawner or children.spawn_owned
        self._gateway_factory = gateway_factory
        self._apply_recovery_callback_factory = apply_recovery_callback_factory
        self._workspace_path_authority = workspace_path_authority
        self._provider_target_id = provider_target_id
        self._transport_id = transport_id
        self._gateway_mode = self._workspace_root is not None and tools is None
        if backend_flags is None:
            # Compatibility for direct/injected adapters; production Supervisor construction always
            # supplies the exact selected-model flags frozen by EXT-241.
            self._backend_flags = {
                "completion": True,
                "thinking": False,
                "tools": True,
                "vision": False,
            }
        elif set(backend_flags) != set(LOCAL_BACKEND_FLAGS) \
                or any(type(backend_flags[name]) is not bool for name in LOCAL_BACKEND_FLAGS):
            raise LocalLLMAdapterError(
                DENIED_MODEL_CAPABILITY_UNAVAILABLE,
                required_action=word('runtime.orchestration.adapters.required_action.refresh_model_capabilities_select'),
            )
        else:
            self._backend_flags = {name: backend_flags[name] for name in LOCAL_BACKEND_FLAGS}
        self._native_tools_enabled = backend_flags is not None \
            and self._gateway_mode and self._backend_flags["tools"]
        if reasoning_effort is not None and (
            not isinstance(reasoning_effort, str) or not reasoning_effort
            or not self._backend_flags["thinking"]
        ):
            raise LocalLLMAdapterError(
                DENIED_MODEL_CAPABILITY_UNAVAILABLE,
                capability="thinking",
                required_action=word('runtime.orchestration.adapters.required_action.select_thinking_capable_model'),
            )
        self._reasoning_effort = reasoning_effort
        if not isinstance(machine_rules_context, str):
            raise ValueError("machine_rules_context must be the published machine instruction string")
        self._machine_rules_context = machine_rules_context
        self._gateway: Any = None
        self._gateway_failure: dict[str, Any] | None = None
        self._mutation_guard: MutationGuard | None = None
        self._approval_cb: Callable[[dict[str, Any]], str] | None = None
        self._approval_broker_cb: ApprovalBrokerCallback | None = None
        self._delta_cb: Callable[[dict[str, Any]], None] | None = None
        self._model_io: LocalModelIOBinder | None = None
        self._post_apply_failure: dict[str, Any] | None = None
        self._workspace_recovery_paths: tuple[str, ...] = ()

        # Session/epoch/turn state. Span bookkeeping is touched by the loop thread (start_turn) AND by
        # kill()/interrupt() off another thread, so a lock guards it and open/close emission is
        # IDEMPOTENT (dedupe via the *_opened / *_closed sets), kill() vs the loop-thread's own later
        # close is a race, and either may fire the terminal marker first (codex.py parity).
        self.session_id: str | None = None       # bound Kaizen session id (for record_ask), if any
        self.session_cwd: str | None = None
        self.current_epoch = 0
        self._span_lock = threading.RLock()
        self._active_turn: str | None = None
        self._turn_opened: set[str] = set()       # turn ids that already emitted `turn open`
        self._turn_closed: set[str] = set()       # turn ids that already emitted a terminal marker

        # Steer queue + interrupt flag (thread-safe; drained/checked at the top of each loop iteration).
        # Both are PER-TURN: start_turn clears them so a prior turn's interrupt/steer never poisons the
        # next turn. kill() is the only permanent stop (_killed).
        self._steer_lock = threading.Lock()
        self._steer_queue: deque[str] = deque()
        self._interrupt = threading.Event()
        # Interrupt acceptance/clear race: the supervisor opens the gate at turn reservation; an interrupt
        # accepted while the reserved turn has not reached start_turn yet is recorded pending so it
        # survives the per-turn hygiene clear (or is settled truthfully on a pre-launch rollback).
        self._interrupt_gate_open = False
        self._interrupt_pending = False
        self._killed = False
        self._opened = False
        self._closed = False

        # Logical-conversation memory. Only accepted user messages and COMPLETE final assistant
        # messages survive into later turns; transient JSON/tool-loop chatter is scoped to its turn.
        self._history_lock = threading.RLock()
        self._history: list[dict[str, str]] = []
        self._attachment_lock = threading.RLock()
        self._next_turn_artifacts: list[dict[str, Any]] = []

    def seed_history(self, messages: list[dict[str, str]]) -> None:
        """Daemon-restart continuation: rebuild the logical-conversation memory of a FRESH adapter from
        the durable chat_message events (the DB is the source of truth; the RAM history is a cache).
        Refused once any turn has produced history of its own."""
        with self._history_lock:
            if self._history:
                raise LocalLLMAdapterError(
                    DENIED_SESSION_NOT_IDLE,
                    required_action=word('runtime.orchestration.adapters.required_action.seed_history_seeds_fresh'),
                )
            self._history = [
                {"role": str(m.get("role", "")), "content": str(m.get("content", ""))}
                for m in messages
                if m.get("role") in ("user", "assistant") and m.get("content")
            ][-_MAX_HISTORY_MESSAGES:]
            if self._history and self._history[0]["role"] == "assistant":
                self._history.pop(0)

    # --- capabilities --------------------------------------------------------------------------

    def capabilities(self) -> dict[str, Any]:
        """Static capability report. No vendor binary exists, so there is NO version gate (contrast
        codex): the shims name what Kaizen simulates (resume none, steer inject-next-iteration,
        subagent kaizen-simulated) and sandbox_mode is ``none-kaizen-gated`` (the policy chokepoint is
        the only gate; no OS/vendor sandbox is involved)."""
        return {
            "engine": self._engine,
            "agent_type": "other",
            "session": True,
            "turn": True,
            "steer": "inject-next-iteration",
            "approval": True,
            "subagent": "kaizen-simulated",
            "resume": False,
            "sandbox_mode": "none-kaizen-gated",
            "orchestrate": True,
            "max_turns": self._max_turns,
            "controlled_tools": self._gateway_mode and self._backend_flags["tools"],
            "process_execution": self._gateway_mode and self._backend_flags["tools"],
            "tools": list(CANONICAL_TOOL_NAMES)
            if self._gateway_mode and self._backend_flags["tools"] else list(self._tools),
            "backend_flags": dict(self._backend_flags),
        }

    # --- lifecycle -----------------------------------------------------------------------------

    def start_session(self, cwd: str | None = None, profile: Mapping[str, Any] | None = None) -> dict[str, Any]:
        """Open a Kaizen-owned session (no vendor handshake, there is no child). Records the cwd for
        RequestedAction.raw['cwd'] on later tool gates and emits a ``session open`` event carrying
        ``agent_type='other'`` (local models have no native session type)."""
        with self._span_lock:
            if self._killed or self._closed:
                raise LocalLLMAdapterError(
                    DENIED_CLOSED,
                    required_action=word('runtime.orchestration.adapters.required_action.closed_local_llm_adapter'),
                )
            self.session_cwd = cwd
            self._opened = True
        self._emit(
            "session", "open",
            correlation_id=self.session_id or self._engine,
            summary="local-llm session started",
            payload={
                "engine": self._engine,
                "agent_type": "other",
                "model": self._model,
                "sandbox_mode": "none-kaizen-gated",
                "max_turns": self._max_turns,
                **({"provider_target_id": self._provider_target_id}
                   if self._provider_target_id is not None else {}),
                **({"transport_id": self._transport_id} if self._transport_id is not None else {}),
            },
        )
        result = {
            "status": "OK",
            "session_ref": self.session_id or self._engine,
            "agent_type": "other",
            "model": self._model,
            "sandbox_mode": "none-kaizen-gated",
            "max_turns": self._max_turns,
        }
        if self._provider_target_id is not None:
            result["provider_target_id"] = self._provider_target_id
            result["transport_id"] = self._transport_id
        return result

    def open(self, profile: Mapping[str, Any], policy_snapshot: Any) -> Mapping[str, Any]:
        """Open the logical adapter without submitting a prompt (the frozen turn contract).

        The immutable snapshot replaces any constructor-time policy engine and supplies the canonical
        workspace cwd. This is a pure local handshake: the provider is still resolved lazily by the first
        turn so importing/help/capability paths never initialize a backend.
        """

        if policy_snapshot is not None:
            self.policy_engine = policy.PolicyEngine.from_snapshot(policy_snapshot)
        for field, frozen in (
            ("provider_target_id", self._provider_target_id),
            ("transport_id", self._transport_id),
        ):
            supplied = profile.get(field)
            if supplied is not None and supplied != frozen:
                raise LocalLLMAdapterError(
                    "DENIED_PROVIDER_TARGET_MISMATCH",
                    field=field,
                    required_action=word('runtime.orchestration.adapters.required_action.start_new_conversation_local'),
                )
        supplied_flags = profile.get("backend_flags")
        if supplied_flags is not None and (
            not isinstance(supplied_flags, Mapping)
            or dict(supplied_flags) != self._backend_flags
        ):
            raise LocalLLMAdapterError(
                DENIED_MODEL_CAPABILITY_UNAVAILABLE,
                required_action=word('runtime.orchestration.adapters.required_action.start_new_conversation_selected'),
            )
        if profile.get("model") is not None:
            self._model = str(profile["model"])
        if self._gateway_mode:
            self._gateway = self._make_gateway(policy_snapshot)
            if self._gateway is None:
                raise LocalLLMAdapterError(
                    DENIED_TOOL_GATEWAY_UNAVAILABLE,
                    required_action=word('runtime.orchestration.adapters.required_action.repair_provider_neutral_tool'),
                )
        cwd = getattr(policy_snapshot, "workspace_root", None)
        return self.start_session(cwd=str(cwd) if cwd else None, profile=profile)

    def _make_gateway(self, snapshot: Any) -> Any:
        """Bind the canonical tools to the same frozen authority and daemon seams as Claude."""

        if self._workspace_root is None:
            return None
        if self._gateway_factory is not None:
            return self._gateway_factory(
                workspace_root=self._workspace_root,
                policy_snapshot=snapshot,
                spawner=self._tool_spawner,
                approval_timeout=self._approval_timeout,
            )
        try:
            from .. import local_llm as public_api
            from ...tool_gateway import TOOL_NAMES, ToolGateway

            if tuple(TOOL_NAMES) != CANONICAL_TOOL_NAMES:
                return None
            authority = snapshot.build_engine() if snapshot is not None and hasattr(snapshot, "build_engine") \
                else self.policy_engine
            return ToolGateway(
                self._workspace_root,
                data_root=self._data_root,
                decide=lambda action, epoch: authority.decide(action, current_epoch=epoch),
                approval_broker=lambda request: self._approval_broker_cb(request)
                if self._approval_broker_cb is not None else {
                    "decision": "denied",
                    "code": "ERROR_TOOL_APPROVAL_TRANSPORT",
                    "fatal": True,
                },
                mutation_guard=lambda action: self._mutation_guard(action)
                if self._mutation_guard is not None else {
                    "status": "DENIED",
                    "code": "DENIED_WORKSPACE_RECOVERY_REQUIRED",
                    "required_action": word('runtime.orchestration.adapters.required_action.bind_daemon_writer_lease'),
                },
                proposal_executor=public_api.WorkspaceProposalExecutor(
                    self._workspace_root,
                    path_authority=self._workspace_path_authority,
                ),
                recovery_callback_factory=self._apply_recovery_callback_factory,
                spawner=self._tool_spawner,
            )
        except (ImportError, TypeError, ValueError):
            return None

    def bind_session(self, session_id: str | None) -> None:
        """Bind a ``kaizen_agent_sessions`` id so ``ask`` decisions persist via the engine's record_ask
        (codex.bind_session parity). Optional, when unbound, an ask still surfaces through on_approval
        but is not DB-persisted here."""
        self.session_id = session_id

    def stage_attachment(self, content: bytes, *, media_type: str) -> dict[str, Any]:
        """Build one content-addressed in-memory image ref for the next provider turn only."""

        if not self._backend_flags["vision"]:
            raise LocalLLMAdapterError(
                DENIED_ATTACHMENT_UNSUPPORTED,
                required_action=word('runtime.orchestration.adapters.required_action.select_model_exact_backend_flags'),
            )
        if not isinstance(content, bytes) or not content or len(content) > _IMAGE_MAX_BYTES \
                or media_type not in _IMAGE_MEDIA_TYPES:
            raise LocalLLMAdapterError(
                DENIED_ATTACHMENT_INVALID,
                required_action=word('runtime.orchestration.adapters.required_action.use_png_jpeg_webp'),
            )
        digest = hashlib.sha256(content).hexdigest()
        encoded = base64.b64encode(content).decode("ascii")
        return {
            "media_type": media_type,
            "data_url": f"data:{media_type};base64,{encoded}",
            "sha256": digest,
            "bytes": len(content),
        }

    def set_next_turn_artifacts(self, attachments: Sequence[Mapping[str, Any]]) -> None:
        """Validate and freeze at most four worker refs without retaining any source path."""

        if isinstance(attachments, (str, bytes)) or len(attachments) > _IMAGE_MAX_COUNT:
            raise LocalLLMAdapterError(DENIED_ATTACHMENT_INVALID)
        validated: list[dict[str, Any]] = []
        for item in attachments:
            if not isinstance(item, Mapping) or set(item) != {"worker_ref"}:
                raise LocalLLMAdapterError(DENIED_ATTACHMENT_INVALID)
            ref = item.get("worker_ref")
            if not isinstance(ref, Mapping) or set(ref) != {"media_type", "data_url", "sha256", "bytes"}:
                raise LocalLLMAdapterError(DENIED_ATTACHMENT_INVALID)
            media_type = ref.get("media_type")
            data_url = ref.get("data_url")
            digest = ref.get("sha256")
            byte_count = ref.get("bytes")
            prefix = f"data:{media_type};base64," if media_type in _IMAGE_MEDIA_TYPES else ""
            if not prefix or not isinstance(data_url, str) or not data_url.startswith(prefix) \
                    or not isinstance(digest, str) or len(digest) != 64 \
                    or not isinstance(byte_count, int) or isinstance(byte_count, bool) \
                    or byte_count < 1 or byte_count > _IMAGE_MAX_BYTES:
                raise LocalLLMAdapterError(DENIED_ATTACHMENT_INVALID)
            try:
                decoded = base64.b64decode(data_url[len(prefix):], validate=True)
            except (ValueError, TypeError) as error:
                raise LocalLLMAdapterError(DENIED_ATTACHMENT_INVALID) from error
            if len(decoded) != byte_count or not hashlib.sha256(decoded).hexdigest() == digest:
                raise LocalLLMAdapterError(DENIED_ATTACHMENT_INVALID)
            validated.append({"media_type": media_type, "data_url": data_url,
                              "sha256": digest, "bytes": byte_count})
        with self._attachment_lock:
            self._next_turn_artifacts = validated

    def clear_next_turn_artifacts(self) -> None:
        """Reclaim every pending one-turn image reference."""

        with self._attachment_lock:
            self._next_turn_artifacts.clear()

    def _consume_next_turn_artifacts(self) -> list[dict[str, Any]]:
        """Atomically consume the one-turn image envelope before any provider resolution or call."""

        with self._attachment_lock:
            attachments = [dict(item) for item in self._next_turn_artifacts]
            self._next_turn_artifacts.clear()
        return attachments

    def bind_model_io(
        self,
        store: Any,
        agent_run_id: str,
        *,
        provider_io_store: Any | None = None,
    ) -> None:
        """Bind the model-I/O store/run authority pair (conversation_service.bind_model_io seam).

        Once bound, every turn persists its canonical query configuration, provider requests, and
        normalized completed responses through :class:`LocalModelIOBinder`; targeted Ollama and
        llama.cpp raw occurrences use ProviderIO before display, parsing, or reuse.
        The session id resolves lazily because bind_session may run after this binding.

        An identity-only binding (store None) leaves the durable
        journal unbound; turns run without exchange persistence.
        """
        if store is None:
            self._model_io = None
            return
        self._model_io = LocalModelIOBinder(
            store,
            agent_run_id=agent_run_id,
            session_id_getter=lambda: self.session_id,
            logger=self._log,
            provider_target_id=self._provider_target_id,
            transport_id=self._transport_id,
            provider_io_store=provider_io_store,
        )

    def resume(self, *_args: Any, **_kwargs: Any) -> None:
        """resume=none shim: a local model has no persisted session to resume, so this always refuses
        with DENIED_NO_RESUME (capabilities()['resume'] is False)."""
        raise LocalLLMAdapterError(
            DENIED_NO_RESUME,
            engine=self._engine,
            required_action=word('runtime.orchestration.adapters.required_action.local_llm_sessions_resumable'),
        )

    # --- system prompt (OUR trusted registry only, never model text) -------------------------

    def _system_prompt(self) -> str:
        """Build the SYSTEM prompt from the trusted tool registry, wire rules and frozen published machine context.
        Model output never supplies these instruction sources.
        The wire contract: reply with EXACTLY ONE JSON object, either a tool call or a final answer."""
        lines = [
            "You are a tool-using agent governed by Kaizen. On each turn reply with EXACTLY ONE JSON "
            "object and nothing else.",
            "To call a tool: {\"tool\": \"<name>\", \"args\": {...}}.",
            "To finish with an answer: {\"final\": \"<answer>\"}.",
            "Do not wrap the JSON in prose. Available tools:",
        ]
        if self._gateway_mode and self._backend_flags["tools"]:
            for name in CANONICAL_TOOL_NAMES:
                verb, hints, summary = _CANONICAL_TOOL_PROMPT[name]
                lines.append(f"- {name} (verb={verb}; args: {', '.join(hints)}): {summary}")
        elif self._tools and self._backend_flags["tools"]:
            for spec in self._tools.values():
                hint = ", ".join(spec.arg_hints) if spec.arg_hints else "(none)"
                lines.append(f"- {spec.name} (verb={spec.verb}; args: {hint}): {spec.summary}")
        else:
            lines.append("- (no tools available; reply with a final answer)")
        prompt = "\n".join(lines)
        if self._machine_rules_context:
            prompt += "\n\nMachine instructions\n\n" + self._machine_rules_context
        return prompt

    # --- turn loop -----------------------------------------------------------------------------
