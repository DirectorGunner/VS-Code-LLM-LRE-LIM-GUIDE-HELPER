"""Keep one AI supervisor for a controller lifetime: an admission decision before the first claim, then reviews of
batches of file results, each an explicitly contextualized ephemeral call recorded as a call row."""

from __future__ import annotations

from pathlib import Path
import threading
import time
from typing import Any, Callable

from kaizen_components.paths import shown_error, shown_path
from .. import campaign_layout
from ..database import records
from ..database.connection import DatabaseError, now
from ..runners.session_archive import CampaignCall
from ..settings import EngineSettings
from . import controller_transports
from .controller_decisions import ControllerDecisionError, HISTORY_LIMIT, prompt_for, validate


class ProviderController:
    """Decide at admission and on batches of results; never execute claims or verification.

    A failed call is recorded and raised, and a later review may call again. Only a call whose provider process
    could not be proven stopped refuses every later call, since another call could run beside it.
    """

    session_mode = "ephemeral"

    def __init__(self, campaign_root: Path, *, provider: str, controller_id: str, settings: EngineSettings,
                 campaign_id: str | None = None, database: Path | None = None,
                 on_lifecycle: Callable[[str], None] | None = None, model: str | None = None,
                 effort: str | None = None) -> None:
        """``model`` and ``effort`` replace the provider's controller model and effort when given, so a
        campaign's join can run this supervisor at another effort, or on another provider than its runners."""

        selected = settings.require_provider(provider)
        self.campaign_root = Path(campaign_root).resolve(strict=True)
        if (not self.campaign_root.is_dir() or type(controller_id) is not str or not controller_id
                or len(controller_id) > 256):
            raise ControllerDecisionError(
                "controller requires an existing campaign directory and bounded controller ID")
        self.provider, self.controller_id = provider, controller_id
        self.campaign_id = campaign_layout.campaign_id(self.campaign_root) if campaign_id is None else campaign_id
        self.database = database
        self.model = selected.controller_model if model is None else model
        self.effort = selected.controller_effort if effort is None else effort
        self.call_timeout = settings.call_timeout_seconds
        self.executable = controller_transports.executable_for(provider)
        self.on_lifecycle = on_lifecycle
        self.last_call_id: str | None = None
        # The latest call whose row the campaign database refused; its usage is missing from status.
        self.unrecorded_call: str | None = None
        self.scratch: Path | None = None
        self.closed = False
        self.cleanup_proven = True
        self.active_calls: int | None = 0
        self._provider_absent = True
        self._history: list[dict] = []
        self._lock = threading.Lock()
        self._cancel = threading.Event()

    def _notify(self, state: str, primary: BaseException | None = None) -> None:
        if self.on_lifecycle is not None:
            try:
                self.on_lifecycle(state)
            except BaseException as error:
                if primary is None:
                    raise
                primary.add_note(f"controller lifecycle publication failed: {shown_error(error)}")

    def _provider_lifecycle(self, state: str) -> None:
        self._provider_absent = state == "idle"
        self.active_calls = 1 if state == "active" else 0 if state == "idle" else None
        self._notify("error" if state == "unknown" else "working")

    def _record_call(self, stage: str, facts: dict, call: dict[str, Any], error: BaseException | None = None) -> None:
        """Record one supervisor call as a call row: its stage, decision, tokens, cost and archive."""

        usage = call.get("usage") or {}
        decision = call.get("decision") or {}
        reviewed = facts.get("results")
        detail: dict[str, Any] = {
            "stage": stage,
            "call_id": call["call_id"],
            "action": decision.get("action"),
            "reason": decision.get("reason"),
            "results": len(reviewed) if isinstance(reviewed, list) else None,
            "api_ms": usage.get("duration_api_ms"),
        }
        if error is not None:
            detail["error"] = f"{type(error).__name__}: {shown_error(error)}"[:400]
        cost = usage.get("total_cost_usd")
        records.add_call(
            None, self.campaign_id, "supervisor", outcome="answered" if error is None else "failed",
            controller_id=self.controller_id, model=self.model, effort=self.effort, started_at=call["began"],
            seconds=round(time.monotonic() - call["started"], 3),
            usage={
                "input_tokens": usage.get("input_tokens"),
                "output_tokens": usage.get("output_tokens"),
                "cache_read_tokens": usage.get("cache_read_input_tokens", usage.get("cached_input_tokens")),
                "cache_creation_tokens": usage.get("cache_creation_input_tokens"),
            },
            cost=None if isinstance(cost, bool) or not isinstance(cost, (int, float)) else float(cost),
            archive=call.get("archive"), detail=detail,
            path=self.database,
        )

    def decide(self, stage: str, facts: dict) -> dict[str, str]:
        """Return a validated decision only after the call and owned scratch cleanup succeed."""
        with self._lock:
            if self.closed or not self.cleanup_proven or self._cancel.is_set():
                raise ControllerDecisionError(
                    "controller is closed, cancelled or still holds an unproven call; investigate before another call"
                )
            call: dict[str, Any] = {}
            try:
                prompt = prompt_for(self.controller_id, stage, facts, self._history)
                self._notify("working")
                started, began = time.monotonic(), now()
                provider = "claude_code" if self.provider == "claude" else "codex"
                with CampaignCall(self.campaign_root, provider, f"controller:{self.controller_id}",
                                  f"controller-{stage}", prompt, self.model, self.effort) as saved:
                    self.last_call_id = saved.call_id
                    call.update(call_id=saved.call_id, started=started, began=began, archive=shown_path(saved.path))
                    decision, usage = controller_transports.invoke(self, prompt, saved)
                    call["usage"] = usage
                    if self._cancel.is_set():
                        raise ControllerDecisionError("controller call was cancelled; no decision admitted")
                    decision = validate(decision)
                    call["decision"] = decision
                    if not self.cleanup_proven:
                        raise ControllerDecisionError("controller provider cleanup has not been proven")
                    saved.finish([], {**usage, "role": "controller", "decision": decision,
                                      "seconds": round(time.monotonic() - started, 3),
                                      "session_mode": self.session_mode})
            except BaseException as error:
                if "call_id" in call:
                    try:
                        self._record_call(stage, facts, call, error)
                    except Exception as recording_error:  # noqa: BLE001 - the call's own failure is what is raised
                        self.unrecorded_call = call["call_id"]
                        error.add_note(f"controller call row was not recorded: {shown_error(recording_error)}")
                if getattr(error, "cleanup_unproven", False):
                    self.cleanup_proven = False
                self._notify("error", error)
                if isinstance(error, (KeyboardInterrupt, SystemExit, ControllerDecisionError)):
                    raise
                failure = ControllerDecisionError(
                    f"{self.provider} controller failed: {shown_error(error)}; call {self.last_call_id}"
                )
                setattr(failure, "cleanup_unproven", not self.cleanup_proven)
                raise failure from error
            try:
                self._record_call(stage, facts, call)
            except (DatabaseError, OSError):
                # The decision stands; only its accounting is missing, and status shows which call that was.
                self.unrecorded_call = call["call_id"]
            self._history.append({"stage": stage, "call_id": self.last_call_id, **decision})
            self._history[:] = self._history[-HISTORY_LIMIT:]
            self._notify("standby")
            return decision

    def cancel(self) -> None:
        """Request owned provider cancellation without waiting for the active decision lock."""
        self._cancel.set()

    def close(self) -> None:
        """Cancel an active call and refuse closure while its cleanup remains unproven."""
        self.cancel()
        with self._lock:
            if not self.cleanup_proven:
                error = ControllerDecisionError(
                    "controller cleanup remains unproven; retain ownership and inspect its call evidence")
                setattr(error, "cleanup_unproven", True)
                raise error
            self.closed = True


__all__ = ("ProviderController", "ControllerDecisionError")
