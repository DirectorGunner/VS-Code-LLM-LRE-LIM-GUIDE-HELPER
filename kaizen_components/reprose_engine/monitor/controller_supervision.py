"""Admit a controller through its AI supervisor before the first claim, then review its file results in batches on
the supervisor's own thread.

The supervisor makes one admission decision before any worker claims; a pause, a stop or a failed call stops the
controller before work starts. After that, each file result reaches the controller's caller at once and is queued,
and the supervisor's thread reviews everything queued since its previous review in one call, so workers never wait
on it. A pause decision stops only this controller's claiming and ends it with ``controller-paused``. A failed review
is recorded, as the provider's call row and an event, and work continues: the next review, once new results arrive
and a short wait has passed, sees the failed batch again. A review the controller's own stop interrupts changes
nothing, so a stop always ends the controller with the stop's reason.
"""

from __future__ import annotations

import math
import threading
import time
from collections import Counter, deque
from typing import Any, Mapping, TYPE_CHECKING

from kaizen_components.json_text import json_text
from kaizen_components.language_text import word
from kaizen_components.paths import shown_error, shown_path
from ..campaign import configuration
from ..controllers.controller_decisions import (
    ControllerDecisionError, MAX_FACT_BYTES, MAX_REVIEW_RESULTS, validate,
)
from ..coordination import unit_passes
from ..database import tasks
from ..database import units
from ..database.connection import DatabaseError
from . import supervision_policy
from .controller_bounds import ControllerError

if TYPE_CHECKING:
    from kaizen_components.reprose_engine.monitor.campaign_controller_shared import ReproseControllerShared
else:
    ReproseControllerShared = object

# Results a review sees as this controller's recent outcomes.
RECENT_OUTCOME_WINDOW = 20
# How long the supervisor waits after a failed review before it reviews again, so a provider that keeps failing makes
# one call per wait rather than one per result.
REVIEW_RETRY_SECONDS = 60.0
# How long closing waits for a review or decision the stop cancelled to end.
REVIEW_JOIN_SECONDS = 30.0


class ControllerSupervisionError(ControllerError):
    """Stop this controller on its supervisor's pause, its stop or a failed admission, without retrying."""

    def __init__(self, reason: str, *, stop_reason: str = "controller-unavailable") -> None:
        super().__init__(reason)
        self.stop_reason = stop_reason


def make_provider_controller(root, **kwargs):
    from ..controllers.provider_controller import ProviderController

    return ProviderController(root, **kwargs)


def _result_facts(value: Mapping[str, Any]) -> dict[str, Any]:
    """Keep one result's deterministic outcome bounded, without handing verification authority to the model."""

    result: dict[str, Any] = {}
    for key in ("rel", "outcome", "worker_id", "task", "attempt_count", "verdicts", "set_aside", "retryable", "error",
                "repeated"):
        field = value.get(key)
        if type(field) in (bool, int) or type(field) is float and math.isfinite(field):
            result[key] = field
        elif isinstance(field, str):
            result[key] = field[:400]
    findings = value.get("findings")
    if isinstance(findings, list):
        result["findings"] = [str(item)[:200] for item in findings[:3]]
        result["findings_total"] = len(findings)
    review = value.get("review")
    if isinstance(review, list):
        result["review"] = [str(item)[:200] for item in review[:3]]
        result["review_total"] = len(review)
    judged = value.get("units")
    if isinstance(judged, Mapping):
        result["units"] = {str(key)[:40]: count for key, count in list(judged.items())[:8] if type(count) is int}
    runner = value.get("runner")
    if isinstance(runner, Mapping):
        # The runner's calls and repair rounds within the claim, and the codes its local checks refused.
        shown: dict[str, Any] = {key: runner[key] for key in ("calls", "repair_rounds")
                                 if type(runner.get(key)) is int}
        codes = runner.get("inner_codes")
        if isinstance(codes, Mapping):
            shown["inner_codes"] = {str(code)[:64]: count for code, count in list(codes.items())[:12]
                                    if type(count) is int}
        result["runner"] = shown
    return result


class ControllerSupervision(ReproseControllerShared):
    """Own the supervisor's decisions apart from worker calls: one admission, then batched reviews on its thread."""

    def _init_supervision(self, settings: Any) -> None:
        self._ai_settings = settings
        self._ai_controller: Any | None = None
        # One supervisor call at a time: the admission, then each review.
        self._ai_decision_lock = threading.Lock()
        self._ai_halted = threading.Event()
        self._ai_stop = threading.Event()
        self._ai_wake = threading.Event()
        self._ai_admitted = False
        # The newest results since the previous review, and how many arrived in all.
        self._ai_pending: deque[dict[str, Any]] = deque(maxlen=MAX_REVIEW_RESULTS)
        self._ai_pending_count = 0
        self._ai_pending_lock = threading.Lock()
        self._ai_reviewer: threading.Thread | None = None
        # The supervisor's provider is the controller's, by default the runner command's, with the model and
        # effort the controller's maker gave in place of the provider's controller settings.
        provider = self.controller_provider
        selected = settings.provider(provider) if provider is not None else None
        model, effort = self._controller_overrides
        self._ai_state = {
            "provider": provider,
            "model": (None if selected is None else selected.controller_model) if model is None else model,
            "effort": (None if selected is None else selected.controller_effort) if effort is None else effort,
            "status": "not-configured" if selected is None else "uninitialized",
            "settings_applied": False,
            "active_calls": 0,
            "last_call_id": None,
            "decision_count": 0,
            "last_action": None,
            "reason": "",
            "stop_reason": None,
            "failed_reviews": 0,
            "last_error": None,
            "unrecorded_call": None,
            "closed": False,
            # The guidance in force, the files retired and the batches that needed no call.
            "guidance": [],
            "retired": 0,
            "quiet_reviews": 0,
        }
        # Each rejected file's latest finding codes, so a review sees a rejection that repeats the previous one.
        self._ai_codes: dict[str, list[str]] = {}
        # Each active addendum's completed files without its codes since it was named, for the hold before a drop.
        self._ai_clean: dict[str, int] = {}

    def _publish_ai(self, **changes: Any) -> None:
        """Show the supervisor's standing in the controller's state and on its row. The standing is changed and
        written under the state lock, so two threads never write the row out of order."""

        with self._lock:
            self._ai_state.update(changes)
            effective = dict(self._state.get("effective_settings") or {})
            effective["controller_settings_applied"] = self._ai_state["settings_applied"]
            self._update(ai_controller=dict(self._ai_state), effective_settings=effective)

    def _ai_lifecycle(self, state: str) -> None:
        controller = self._ai_controller
        active = 0 if controller is None else controller.active_calls
        self._publish_ai(status=state, active_calls=active,
                         last_call_id=None if controller is None else controller.last_call_id)

    def _controller_facts(
        self, stage: str, results: list[dict[str, Any]] | None = None, *, total: int = 0,
    ) -> dict[str, Any]:
        """The bounded campaign evidence one supervisor call sees.

        Admission sees the campaign's standing as the controller's caller supplied it. A review sees its batch of
        results, each with its file's task state, and this controller's recent outcomes; when the facts would pass
        the provider's byte bound, the batch's oldest results are left out and counted.
        """

        campaign = configuration.load_campaign(self.root)
        with self._lock:
            effective = self._state.get("effective_settings") or {}
            snapshot = dict(self._ai_campaign_facts)
            facts: dict[str, Any] = {
                "stage": stage,
                "campaign": shown_path(self.root),
                "campaign_id": self.campaign_id,
                "controller_id": self.controller_id,
                "provider": self.provider,
                "workers": self.workers,
                "runner_model": effective.get("runner_model"),
                "runner_effort": effective.get("runner_effort"),
                "active_claim_count": len(self._state.get("active_claims") or []),
                "authoring_mode": campaign.raw.get("authoring_mode", "file"),
                "content_profile": campaign.raw.get("content_profile"),
                "objective": "Reprose assigned narrative spans while preserving content and deterministic acceptance.",
                "deterministic_admission_valid": True,
            }
        policy: dict[str, Any] = {
            "guidance_available": supervision_policy.guidance_available(campaign.content_catalog),
            "guidance_active": supervision_policy.active_guidance(
                self.campaign_id, campaign.content_catalog, self.database),
            "guidance_at_admission": supervision_policy.admission_guidance(
                campaign.content_catalog, campaign.raw.get("content_profile")),
        }
        policy["guidance_hold"] = supervision_policy.hold_facts(
            policy["guidance_active"], campaign.content_catalog, self._ai_clean)
        if results is None:
            supplied = set(snapshot) - {"captured_at", "scope"}
            facts["admission_progress_snapshot"] = snapshot if supplied else {
                "available": False,
                "reason": word('runtime.reprose_engine.monitor.answer.completion_snapshot_supplied_controller'),
            }
            facts["policy"] = policy
            return facts
        shown = [{**_result_facts(result), "file_state": self._file_state(result)} for result in results]
        facts["recent_results"] = self._recent_outcomes()
        policy.update(supervision_policy.statistics(results, self._recent_rows(), self._ai_codes))
        policy["cost"] = supervision_policy.cost_facts(self.campaign_id, self.database)
        facts["policy"] = policy
        while True:
            facts["results"] = shown
            facts["results_not_shown"] = max(0, total - len(shown))
            if len(shown) <= 1 or len(json_text(facts, sort_keys=True).encode("utf-8")) <= MAX_FACT_BYTES:
                return facts
            shown = shown[1:]

    def _file_state(self, result: Mapping[str, Any]) -> dict[str, Any]:
        """The result's task as the campaign database holds it at review time, including other controllers' work,
        with the pass its next claim runs and its units accepted, flagged and set aside, which explain a flagged
        result beside a state that is ready again."""

        task_id = result.get("task")
        if type(task_id) is not int:
            return {"available": False}
        try:
            task = tasks.get(task_id, path=self.database)
        except DatabaseError as exc:
            return {"available": False, "error": f"{type(exc).__name__}: {shown_error(exc)}"[:400]}
        if task is None:
            return {"available": False}
        try:
            judged = units.file_counts(task.task_id, path=self.database)
        except DatabaseError as exc:
            return {"available": False, "error": f"{type(exc).__name__}: {shown_error(exc)}"[:400]}
        claimed = task.state == "claimed"
        own = task.controller_id == self.controller_id
        return {
            "available": True,
            "state": task.state,
            "verdicts": task.verdicts,
            "pass": unit_passes.pass_of(task),
            "units": judged,
            "claimed_by_this_controller": claimed and own,
            "claimed_by_another_controller": claimed and not own,
        }

    def _recent_rows(self) -> list[Mapping[str, Any]]:
        """This controller's recent results, newest last, or none when the scheduler cannot give them."""

        scheduler = self._scheduler
        try:
            rows = list(scheduler.recent_results())[-RECENT_OUTCOME_WINDOW:] if scheduler is not None else []
        except Exception:  # noqa: BLE001 - the review still has its batch
            return []
        return [row for row in rows if isinstance(row, Mapping)]

    def _recent_outcomes(self) -> dict[str, Any]:
        scheduler = self._scheduler
        try:
            rows = list(scheduler.recent_results())[-RECENT_OUTCOME_WINDOW:] if scheduler is not None else []
            rows = [row for row in rows if isinstance(row, Mapping)]
        except Exception as exc:  # noqa: BLE001 - the review still has its batch
            return {"available": False, "error": f"{type(exc).__name__}: {shown_error(exc)}"[:400]}
        return {
            "available": True,
            "results": len(rows),
            "by_outcome": dict(sorted(Counter(str(row.get("outcome")) for row in rows).items())),
            "files_not_completed": len({str(row.get("rel")) for row in rows if row.get("outcome") != "completed"}),
        }

    def _controller_decision(
        self, stage: str, results: list[dict[str, Any]] | None = None, *, total: int = 0,
    ) -> dict[str, str]:
        """Make one supervisor call, under the decision lock, and keep its decision as an event. A pause or a stop
        raises ControllerSupervisionError; a failed call raises what it raised. A stop that lands while the provider
        is being made cancels it before any call."""

        if self._ai_stop.is_set():
            raise ControllerSupervisionError("controller stop requested", stop_reason="controller-stopped")
        if self._ai_controller is None:
            assert self.controller_provider is not None  # a controller with a runner has a supervisor provider
            model, effort = self._controller_overrides
            self._ai_controller = make_provider_controller(
                self.root, provider=self.controller_provider, controller_id=str(self.controller_id),
                settings=self._ai_settings, campaign_id=self.campaign_id, database=self.database,
                on_lifecycle=self._ai_lifecycle, model=model, effort=effort,
            )
        provider = self._ai_controller
        if self._ai_stop.is_set():
            provider.cancel()
            raise ControllerSupervisionError("controller stop requested", stop_reason="controller-stopped")
        facts = self._controller_facts(stage, results, total=total)
        decision = provider.decide(stage, facts)
        offered = [entry["name"] for entry in facts["policy"]["guidance_available"]]
        try:
            decision = validate(decision, guidance_names=offered,
                                retirable=supervision_policy.retirable(results or []))
        except ControllerDecisionError as exc:
            raise ControllerError(f"AI controller returned an invalid decision: {shown_error(exc)}") from exc
        if results is None:
            # The addenda the templates carry from admission for the campaign's content profile are in the first
            # policy whatever the supervisor named, beside its own names; a later review may still drop them.
            required = facts["policy"]["guidance_at_admission"]
            decision = {**decision, "guidance": [name for name in offered
                                                 if name in required or name in decision["guidance"]]}
        self._publish_ai(
            settings_applied=True, decision_count=self._ai_state["decision_count"] + 1,
            last_action=decision["action"], reason=decision["reason"][:2000],
            last_call_id=provider.last_call_id, active_calls=0, status="standby",
            unrecorded_call=provider.unrecorded_call,
        )
        self._event(
            f"supervisor {stage}: {decision['action']}: {decision['reason']}",
            event_type="supervisor/decision",
            detail={"stage": stage, "action": decision["action"], "call_id": provider.last_call_id,
                    "results": 0 if results is None else total, "guidance": decision["guidance"],
                    "retire": decision["retire"]},
        )
        self._apply_policy(decision, facts["policy"]["guidance_active"], results or [], provider.last_call_id)
        if self._ai_stop.is_set():
            raise ControllerSupervisionError("controller stop requested", stop_reason="controller-stopped")
        if decision["action"] == "pause":
            raise ControllerSupervisionError(
                decision["reason"] or "AI controller requested a pause", stop_reason="controller-paused",
            )
        return decision

    def _apply_policy(
        self, decision: Mapping[str, Any], active: list[str], results: list[dict[str, Any]], call_id: str | None,
    ) -> None:
        """Make the decision's policy the campaign's: the guidance list, with every addendum the hold keeps, becomes
        the newest policy event when it differs from the one in force, and each retirement sets a file's task aside
        for good. An addendum the decision drops before its hold of clean files is met stays in force, named as held;
        a newly named addendum starts its count."""

        catalog = configuration.load_campaign(self.root).content_catalog
        supervision_policy.count_clean(results, catalog, active, self._ai_clean)
        named = list(decision["guidance"])
        held = supervision_policy.held_addenda(named, active, catalog, self._ai_clean)
        guidance = [name for name in catalog.guidance if name in named or name in held]
        for name in guidance:
            if name not in active:
                self._ai_clean[name] = 0
        if guidance != list(active):
            self._event(
                f"supervisor policy: guidance {', '.join(guidance) or 'none'}", event_type="supervisor/policy",
                detail={"guidance": guidance, "held": held, "call_id": call_id},
            )
        retired = supervision_policy.retire_files(
            self.campaign_id, decision["retire"], reason=decision["reason"], controller_id=str(self.controller_id),
            call_id=call_id, database=self.database,
        )
        if retired:
            self._event(
                f"supervisor retired: {', '.join(retired)}", event_type="supervisor/retired",
                detail={"files": retired, "call_id": call_id},
            )
        supervision_policy.remember(results, self._ai_codes)
        self._publish_ai(guidance=guidance, retired=self._ai_state["retired"] + len(retired))

    def _quiet_review(self, batch: list[dict[str, Any]], total: int) -> None:
        """A batch of completed results alone needs no judgment: count its clean files toward each active addendum's
        hold, record it, and make no call."""

        catalog = configuration.load_campaign(self.root).content_catalog
        supervision_policy.count_clean(
            batch, catalog, supervision_policy.active_guidance(self.campaign_id, catalog, self.database),
            self._ai_clean)
        supervision_policy.remember(batch, self._ai_codes)
        self._publish_ai(quiet_reviews=self._ai_state["quiet_reviews"] + 1)
        self._event(f"supervisor review: quiet, {total} completed", event_type="supervisor/quiet",
                    detail={"results": total})

    def _halt_supervision(self, error: BaseException, reason: str) -> None:
        """Stop this controller's claiming for good on the supervisor's pause, its stop or a failed admission, and
        drain its run."""

        self._ai_halted.set()
        provider = self._ai_controller
        with self._lock:
            self._state["launch_allowed"] = False
            scheduler = self._scheduler
        self._publish_ai(
            status="paused" if reason == "controller-paused" else "error",
            reason=shown_error(error)[:2000], stop_reason=reason,
            active_calls=0 if provider is None or provider.cleanup_proven else None,
        )
        if scheduler is not None:
            scheduler.drain()

    def _ensure_controller_ready(self) -> None:
        """Have the supervisor admit this controller once, before its first claim, then start its reviews. A pause,
        a stop or a failed call stops the controller before any worker starts."""

        if self.provider is None:
            return
        with self._ai_decision_lock:
            if self._ai_halted.is_set() or self._ai_stop.is_set():
                raise ControllerSupervisionError(
                    self._ai_state["reason"] or "controller work is stopped",
                    stop_reason=self._ai_state["stop_reason"] or "controller-stopped",
                )
            if self._ai_admitted:
                return
            self._update(status="starting", phase="controller/admission", **self._call_activity())
            try:
                self._controller_decision("admission")
            except BaseException as exc:
                reason = getattr(exc, "stop_reason", None) or (
                    "controller-stopped" if self._ai_stop.is_set() else "controller-unavailable"
                )
                self._halt_supervision(exc, reason)
                if isinstance(exc, ControllerSupervisionError) or not isinstance(exc, Exception):
                    raise
                raise ControllerSupervisionError(shown_error(exc), stop_reason=reason) from exc
            self._ai_admitted = True
        self._start_reviews()
        activity = self._call_activity()
        with self._lock:
            if self._closed or not self._state.get("launch_allowed"):
                raise ControllerSupervisionError(
                    "controller stopped during admission", stop_reason="controller-stopped",
                )
            self._update(status="idle", phase="controller/ready", **activity)

    def _controller_result(self, value: Mapping[str, Any]) -> None:
        """Show one file result to the caller at once and queue it for the supervisor's next review; the worker that
        reports it never waits on the supervisor."""

        self.on_result(value)
        provider = self._ai_controller
        if (self.provider is None or self._ai_stop.is_set() or self._ai_halted.is_set()
                or provider is not None and not provider.cleanup_proven):
            return
        with self._ai_pending_lock:
            self._ai_pending.append(dict(value))
            self._ai_pending_count += 1
        self._ai_wake.set()

    def _start_reviews(self) -> None:
        """Start the supervisor's review thread once, after admission."""

        with self._lock:
            if self._ai_reviewer is not None:
                return
            reviewer = threading.Thread(target=self._review_loop, name="reprose-supervisor-review", daemon=True)
            self._ai_reviewer = reviewer
        reviewer.start()

    def _review_loop(self) -> None:
        """Review every result queued since the previous review in one call, until the supervisor stops or pauses,
        or a call's cleanup cannot be proven, which no later call can run beside."""

        retry_at = 0.0
        while True:
            self._ai_wake.wait()
            if self._ai_stop.is_set() or self._ai_halted.is_set():
                return
            delay = retry_at - time.monotonic()
            if delay > 0 and self._ai_stop.wait(delay):
                return
            self._ai_wake.clear()
            with self._ai_pending_lock:
                batch, total = list(self._ai_pending), self._ai_pending_count
                self._ai_pending.clear()
                self._ai_pending_count = 0
            if not batch:
                continue
            if supervision_policy.quiet(batch):
                self._quiet_review(batch, total)
                continue
            provider = self._ai_controller
            if provider is None or not provider.cleanup_proven:
                return
            before = provider.last_call_id
            try:
                with self._ai_decision_lock:
                    self._controller_decision("review", batch, total=total)
            except ControllerSupervisionError as exc:
                if not self._ai_stop.is_set():
                    self._halt_supervision(exc, exc.stop_reason)
                return
            except Exception as exc:  # noqa: BLE001 - a failed review is recorded and work continues
                if self._ai_stop.is_set():
                    return
                after = provider.last_call_id
                self._review_failed(exc, batch, total, None if after == before else after)
                retry_at = time.monotonic() + REVIEW_RETRY_SECONDS
            else:
                retry_at = 0.0

    def _review_failed(
        self, error: BaseException, batch: list[dict[str, Any]], total: int, call_id: str | None,
    ) -> None:
        """Keep a failed review's results for the next review, and record the failure in the standing and as an
        event; the provider records the call row of a call it made."""

        with self._ai_pending_lock:
            newer = list(self._ai_pending)
            self._ai_pending.clear()
            self._ai_pending.extend([*batch, *newer])
            self._ai_pending_count += total
        provider = self._ai_controller
        message = shown_error(error)[:2000]
        self._publish_ai(
            status="error", failed_reviews=self._ai_state["failed_reviews"] + 1, last_error=message,
            active_calls=0 if provider is None or provider.cleanup_proven else None,
            unrecorded_call=None if provider is None else provider.unrecorded_call,
        )
        self._event(
            f"supervisor review failed: {message}", event_type="supervisor/failed",
            detail={"results": total, "call_id": call_id},
        )

    def _ai_claims_blocked(self) -> bool:
        """Whether the supervisor stopped this controller's claiming: a pause, a stop or a failed admission."""

        return self.provider is not None and (self._ai_stop.is_set() or self._ai_halted.is_set())

    def _stop_controller_ai(self) -> None:
        self._ai_stop.set()
        self._ai_wake.set()
        controller = self._ai_controller
        if controller is not None:
            controller.cancel()

    def _close_controller_ai(self) -> None:
        """Stop the supervisor, wait for its review thread, and prove its provider call cleanup."""

        self._stop_controller_ai()
        reviewer = self._ai_reviewer
        if reviewer is not None and reviewer is not threading.current_thread():
            reviewer.join(timeout=REVIEW_JOIN_SECONDS)
            if reviewer.is_alive():
                raise ControllerSupervisionError("supervisor review remained alive after its stop")
        if not self._ai_decision_lock.acquire(timeout=REVIEW_JOIN_SECONDS):
            raise ControllerSupervisionError("a supervisor decision remained in flight after its stop")
        try:
            if self._ai_state["closed"]:
                return
            controller = self._ai_controller
            if controller is not None:
                controller.close()
                if not controller.cleanup_proven:
                    raise ControllerSupervisionError("AI controller cleanup remains unproven")
            if self.provider is not None:
                # A halted supervisor keeps its paused or error standing; a failed review stays in its count.
                changes: dict[str, Any] = {"closed": True, "active_calls": 0}
                if not self._ai_halted.is_set():
                    changes["status"] = "closed"
                self._publish_ai(**changes)
        finally:
            self._ai_decision_lock.release()
