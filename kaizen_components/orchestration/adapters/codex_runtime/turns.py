"""Bounded CodexAdapter implementation fragment."""

from __future__ import annotations

from typing import Any, TYPE_CHECKING

from kaizen_components.json_text import json_text
from kaizen_components.language_text import word
from ..codex_support import (
    CODEX_CHILD_EXITED,
    CODEX_FINAL_MESSAGE_MISSING,
    CODEX_PROTOCOL_ERROR,
    CODEX_TURN_TIMEOUT,
    DENIED_POLICY_GATE_UNAVAILABLE,
    DENIED_PROFILE_MISMATCH,
    DENIED_PROFILE_UNSUPPORTED,
    DENIED_PROVIDER_IO_PERSISTENCE,
    DENIED_THREAD_LEASED,
    SUPPORTED_AUTH_MODES,
    SUPPORTED_PERMISSION_MODES,
    CodexAdapterError,
    Mapping,
    _GRANULAR_APPROVAL_POLICY,
    _turn_result,
    json,
    neutralize_at_refs,
    os,
    policy,
    permission_modes_for_capabilities,
)
from ..codex_schema_probe import schema_capabilities_from_installed

if TYPE_CHECKING:
    from kaizen_components.orchestration.adapters.codex_shared import CodexAdapterShared
else:
    CodexAdapterShared = object


class CodexAdapterTurnsPart(CodexAdapterShared):

    def _boundary_for_mode(self, permission_mode: str) -> dict[str, Any]:
        if permission_mode not in SUPPORTED_PERMISSION_MODES:
            raise CodexAdapterError(
                DENIED_PROFILE_UNSUPPORTED,
                field="permission_mode",
                permission_mode=permission_mode,
                supported=list(SUPPORTED_PERMISSION_MODES),
                required_action=(
                    word('runtime.orchestration.adapters.required_action.codex_full_unavailable_because')
                ),
            )
        snapshot = self._policy_snapshot
        workspace = snapshot.workspace_root if snapshot else None
        readable_roots = [workspace] if workspace else []
        read_access = {
            "type": "restricted",
            "includePlatformDefaults": True,
            "readableRoots": readable_roots,
        }
        if permission_mode in ("plan", "ask"):
            return {
                "thread_sandbox": "read-only",
                "turn_sandbox": {"type": "readOnly", "access": read_access, "networkAccess": False},
                "approval_policy": json.loads(json_text(_GRANULAR_APPROVAL_POLICY)),
            }
        writable = []
        for root in ([workspace] if workspace else []) + list(snapshot.designated_write_roots if snapshot else ()):
            if root and root not in writable:
                writable.append(root)
        return {
            "thread_sandbox": "workspace-write",
            "turn_sandbox": {
                "type": "workspaceWrite",
                "writableRoots": writable,
                "readOnlyAccess": read_access,
                "networkAccess": False,
                "excludeSlashTmp": True,
                "excludeTmpdirEnvVar": True,
            },
            "approval_policy": json.loads(json_text(_GRANULAR_APPROVAL_POLICY)),
        }

    def open(self, profile: Mapping[str, Any], policy_snapshot: policy.PolicySnapshot) -> dict[str, Any]:
        """Open one persistent app-server connection and one thread without submitting a prompt."""
        if self._opened:
            return {"status": "OK", "thread_id": self.thread_id, "profile": self.effective_profile}
        if not isinstance(profile, Mapping):
            raise CodexAdapterError(DENIED_PROFILE_UNSUPPORTED, required_action=word('runtime.orchestration.adapters.required_action.profile_object'))
        permission_mode = str(profile.get("permission_mode") or "plan")
        auth_mode = str(profile.get("auth_mode") or "subscription")
        if auth_mode not in SUPPORTED_AUTH_MODES:
            raise CodexAdapterError(
                DENIED_PROFILE_UNSUPPORTED,
                field="auth_mode",
                auth_mode=auth_mode,
                supported=list(SUPPORTED_AUTH_MODES),
                required_action=word('runtime.orchestration.adapters.required_action.codex_auth_mode_subscription'),
            )
        if not isinstance(policy_snapshot, policy.PolicySnapshot) or policy_snapshot.engine != self._engine:
            raise CodexAdapterError(
                DENIED_PROFILE_UNSUPPORTED,
                field="policy_snapshot",
                required_action=word('runtime.orchestration.adapters.required_action.open_codex_immutable_policysnapshot'),
            )
        self._policy_snapshot = policy_snapshot
        self.policy_engine = policy_snapshot.build_engine()
        self._profile = {
            "model": profile.get("model"),
            "reasoning_effort": profile.get("reasoning_effort"),
            "permission_mode": permission_mode,
            "auth_mode": auth_mode,
        }
        self._boundary = self._boundary_for_mode(permission_mode)
        try:
            schema_caps = self._schema_capabilities
            if schema_caps is None:
                schema_caps = schema_capabilities_from_installed(
                    self._cmd,
                    runtime_dir=self._schema_runtime_dir(),
                )
                self._schema_capabilities = dict(schema_caps)
            self._assert_schema_safety(schema_caps)
            statically_admitted = permission_modes_for_capabilities(schema_caps)
            if permission_mode not in statically_admitted:
                raise CodexAdapterError(
                    DENIED_PROFILE_UNSUPPORTED,
                    field="permission_mode",
                    permission_mode=permission_mode,
                    supported=statically_admitted,
                    required_action=word('runtime.orchestration.adapters.required_action.choose_permission_mode_admitted_measured'),
                )
            self.start_session(cwd=policy_snapshot.workspace_root, profile=self._profile)
            self._require_orchestrate("open")
            self._runtime_models, self._runtime_config = self._probe_runtime_catalog()
            runtime_admitted = permission_modes_for_capabilities(
                schema_caps,
                runtime_readiness=self._runtime_readiness,
            )
            if permission_mode not in runtime_admitted:
                raise CodexAdapterError(
                    DENIED_POLICY_GATE_UNAVAILABLE,
                    permission_mode=permission_mode,
                    supported=runtime_admitted,
                    required_action=word('runtime.orchestration.adapters.required_action.choose_permission_mode_admitted'),
                )

            requested_model = self._profile.get("model")
            requested_effort = self._profile.get("reasoning_effort")
            selected = next((m for m in self._runtime_models if m["id"] == requested_model), None)
            if requested_model is not None and selected is None:
                raise CodexAdapterError(
                    DENIED_PROFILE_UNSUPPORTED,
                    field="model",
                    model=requested_model,
                    supported=[entry["id"] for entry in self._runtime_models],
                    required_action=word('runtime.orchestration.adapters.required_action.choose_model_advertised_list'),
                )
            if selected is not None and requested_effort is not None and requested_effort not in selected["reasoning_efforts"]:
                raise CodexAdapterError(
                    DENIED_PROFILE_UNSUPPORTED,
                    field="reasoning_effort",
                    model=requested_model,
                    supported=selected["reasoning_efforts"],
                    required_action=word('runtime.orchestration.adapters.required_action.choose_reasoning_effort_advertised'),
                )
            config: dict[str, Any] = {}
            if requested_effort is not None:
                config["model_reasoning_effort"] = requested_effort
            thread = self.start_thread(
                cwd=policy_snapshot.workspace_root,
                approval_policy=self._boundary["approval_policy"],
                sandbox=self._boundary["thread_sandbox"],
                model=requested_model if isinstance(requested_model, str) else None,
                config=config,
                ephemeral=True,
            )
            effective_model = thread.get("model")
            effective_effort = thread.get("reasoning_effort")
            if requested_model is not None and effective_model != requested_model:
                raise CodexAdapterError(
                    DENIED_PROFILE_MISMATCH,
                    field="model",
                    requested=requested_model,
                    effective=effective_model,
                    required_action=word('runtime.orchestration.adapters.required_action.start_new_conversation_vendor'),
                )
            if requested_effort is not None and effective_effort != requested_effort:
                raise CodexAdapterError(
                    DENIED_PROFILE_MISMATCH,
                    field="reasoning_effort",
                    requested=requested_effort,
                    effective=effective_effort,
                    required_action=word('runtime.orchestration.adapters.required_action.start_new_conversation_vendor_effective'),
                )
            self._effective_profile = {
                "model": effective_model,
                "reasoning_effort": effective_effort,
                "permission_mode": permission_mode,
                "auth_mode": auth_mode,
                "requested_model": requested_model,
                "requested_reasoning_effort": requested_effort,
            }
            self._opened = True
            return {
                "status": "OK",
                "thread_id": self.thread_id,
                "profile": self.effective_profile,
            }
        except CodexAdapterError:
            self.kill()
            raise
        except Exception as error:  # noqa: BLE001 (startup failures are safe structured denials)
            self.kill()
            raise CodexAdapterError(
                DENIED_POLICY_GATE_UNAVAILABLE,
                error_type=type(error).__name__,
                required_action=word('runtime.orchestration.adapters.required_action.repair_codex_app_server'),
            ) from error

    def run_turn(self, prompt: str) -> Any:
        """Submit one turn and block until its matching terminal notification arrives."""
        if not self._opened or self._rpc is None or self.thread_id is None:
            return _turn_result("FAILED", error_code=CODEX_PROTOCOL_ERROR, fatal=True)
        if self.active_turn_id is not None:
            return _turn_result("FAILED", error_code="DENIED_TURN_IN_PROGRESS", fatal=False)
        overrides = {
            "model": self._effective_profile.get("model"),
            "effort": self._effective_profile.get("reasoning_effort"),
            "approvalPolicy": self._boundary.get("approval_policy"),
            "sandboxPolicy": self._boundary.get("turn_sandbox"),
        }
        try:
            started = self.start_turn(prompt, overrides=overrides)
            turn_id = started.get("turn_id")
            if not isinstance(turn_id, str) or not turn_id:
                self.kill()
                return _turn_result("FAILED", error_code=CODEX_PROTOCOL_ERROR, fatal=True)
        except Exception as error:  # noqa: BLE001 (normalize transport rejection into TurnResult)
            code = error.code if isinstance(error, CodexAdapterError) else type(error).__name__
            if code == DENIED_PROVIDER_IO_PERSISTENCE:
                self.kill()
                return _turn_result("FAILED", error_code=code, fatal=True)
            fatal = self._child is None or self._child.poll() is not None
            return _turn_result("FAILED", error_code=code, fatal=fatal)

        deadline = self._clock() + self._turn_timeout
        with self._turn_condition:
            while turn_id not in self._turn_terminal and not self._disconnected:
                remaining = deadline - self._clock()
                if remaining <= 0:
                    break
                self._turn_condition.wait(remaining)
            terminal = self._turn_terminal.pop(turn_id, None)
            final_text = self._turn_final_text.pop(turn_id, None)
            partial_text = self._turn_partial_text.pop(turn_id, None)
            disconnected = self._disconnected
        if terminal is None:
            self.kill()
            return _turn_result(
                "FAILED",
                vendor_turn_id=turn_id,
                error_code=self._capture_failure or (CODEX_CHILD_EXITED if disconnected else CODEX_TURN_TIMEOUT),
                fatal=True,
                partial_text=partial_text,
            )
        status = terminal.get("status")
        if status == "interrupted":
            return _turn_result("CANCELED", vendor_turn_id=turn_id, fatal=False, partial_text=partial_text)
        if status != "completed":
            error = terminal.get("error")
            code = error.get("codexErrorInfo") if isinstance(error, Mapping) else None
            return _turn_result(
                "FAILED",
                vendor_turn_id=turn_id,
                error_code=str(code or "CODEX_TURN_FAILED"),
                fatal=False,
                partial_text=partial_text,
            )
        if not isinstance(final_text, str):
            self.kill()
            return _turn_result(
                "FAILED",
                vendor_turn_id=turn_id,
                error_code=CODEX_FINAL_MESSAGE_MISSING,
                fatal=True,
                partial_text=partial_text,
            )
        return _turn_result("OK", vendor_turn_id=turn_id, final_text=final_text, fatal=False)

    # --- thread / turn / steer / interrupt -----------------------------------------------------

    def start_thread(
        self,
        *,
        cwd: str | None = None,
        approval_policy: Any = "untrusted",
        sandbox: str = "read-only",
        model: str | None = None,
        config: Mapping[str, Any] | None = None,
        ephemeral: bool = True,
    ) -> dict[str, Any]:
        """thread/start -> a controlled thread. Default ``ephemeral=True`` (opt into persistence
        explicitly) so a default thread leaves no shared rollout for a second controller to corrupt.
        ``config`` is the ONLY sanctioned per-spawn override (never ~/.codex/config.toml). Records a
        ``session open`` ledger event with vendor_thread_id + vendor_session_root_id (forks keep root)."""
        self._require_orchestrate("thread/start")
        params: dict[str, Any] = {
            "cwd": cwd,
            "approvalPolicy": approval_policy,
            "sandbox": sandbox,
            "ephemeral": ephemeral,
        }
        if model:
            params["model"] = model
        if config:
            params["config"] = dict(config)
        result = self._open_rpc().request("thread/start", {k: v for k, v in params.items() if v is not None})
        thread = result.get("thread") or {}
        self.thread_id = thread.get("id")
        self.vendor_session_root_id = thread.get("sessionId") or self.thread_id
        persisted = not bool(thread.get("ephemeral", ephemeral))
        # Take the single-controller lease for this thread (detect-and-refuse guards resume()).
        if self.thread_id:
            owner, _reclaimed = self._lease.acquire(self.thread_id, os.getpid(), self._nonce)
            if owner is not None:
                raise CodexAdapterError(
                    DENIED_THREAD_LEASED,
                    thread_id=self.thread_id,
                    owner_pid=owner.get("pid"),
                    required_action=word('runtime.orchestration.adapters.required_action.another_live_controller_owns'),
                )
            self._leased_thread = self.thread_id
        self._emit(
            "session", "open",
            correlation_id=self.thread_id or "thread",
            summary="codex thread started",
            payload={
                "vendor_thread_id": self.thread_id,
                "vendor_session_root_id": self.vendor_session_root_id,
                "persisted": persisted,
                "ephemeral": bool(thread.get("ephemeral", ephemeral)),
                "path": thread.get("path"),
            },
        )
        return {
            "status": "OK",
            "thread_id": self.thread_id,
            "vendor_session_root_id": self.vendor_session_root_id,
            "persisted": persisted,
            "model": result.get("model"),
            "reasoning_effort": result.get("reasoningEffort"),
            "approval_policy": result.get("approvalPolicy"),
            "sandbox": result.get("sandbox"),
        }

    def _open_turn(self, turn_id: str) -> None:
        """Emit ``turn open`` exactly once for ``turn_id`` (idempotent across the start_turn result and
        the turn/started notification, whichever wins the race)."""
        with self._span_lock:
            # A fast fake/vendor may complete the turn before turn/start's response wakes the caller.
            # Never resurrect that already-terminal turn when start_turn processes the late response.
            if turn_id in self._turn_closed:
                return
            self._active_turn = turn_id
            if turn_id in self._turn_opened:
                return
            self._turn_opened.add(turn_id)
        self._emit("turn", "open", correlation_id=turn_id, summary="codex turn started",
                   payload={"turn_id": turn_id, "thread_id": self.thread_id})

    def _close_turn(self, turn_id: str, marker: str, *, status: str | None) -> None:
        """Emit a terminal turn marker exactly once for ``turn_id`` (idempotent). Also clears
        ``_active_turn`` when it was this turn."""
        with self._span_lock:
            if turn_id in self._turn_closed:
                return
            self._turn_closed.add(turn_id)
            if self._active_turn == turn_id:
                self._active_turn = None
        self._emit("turn", marker, correlation_id=turn_id, summary=f"codex turn {status or marker}",
                   payload={"turn_id": turn_id, "status": status})

    def start_turn(self, prompt: str, overrides: Mapping[str, Any] | None = None) -> dict[str, Any]:
        """turn/start {threadId, input:[{type:text,text:prompt}], ...overrides} -> a turn span. Records
        a ``turn open`` ledger event keyed by the turn id (idempotent: the turn/started notification may
        emit it first over the reader thread)."""
        self._require_orchestrate("turn/start")
        if self.thread_id is None:
            raise CodexAdapterError("DENIED_NO_THREAD", required_action=word('runtime.orchestration.adapters.required_action.start_thread_turn'))
        params: dict[str, Any] = {
            "threadId": self.thread_id,
            "input": [{"type": "text", "text": neutralize_at_refs(prompt)}],
        }
        for key in ("model", "cwd", "sandboxPolicy", "approvalPolicy", "effort"):
            if overrides and overrides.get(key) is not None:
                params[key] = overrides[key]
        result = self._open_rpc().request("turn/start", params)
        turn = result.get("turn") or {}
        turn_id = turn.get("id")
        if turn_id:
            self._open_turn(turn_id)
        return {"status": "OK", "turn_id": turn_id}

    def steer(self, *args: str, model: str | None = None, cwd: str | None = None,
              sandbox: str | None = None) -> dict[str, Any]:
        """turn/steer is APPEND-ONLY and needs ``expectedTurnId`` (P-B). A model/cwd/sandbox
        CHANGE cannot be steered, it REQUIRES a fresh turn/start; enforced here in code (REFUSE steer
        with DENIED_STEER_REQUIRES_NEW_TURN, never silently sent)."""
        self._require_orchestrate("turn/steer")
        if len(args) == 1:
            turn, msg = self.active_turn_id, args[0]
        elif len(args) == 2:
            turn, msg = args
        else:
            raise TypeError("steer expects text or turn_id, text")
        if not turn:
            raise CodexAdapterError("DENIED_NO_ACTIVE_TURN", required_action=word('runtime.orchestration.adapters.required_action.steer_turn_active'))
        if model is not None or cwd is not None or sandbox is not None:
            raise CodexAdapterError(
                "DENIED_STEER_REQUIRES_NEW_TURN",
                changed=[k for k, v in (("model", model), ("cwd", cwd), ("sandbox", sandbox)) if v is not None],
                required_action=word('runtime.orchestration.adapters.required_action.model_cwd_sandbox_changes'),
            )
        result = self._open_rpc().request(
            "turn/steer",
            {"threadId": self.thread_id, "expectedTurnId": turn,
             "input": [{"type": "text", "text": neutralize_at_refs(msg)}]},
        )
        return {"status": "OK", "turn_id": turn, "result": result}

    def interrupt(self, turn: str | None = None) -> dict[str, Any]:
        """turn/interrupt {threadId, turnId} -> ``{}`` ack, then turn/completed(interrupted). Per the
        P-B caveat the in-flight command ITEM emits NO terminal event, so this synthesizes a
        ``close_canceled`` for the turn AND for every still-open child item span, then returns to idle."""
        self._require_orchestrate("turn/interrupt")
        if self.thread_id is None:
            raise CodexAdapterError("DENIED_NO_THREAD", required_action=word('runtime.orchestration.adapters.required_action.thread_interrupt'))
        turn = turn or self.active_turn_id
        if not turn:
            raise CodexAdapterError("DENIED_NO_ACTIVE_TURN", required_action=word('runtime.orchestration.adapters.required_action.interrupt_turn_active'))
        self._open_rpc().request("turn/interrupt", {"threadId": self.thread_id, "turnId": turn})
        # turn/completed(interrupted) may also arrive over the notification stream; close idempotently
        # here so the caller gets a synchronous, deterministic result and no span is left open.
        self._close_turn_canceled(turn, reason="interrupt")
        return {"status": "OK", "turn_id": turn, "interrupted": True}

    def _synthesize_item_closes(self, reason: str) -> None:
        # Synthesize close_canceled for every open child item span (P-B 2e: no per-item terminal on
        # interrupt/kill). Lock-guarded snapshot-and-clear so the reader thread cannot double-close.
        """(confirmed) synthesizes close_canceled for every open child item span on interrupt/kill (P-B 2e); lock-guarded snapshot-and-clear so the reader thread cannot double-close."""
        with self._span_lock:
            open_items = sorted(self._open_items)
            self._open_items.clear()
        for item_id in open_items:
            self._emit(
                "subagent", "close_canceled",
                correlation_id=item_id,
                summary=f"child item span synthesized-closed ({reason})",
                payload={"item_id": item_id, "reason": reason, "synthesized": True},
            )

