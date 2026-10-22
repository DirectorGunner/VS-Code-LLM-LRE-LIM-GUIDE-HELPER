"""Bind, submit, resolve, finish and return the runner task of one claimed file.

A verified attempt finishes its database task and writes the authored file in one transaction, and its result carries
the verifier's review findings, the meaning differences recorded against the accepted file. A refused attempt is
retained as evidence and judged per unit: pass one flags the refused units and ends the claim, pass two repairs the
flagged units in memory until the policy's attempt limit and sets the rest aside. A finding no unit holds keeps the
whole-file path: repaired in memory until the limit, then one verdict on the task. Runner failures, interruptions and
stops return the task to ready. Every runner exchange is recorded as one call row with its time, token counts and
cost.
"""

from __future__ import annotations

import time
from hashlib import sha256
from typing import Any, TYPE_CHECKING
from typing import Mapping
from typing import Sequence
from uuid import uuid4

from kaizen_components.paths import shown_error
from kaizen_components.language_text import word
from ..analysis import rejection_retention
from ..campaign import configuration
from ..campaign import submission
from ..database import records
from ..database import tasks
from ..database import units
from ..database.connection import DatabaseError, now
from ..classification.catalog import active_catalog
from ..verification import fidelity_review
from . import unit_passes
from .claim_allocation import _canonical_bytes
from .claim_allocation import _prelint_evidence
from .patch_validation import assess_patch_content
from .runner_protocol import RunnerProtocolClient
from .runner_protocol import TaskBinding
from .scheduler_settings import ClaimedTask
from .scheduler_settings import LeaseLost
from .scheduler_settings import SchedulerError

if TYPE_CHECKING:
    from kaizen_components.reprose_engine.coordination.scheduler_shared import ReproseSchedulerShared
else:
    ReproseSchedulerShared = object

# The usage counters a runner reports that become a call row's detail rather than a column.
USAGE_DETAIL = ("calls", "repair_rounds", "spans_authored", "spans_reused", "spans_banked", "duration_ms")


class TaskExecution(ReproseSchedulerShared):
    """Drive one claimed file's runner task from binding through its finished, rejected or returned task."""

    def _bind_runner_task(self, task: ClaimedTask) -> TaskBinding:
        if task.attempt_count >= self.max_attempts:
            raise SchedulerError("authenticated attempt limit is exhausted")
        task.execution_id = uuid4().hex
        task.task_id = uuid4().hex
        task.attempt_count += 1
        if task.state == "claimed":
            task.state = "running"
        return TaskBinding(
            task_id=task.task_id,
            execution_id=task.execution_id,
            rel=task.rel,
            source_sha256=task.packet["source_sha256"],
            packet_sha256=task.packet_sha256,
            claim_generation=task.generation,
        )

    def _exchange(self, client: RunnerProtocolClient, task: ClaimedTask) -> Mapping[str, Any]:
        """Submit the task's packet to its runner and wait for the terminal event, recording the exchange as a call."""

        binding = self._bind_runner_task(task)
        began, started = now(), time.monotonic()
        terminal: Mapping[str, Any] | None = None
        error: str | None = None
        try:
            client.submit_task(binding, task.packet)
            timeout = self.settings.task_timeout
            assert timeout is not None  # SchedulerSettings resolves its task timeout when it is made
            terminal = client.wait_task(binding.task_id, timeout)
            return terminal
        except Exception as exc:
            error = shown_error(exc)
            raise
        finally:
            self._record_call(task, began, time.monotonic() - started, terminal, error)

    def _record_call(
        self, task: ClaimedTask, began: float, seconds: float, terminal: Mapping[str, Any] | None, error: str | None,
    ) -> None:
        usage = terminal.get("usage") if isinstance(terminal, Mapping) else None
        counters = dict(usage) if isinstance(usage, Mapping) else {}
        for key, value in counters.items():
            if type(value) is int:
                task.usage[key] = task.usage.get(key, 0) + value
        # The codes the runner's local checks refused before each answer: summed on the claim for its result's
        # runner facts, and kept in the call's detail.
        reported = counters.get("inner_codes")
        codes = ({str(code): count for code, count in reported.items() if type(count) is int}
                 if isinstance(reported, Mapping) else {})
        for code, count in codes.items():
            task.inner_codes[code] = task.inner_codes.get(code, 0) + count
        outcome = str(terminal.get("type") or "").removeprefix("task/") if isinstance(terminal, Mapping) else "error"
        detail: dict[str, Any] = {"action": task.packet.get("action"), "attempt": task.attempt_count,
                                  **{key: counters[key] for key in USAGE_DETAIL if key in counters},
                                  **({"inner_codes": codes} if codes else {})}
        if error is not None:
            detail["error"] = error[:1000]
        elif isinstance(terminal, Mapping) and terminal.get("error"):
            detail["error"] = str(terminal.get("error"))[:1000]
        cost = counters.get("cost_usd")
        try:
            records.add_call(
                None, self.campaign_id, "runner", outcome=outcome or "error", controller_id=self.controller_id,
                task_id=task.record.task_id, model=self.runner_model, effort=self.runner_effort, started_at=began,
                seconds=round(seconds, 3), usage=counters,
                cost=None if isinstance(cost, bool) or not isinstance(cost, (int, float)) else float(cost),
                detail=detail, path=self.database,
            )
        except DatabaseError as exc:
            self._emit("scheduler/call-unrecorded", rel=task.rel, error=shown_error(exc))

    def _commit_candidate(
        self,
        task: ClaimedTask,
        terminal: Mapping[str, Any],
    ) -> tuple[bool, list[str]]:
        patches, content_findings = assess_patch_content(
            terminal.get("patches"), task.packet.get("spans"), error=SchedulerError,
            label=word('runtime.reprose_engine.answer.runner_patch'),
        )
        authenticated_campaign = self._reauthenticate_campaign()
        prepared = submission._prepare_source(authenticated_campaign, task.rel)
        if prepared.source_sha256 != task.packet.get("source_sha256"):
            raise SchedulerError("prepared source does not match the claimed packet")
        if task.attempt_count < 1:
            raise SchedulerError("claim has no bound execution attempt")
        if content_findings:
            self._retain_rejection(task, patches, stage="prelint", findings=content_findings)
            self._remember_rejection(task, "prelint", patches, content_findings)
            return self._judge(task, patches, stage="prelint", findings=content_findings,
                               rendered=configuration.render_findings(content_findings))
        findings, structured_findings = _prelint_evidence(prepared, patches)
        if findings:
            self._remember_rejection(task, "prelint", patches, structured_findings)
            self._retain_rejection(task, patches, stage="prelint", findings=structured_findings)
            return self._judge(task, patches, stage="prelint", findings=structured_findings, rendered=findings)
        try:
            completion = submission.complete_submission(
                authenticated_campaign, task.rel, patches, expected_source_sha256=prepared.source_sha256,
            )
        except configuration.VerificationRejected as exc:
            rendered = configuration.rejection_findings(exc)
            structured = rejection_retention.structured_rejection_findings(exc)
            self._remember_rejection(task, "verifier", patches, structured)
            self._retain_rejection(task, patches, stage="verifier", findings=structured)
            return self._judge(task, patches, stage="verifier", findings=structured, rendered=rendered)
        caller = self._callers.get(task.worker_id)
        receipt, semantic_findings = fidelity_review.review(
            prepared.document, patches, completion.rendered, authenticated_campaign.content_catalog or active_catalog(),
            caller, task_id=task.record.task_id,
        )
        self._reauthenticate_campaign()
        if semantic_findings:
            self._remember_rejection(task, "fidelity", patches, semantic_findings)
            self._retain_rejection(task, patches, stage="fidelity", findings=semantic_findings)
            return self._judge(task, patches, stage="fidelity", findings=semantic_findings,
                               rendered=configuration.render_findings(semantic_findings))
        try:
            tasks.finish(task.record.task_id, task.holder, {**completion.record, "fidelity": receipt},
                         patches=[dict(patch) for patch in patches],
                         output=(completion.target, completion.rendered),
                         unit_rows=self._accepted_rows(task, patches), path=self.database)
        except tasks.TaskRefused as exc:
            raise LeaseLost(shown_error(exc)) from exc
        task.state = "completed"
        return True, list(completion.record.get("review") or [])

    def _stored_units(self, task: ClaimedTask) -> dict[str, dict[str, Any]]:
        """The file's unit rows as the campaign database holds them, by unit id."""

        try:
            return {row["unit_id"]: row for row in units.listing(task.record.task_id, path=self.database)}
        except DatabaseError as exc:
            raise SchedulerError(f"the file's units could not be read: {shown_error(exc)}") from exc

    @staticmethod
    def _answered(previous: Mapping[str, Mapping[str, Any]], pass_number: int) -> set[str] | None:
        """The units the runner answered in this attempt: every unit in pass one, the flagged ones in pass two."""

        if pass_number != unit_passes.PASS_TWO or not previous:
            return None
        return {unit_id for unit_id, row in previous.items() if row["state"] == "flagged"}

    def _accepted_rows(self, task: ClaimedTask, patches: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]] | None:
        """Every unit accepted with its patches, for a verified answer, or None for a packet without units."""

        rows, _remainder = unit_passes.unit_verdicts(task.packet, patches, [])
        if not rows:
            return None
        previous = self._stored_units(task)
        pass_number = unit_passes.pass_of(task.record)
        return unit_passes.settle(rows, previous, pass_number=pass_number,
                                  answered=self._answered(previous, pass_number), final=False)

    def _judge(
        self, task: ClaimedTask, patches: Sequence[Mapping[str, Any]], *, stage: str,
        findings: Sequence[Mapping[str, Any]], rendered: list[str],
    ) -> tuple[bool, list[str]]:
        """One refused answer, judged per unit when the packet has units and every finding names one: pass one
        stores the units and ends the claim with the file flagged; pass two keeps the accepted units, sets a dead-end
        unit aside, and repairs the rest again or, with none left flagged, sets the task aside. A finding no unit
        holds leaves the whole-file rejection to the caller."""

        task.unit_outcome = None
        rows, remainder = unit_passes.unit_verdicts(task.packet, patches, findings)
        if not rows or remainder:
            return False, rendered
        previous = self._stored_units(task)
        pass_number = unit_passes.pass_of(task.record)
        final = pass_number == unit_passes.PASS_TWO and task.attempt_count >= self.max_attempts
        rows = unit_passes.settle(rows, previous, pass_number=pass_number,
                                  answered=self._answered(previous, pass_number), final=final)
        task.unit_summary = unit_passes.summary(rows)
        flagged = unit_passes.findings_of(rows, ("flagged",))
        if pass_number != unit_passes.PASS_TWO:
            try:
                changed = tasks.flag(task.record.task_id, task.holder,
                                     {"stage": stage, "attempt_count": task.attempt_count}, rows, path=self.database)
            except tasks.TaskRefused as exc:
                raise LeaseLost(shown_error(exc)) from exc
            task.state = changed.state
            task.unit_outcome = "flagged"
            return False, configuration.render_findings(flagged)
        if flagged:
            try:
                units.replace(self.campaign_id, task.record.task_id, rows, path=self.database)
            except DatabaseError as exc:
                raise SchedulerError(f"the file's units could not be kept: {shown_error(exc)}") from exc
            self._remember_rejection(task, stage, unit_passes.merged_patches(task.packet, rows), flagged)
            task.unit_outcome = "repair"
            return False, configuration.render_findings(flagged)
        aside = [row["unit_id"] for row in rows if row["state"] == "set_aside"]
        try:
            changed = tasks.set_aside(task.record.task_id, task.holder, {
                "outcome": "units-set-aside", "stage": stage, "attempt_count": task.attempt_count, "units": aside,
            }, unit_rows=rows, path=self.database)
        except tasks.TaskRefused as exc:
            raise LeaseLost(shown_error(exc)) from exc
        task.state = changed.state
        task.unit_summary["verdicts"] = changed.verdicts
        task.unit_outcome = "set-aside"
        return False, configuration.render_findings(unit_passes.findings_of(rows, ("set_aside",)))

    def _retain_rejection(
        self,
        task: ClaimedTask,
        patches: Sequence[Mapping[str, str]],
        *,
        stage: str,
        findings: Sequence[Mapping[str, Any]] = (),
    ) -> None:
        """Keep the refused candidate before any repair or final verdict."""

        try:
            rejection_retention.retain(
                self.campaign,
                rel=task.rel,
                patches=patches,
                spans=task.packet.get("spans") or (),
                stage=stage,
                findings=findings,
                attempt_count=task.attempt_count,
                worker_id=task.worker_id,
                owner_id=self.controller_id,
                execution_id=str(task.execution_id or ""),
            )
        except (configuration.PipelineError, OSError) as exc:
            self._emit("scheduler/retention-failed", rel=task.rel, error=shown_error(exc))
            raise SchedulerError(
                f"rejection evidence could not be retained: {shown_error(exc)}"
            ) from exc

    def _prepare_repair_packet(
        self, task: ClaimedTask, findings: Sequence[str]
    ) -> None:
        """Turn the claim's packet into a repair packet carrying the findings and the structured rejection."""

        envelope = task.packet.get("_pending_rejection")
        if not isinstance(envelope, Mapping):
            raise SchedulerError("structured rejection context is missing")
        packet = {
            **{
                key: value
                for key, value in task.packet.items()
                if key not in {"_pending_rejection", "rejection"}
            },
            "action": "repair",
            "findings": list(findings),
            "rejection": dict(envelope),
        }
        task.packet = packet
        task.packet_sha256 = sha256(_canonical_bytes(packet)).hexdigest()
        task.state = "repair"

    def _remember_rejection(
        self,
        task: ClaimedTask,
        stage: str,
        patches: Sequence[Mapping[str, Any]],
        findings: Sequence[Mapping[str, Any]],
    ) -> None:
        task.packet["_pending_rejection"] = rejection_retention.rejection_envelope(
            stage=stage, patches=patches, findings=findings
        )

    def _release(self, task: ClaimedTask, *, environment: bool, reason: str) -> None:
        """Return the task to ready, counting an environment failure unless the release was a clean stop. A release
        the database cannot record leaves the task stranded and is tried again before the worker's next claim."""

        try:
            tasks.release(task.record.task_id, task.holder, environment=environment, reason=reason, path=self.database)
        except tasks.TaskRefused:
            return
        except DatabaseError as exc:
            with self._lock:
                self._stranded.append(task)
            self._emit("scheduler/release-unrecorded", rel=task.rel, error=shown_error(exc))

    def _retry_stranded(self) -> None:
        with self._lock:
            stranded, self._stranded = list(self._stranded), []
        for task in stranded:
            self._release(task, environment=True, reason="release retried")

    def _reject_task(self, task: ClaimedTask, *, findings: Sequence[str], repeated: bool = False) -> None:
        """Record the verifier's final rejection as one verdict on the task; ``repeated`` says the rejection repeated
        the previous attempt's findings, so the claim ended before its attempts were spent."""

        try:
            changed = tasks.reject(task.record.task_id, task.holder, {
                "findings": [str(item)[:400] for item in list(findings)[:20]], "attempt_count": task.attempt_count,
                "repeated": repeated,
            }, path=self.database)
        except tasks.TaskRefused as exc:
            raise LeaseLost(shown_error(exc)) from exc
        task.state = changed.state
        self._record_result(task, "rejected", findings=list(findings), attempt_count=task.attempt_count,
                            verdicts=changed.verdicts, set_aside=changed.state == "set_aside", repeated=repeated,
                            runner=self._runner_facts(task))

    def _runner_failed(self, task: ClaimedTask, *, error: str, retryable: bool) -> None:
        """The runner reported a failure it will not retry: the task returns to ready as an environment failure."""

        if not retryable and error.startswith("DENIED_CODEX_RATE_LIMIT:"):
            # A new runner shares the same provider limit. Drain before releasing this claim so no worker
            # immediately reclaims it; in-flight work may finish and the retained task remains ready.
            with self._lock:
                self.stop_reason = "blocked"
                self._drain.set()
            self._emit("scheduler/provider-rate-limit", error=error,
                       required_action="Check provider limits before explicitly restarting the run")
        self._release(task, environment=True, reason=error[:512])
        task.state = "released"
        self._record_result(task, "runner-failed", findings=[error], attempt_count=task.attempt_count,
                            retryable=retryable)

    def _release_interrupted_task(self, task: ClaimedTask) -> None:
        stopping = self._stop.is_set()
        self._release(task, environment=not stopping, reason="runner-interrupted")
        task.state = "released"
        self._record_result(task, "interrupted", requeued=True)

    def _runner_facts(self, task: ClaimedTask) -> dict[str, Any]:
        """What the runner did within this claim, for the result the supervisor reviews: its calls, its repair
        rounds and the codes its local checks refused before each answer it gave."""

        return {"calls": task.usage.get("calls", 0), "repair_rounds": task.usage.get("repair_rounds", 0),
                "inner_codes": dict(sorted(task.inner_codes.items()))}

    def _resolve_task(
        self,
        client: RunnerProtocolClient,
        task: ClaimedTask,
        terminal: Mapping[str, Any],
    ) -> None:
        # The rendered findings of the previous rejected attempt: a rejection that repeats them is a dead end, and
        # the claim ends at once rather than spending its remaining attempts on the same refusal.
        previous: list[str] | None = None
        while True:
            terminal_type = terminal.get("type")
            if terminal_type == "task/interrupted":
                self._release_interrupted_task(task)
                return
            if terminal_type == "task/failed":
                retryable = terminal.get("retryable") is True
                if (
                    retryable
                    and not self._stop.is_set()
                    and task.attempt_count < self.max_attempts
                ):
                    terminal = self._exchange(client, task)
                    continue
                self._runner_failed(task, error=str(terminal.get("error")), retryable=retryable)
                return
            if terminal_type != "task/completed":
                raise SchedulerError(f"unexpected runner terminal: {terminal_type!r}")
            accepted, findings = self._commit_candidate(task, terminal)
            if accepted:
                # An accepted answer's findings are the verifier's review findings, recorded with the result.
                self._record_result(task, "completed", attempt_count=task.attempt_count,
                                    runner=self._runner_facts(task), **({"review": findings} if findings else {}))
                return
            outcome = getattr(task, "unit_outcome", None)
            summary = dict(getattr(task, "unit_summary", None) or {})
            if outcome == "flagged":
                self._record_result(task, "flagged", findings=list(findings), attempt_count=task.attempt_count,
                                    units=summary, runner=self._runner_facts(task))
                return
            if outcome == "set-aside":
                verdicts = summary.pop("verdicts", tasks.SET_ASIDE_VERDICTS)
                self._record_result(task, "rejected", findings=list(findings), attempt_count=task.attempt_count,
                                    verdicts=verdicts, set_aside=True, units=summary,
                                    runner=self._runner_facts(task))
                return
            if self._stop.is_set():
                self._release_interrupted_task(task)
                return
            if outcome == "repair":
                self._prepare_repair_packet(task, findings)
                terminal = self._exchange(client, task)
                continue
            repeated = previous is not None and list(findings) == previous
            if task.attempt_count >= self.max_attempts or repeated:
                self._reject_task(task, findings=findings, repeated=repeated)
                return
            previous = list(findings)
            self._prepare_repair_packet(task, findings)
            terminal = self._exchange(client, task)
