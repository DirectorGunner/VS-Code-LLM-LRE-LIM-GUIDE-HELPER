"""Bounded CodexAdapter implementation fragment."""

from __future__ import annotations

from typing import Any, TYPE_CHECKING

from kaizen_components.language_text import word
from ..codex_support import (
    DECISION_APPROVED,
    DECISION_DENIED,
    DENIED_USER_INPUT_ANSWER_REQUIRED,
    RUNTIME_CLEANUP_FAILED,
    BrokerApprovalResult,
    CodexAdapterError,
    Mapping,
    policy,
    resolve_broker_result,
    threading,
)

if TYPE_CHECKING:
    from kaizen_components.orchestration.adapters.codex_shared import CodexAdapterShared
else:
    CodexAdapterShared = object


class CodexAdapterApprovalsPart(CodexAdapterShared):

    @staticmethod
    def _choice_label(question: Mapping[str, Any], approved: bool) -> str | None:
        """(confirmed) selects an option label matching accept/decline intent (case-folded); returns None for free-text or when no matching label is found on the decline path."""
        options = question.get("options")
        labels = [str(option.get("label")) for option in options or []
                  if isinstance(option, Mapping) and isinstance(option.get("label"), str)]
        preferred = ("accept", "approve", "allow", "yes", "continue") if approved else (
            "decline", "deny", "reject", "no", "cancel")
        for needle in preferred:
            for label in labels:
                if needle in label.casefold():
                    return label
        return labels[0] if approved and labels else None

    def _answer_user_input(self, params: dict[str, Any]) -> dict[str, Any]:
        action = policy.RequestedAction(actor=self._actor(params), verb="tool", raw={"vendor": dict(params)})
        questions = listed if isinstance(listed := params.get("questions"), list) else []
        resolved = self._resolve_user_input_action(action, params, questions)
        approved = resolved.decision == DECISION_APPROVED
        free_text_ids = {
            str(question["id"])
            for question in questions
            if isinstance(question, Mapping)
            and isinstance(question.get("id"), str)
            and not self._question_has_choices(question)
        }
        explicit = self._explicit_user_answers(resolved.updated_input, free_text_ids) if approved else None
        if free_text_ids and explicit is None:
            approved = False
        answers: dict[str, Any] = {}
        for question in questions:
            if not isinstance(question, Mapping) or not isinstance(question.get("id"), str):
                continue
            question_id = str(question["id"])
            answer = self._choice_label(question, approved) if self._question_has_choices(question) else (
                explicit.get(question_id) if approved and explicit is not None else None
            )
            answers[question_id] = {"answers": [answer] if answer is not None else []}
        return {"answers": answers}

    @staticmethod
    def _question_has_choices(question: Mapping[str, Any]) -> bool:
        """Return whether a question exposes at least one labeled choice."""

        options = question.get("options")
        return isinstance(options, list) and any(
            isinstance(option, Mapping) and isinstance(option.get("label"), str)
            for option in options
        )

    @staticmethod
    def _explicit_user_answers(
        updated_input: Mapping[str, Any] | None,
        question_ids: set[str],
    ) -> dict[str, str] | None:
        """Validate exact broker-supplied free-text answers; binary approval alone is insufficient."""

        if not question_ids:
            return {}
        if not isinstance(updated_input, Mapping) or set(updated_input) != {"answers"}:
            return None
        raw_answers = updated_input.get("answers")
        if not isinstance(raw_answers, Mapping) or set(raw_answers) != question_ids:
            return None
        answers: dict[str, str] = {}
        for question_id, value in raw_answers.items():
            if (
                not isinstance(value, str)
                or not value.strip()
                or len(value.encode("utf-8")) > 64 * 1024
                or "\x00" in value
                or any(0xD800 <= ord(character) <= 0xDFFF for character in value)
            ):
                return None
            answers[str(question_id)] = value
        return answers

    def _resolve_user_input_action(
        self,
        action: policy.RequestedAction,
        params: Mapping[str, Any],
        questions: list[Any],
    ) -> BrokerApprovalResult:
        """Resolve user input while retaining explicit answer data from the typed approval broker."""

        decision = self.policy_engine.decide(action, self.current_epoch)
        item_id = params.get("itemId") or params.get("callId")
        base = {"request_type": "requestUserInput", "item_id": item_id}
        free_text_ids = {
            str(question["id"])
            for question in questions
            if isinstance(question, Mapping)
            and isinstance(question.get("id"), str)
            and not self._question_has_choices(question)
        }
        if decision.result == policy.ALLOW:
            if free_text_ids:
                self._emit(
                    "approval", "declined", correlation_id=decision.correlation_hash,
                    summary="requestUserInput requires explicit answer content",
                    payload={**base, "decision": DECISION_DENIED},
                    code=DENIED_USER_INPUT_ANSWER_REQUIRED,
                )
                return BrokerApprovalResult(DECISION_DENIED)
            self._emit(
                "approval", "resolved", correlation_id=decision.correlation_hash,
                summary="requestUserInput allowed by policy",
                payload={**base, "decision": DECISION_APPROVED, "rule_id": decision.rule_id},
                code=decision.rule_id,
            )
            return BrokerApprovalResult(DECISION_APPROVED)
        if decision.result == policy.DENY:
            self._emit(
                "approval", "declined", correlation_id=decision.correlation_hash,
                summary="requestUserInput denied by policy",
                payload={**base, "decision": DECISION_DENIED, "invariant_id": decision.invariant_id,
                         "rule_id": decision.rule_id},
                code=decision.invariant_id or decision.rule_id,
            )
            return BrokerApprovalResult(DECISION_DENIED)
        resolved = self._resolve_non_allow_result(
            decision,
            correlation_hint=item_id,
            approval_request={
                "request_type": "requestUserInput",
                "questions": [dict(question) for question in questions if isinstance(question, Mapping)],
            },
        )
        if (
            resolved.decision == DECISION_APPROVED
            and free_text_ids
            and self._explicit_user_answers(resolved.updated_input, free_text_ids) is None
        ):
            self._emit(
                "approval", "declined", correlation_id=decision.correlation_hash,
                summary="requestUserInput explicit answer missing or invalid",
                payload={**base, "decision": DECISION_DENIED},
                code=DENIED_USER_INPUT_ANSWER_REQUIRED,
            )
            return BrokerApprovalResult(DECISION_DENIED)
        if self._approval_broker_cb is None:
            self._emit(
                "approval", "resolved" if resolved.decision == DECISION_APPROVED else "declined",
                correlation_id=decision.correlation_hash,
                summary=f"requestUserInput resolved ({'approve' if resolved.decision == DECISION_APPROVED else 'deny'})",
                payload={**base, "decision": resolved.decision},
            )
        return resolved

    def _answer_mcp_elicitation(self, params: dict[str, Any]) -> dict[str, Any]:
        action = policy.RequestedAction(actor=self._actor(params), verb="net", raw={"vendor": dict(params)})
        approved = self._resolve_action(action, params, "mcpElicitation")
        # Never open a URL or invent required form data. Accept only a form whose required values all
        # have defaults; every other shape is a safe decline even after a binary UI approval.
        mode = params.get("mode")
        schema = params.get("requestedSchema")
        content: dict[str, Any] = {}
        if approved and mode in ("form", "openai/form") and isinstance(schema, Mapping):
            properties = declared if isinstance(declared := schema.get("properties"), Mapping) else {}
            required = named if isinstance(named := schema.get("required"), list) else []
            for key, definition in properties.items():
                if isinstance(definition, Mapping) and "default" in definition:
                    content[str(key)] = definition["default"]
            approved = all(str(key) in content for key in required)
        else:
            approved = False
        return {"action": "accept", "content": content} if approved else {"action": "decline"}

    def _resolve_non_allow_result(
        self,
        decision: policy.Decision,
        *,
        correlation_hint: Any = None,
        approval_request: Mapping[str, Any] | None = None,
    ) -> BrokerApprovalResult:
        """Resolve ASK through the typed broker or the legacy persisted binary approval path."""

        request = {
            "decision_hint": decision.result,
            "reason": decision.reason,
            "correlation_id": decision.correlation_hash,
            "item": correlation_hint,
        }
        if approval_request is not None:
            request.update(dict(approval_request))
        if decision.result == policy.ASK and self._approval_broker_cb is not None:
            return resolve_broker_result(self._approval_broker_cb, request)
        if not self.session_id:
            self._log("record_ask unavailable without a bound session; approval denied")
            return BrokerApprovalResult(DECISION_DENIED)
        try:
            persisted = self.policy_engine.record_ask(decision, self.session_id)
        except Exception as error:  # noqa: BLE001 (ask persistence must not break the reply path)
            self._log(f"record_ask failed ({type(error).__name__})")
            return BrokerApprovalResult(DECISION_DENIED)
        if not isinstance(persisted, Mapping) or persisted.get("status") != "OK":
            self._log("record_ask returned non-OK; approval denied")
            return BrokerApprovalResult(DECISION_DENIED)
        self._emit(
            "approval", "open", correlation_id=decision.correlation_hash,
            summary="codex action requires approval",
            payload={
                "decision_hint": decision.result,
                "reason": decision.reason,
                "item": correlation_hint,
            },
        )
        callback = self._approval_cb
        if callback is None:
            return BrokerApprovalResult(DECISION_DENIED)  # fail-closed: no human surface -> deny
        box: dict[str, str] = {}
        done = threading.Event()

        def _run() -> None:
            try:
                box["decision"] = callback(request)
            except Exception as error:  # noqa: BLE001 (resolver bug fails closed)
                self._log(f"on_approval resolver error ({type(error).__name__})")
                box["decision"] = DECISION_DENIED
            finally:
                done.set()

        threading.Thread(target=_run, name="codex-approval-resolver", daemon=True).start()
        if not done.wait(self._approval_timeout):
            self._log("approval resolver timed out -> deny (fail-closed)")
            return BrokerApprovalResult(DECISION_DENIED)
        normalized = DECISION_APPROVED if box.get("decision") == DECISION_APPROVED else DECISION_DENIED
        return BrokerApprovalResult(normalized)

    def _resolve_non_allow(self, decision: policy.Decision, *, correlation_hint: Any = None) -> str:
        """Compatibility wrapper returning only the typed ASK result's decision."""

        return self._resolve_non_allow_result(decision, correlation_hint=correlation_hint).decision

    # --- teardown ------------------------------------------------------------------------------

    def close(self) -> dict[str, Any]:
        """Close an idle logical conversation and reap its persistent app-server child."""
        if self.active_turn_id is not None:
            raise CodexAdapterError(
                "DENIED_SESSION_NOT_IDLE",
                required_action=word('runtime.orchestration.adapters.required_action.interrupt_kill_active_codex'),
            )
        result = self.kill()
        if result.get("status") != "OK":
            return {**result, "closed": False}
        return {"status": "OK", "closed": True, "termination_proven": True}

    def kill(self) -> dict[str, Any]:
        """Terminal teardown (every-exit-path-terminal). Stop the reader first (so it cannot race
        the synthesized closes), then reap the OWNED child tree before releasing its thread lease and
        runtime. A failed reap stays attached for an idempotent retry and is reported fail-closed."""
        self._closing = True
        self._opened = False
        cleanup_errors: list[str] = []
        rpc, self._rpc = self._rpc, None
        if rpc is not None:
            try:
                rpc.close()
            except Exception as error:  # noqa: BLE001 (continue to the owned-child hard stop)
                self._log(f"rpc close error ({type(error).__name__})")
                cleanup_errors.append("rpc_close_failed")

        termination_proven = True
        child = self._child
        if child is not None:
            try:
                child.kill_tree()
                termination_proven = child.poll() is not None
            except Exception as error:  # noqa: BLE001 (surface a bounded fail-closed result)
                self._log(f"child kill_tree error ({type(error).__name__})")
                termination_proven = False
            if termination_proven:
                # Close pipe streams only after death is proven. An unproven child stays attached so
                # a later kill can retry instead of discarding the only ownership handle.
                for stream in (child.process.stdin, child.process.stdout, child.process.stderr):
                    if stream is not None:
                        try:
                            stream.close()
                        except OSError:
                            pass
                self._child = None

        # Terminalize spans without claiming a failed termination was a completed kill.
        with self._span_lock:
            active_turn = self._active_turn
        close_reason = "killed" if termination_proven else "termination_unproven"
        if active_turn is not None:
            self._close_turn_canceled(active_turn, reason=close_reason)
        else:
            self._synthesize_item_closes(close_reason)

        if not termination_proven:
            with self._turn_condition:
                self._turn_condition.notify_all()
            return {
                "status": "ERROR",
                "code": RUNTIME_CLEANUP_FAILED,
                "cleanup_errors": cleanup_errors + ["child_termination_unproven"],
                "killed": False,
                "termination_proven": False,
            }

        if self._leased_thread is not None:
            try:
                self._lease.release(self._leased_thread, self._nonce)
            except Exception as error:  # noqa: BLE001 (preserve fail-closed lease state)
                self._log(f"thread lease release error ({type(error).__name__})")
                cleanup_errors.append("thread_lease_release_failed")
            else:
                self._leased_thread = None
        cleanup_errors.extend(self._stop_runtime())
        with self._turn_condition:
            self._turn_condition.notify_all()
        if cleanup_errors:
            return {
                "status": "ERROR",
                "code": RUNTIME_CLEANUP_FAILED,
                "cleanup_errors": cleanup_errors,
                "killed": True,
                "termination_proven": True,
            }
        return {"status": "OK", "killed": True, "termination_proven": True}

    # --- recorder ------------------------------------------------------------------------------

    def _emit(self, event_kind: str, marker: str, *, summary: str,
              correlation_id: str | None = None, payload: dict[str, Any] | None = None,
              code: str | None = None) -> None:
        """Emit one normalized recorder event {event_kind, marker, correlation_id, summary, payload}.
        The supervisor funnels these to the run, event, and finalize writes; tests capture them in a
        list. NEVER writes the DB
        here and NEVER prints to stdout (logging goes to the injected logger)."""
        event: dict[str, Any] = {
            "event_kind": event_kind,
            "marker": marker,
            "correlation_id": correlation_id,
            "summary": summary,
            "payload": payload or {},
        }
        if code:
            event["code"] = code
        try:
            self._recorder(event)
        except Exception as error:  # noqa: BLE001 (a recorder sink bug must not break the adapter)
            self._log(f"recorder sink error ({type(error).__name__})")


