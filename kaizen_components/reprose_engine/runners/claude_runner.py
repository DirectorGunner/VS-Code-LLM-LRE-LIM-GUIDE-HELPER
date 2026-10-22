#!/usr/bin/env python3
"""Drive Claude sessions through the Reprose JSONL runner protocol.

Prompts travel on stdin and replies must match the patch schema. File mode authors assigned
spans together; span mode banks each clean span independently. The CLI inherits the user's
authentication and runs in safe mode with the strict MCP configuration, as the controller calls
do, so no CLAUDE.md, memory index, skill, plugin, hook or MCP connector enters a call; authoring
rules remain present for initial and repair calls.
Calls retain requests and verbose responses under campaign sessions/claude_code while native
session and prompt history persistence is disabled for the child process.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import threading
import time
from pathlib import Path
from typing import Any, Callable, TYPE_CHECKING
from uuid import uuid4

WORK_ROOT = Path(__file__).resolve().parent
if str(WORK_ROOT) not in sys.path:
    sys.path.insert(0, str(WORK_ROOT))

from authoring_contract import (  # noqa: E402
    PATCH_SCHEMA,
    SYSTEM_PROMPT,
    attach_repair_context,
    count_refusal,
    engine_defects,
    previous_patches,
    prompt_text,
    repair_defects,
    repair_text,
)
from kaizen_components.paths import shown_error
from kaizen_components.reprose_engine import campaign_layout  # noqa: E402
from kaizen_components.reprose_engine.settings import SettingsError, resolve_runner  # noqa: E402
from kaizen_components.reprose_engine.provider_executable import ProviderExecutableError, resolve_claude  # noqa: E402
from provider_artifacts import bounded_text, retained_failure_message, spoken_failure  # noqa: E402
from provider_process import run_provider  # noqa: E402
from provider_process_jobs import ProviderInvocationError  # noqa: E402
from session_archive import CampaignCall  # noqa: E402
from span_authoring import solve_by_span  # noqa: E402
from claude_runner_service import PROTOCOL, ClaudeRunnerServicePart, _emit  # noqa: E402
from kaizen_components.reprose_engine.runners.file_assessment import FileAssessment  # noqa: E402
from kaizen_components.workspace_allocation import WorkContainmentError  # noqa: E402

if TYPE_CHECKING:
    from kaizen_components.reprose_engine.runners.codex_runner_shared import CodexRunnerShared
else:
    CodexRunnerShared = object

AUTHORING_MODES = frozenset({"file", "span"})


def _reported_rate(calls: list[dict[str, Any]]) -> float | None:
    """The sum of the calls' rates at API pricing, or None when no call reported one: Claude Code reports
    total_cost_usd, a Codex call reports tokens alone, and an unreported cost never reads as 0.0."""

    rates = [row.get("rate_at_api_pricing_usd") for row in calls]
    known = [float(rate) for rate in rates if isinstance(rate, (int, float)) and not isinstance(rate, bool)]
    return round(sum(known), 6) if known else None


class ClaudeRunner(ClaudeRunnerServicePart, CodexRunnerShared):
    """Turn assigned packets into patches by asking Claude, one document or one span at a time."""

    provider_name = "claude"

    def __init__(self, args: argparse.Namespace) -> None:
        # Both locations must lie in the campaign work anchor's allocated folders before any step
        # below can write to either.
        campaign_layout.require_work_folder(args.campaign_root)
        campaign_layout.require_work_folder(args.scratch)
        self.args = resolve_runner(self.provider_name, args)
        self.executable = resolve_claude().path if self.provider_name == "claude" else None
        self.write_lock = threading.Lock()
        self.cancelled: set[str] = set()
        self.scratch = Path(args.scratch)
        self.scratch.mkdir(parents=True, exist_ok=True)
        self.campaign_root = Path(args.campaign_root).resolve()
        # The serve loop carries one task at a time, so these need no lock. They are the runner's
        # circuit breaker: a run of consecutive call failures means the provider is not answering,
        # and every further call is a cost with no chance of an answer.
        self.consecutive_failures = 0
        self.tripped = ""
        self.authoring_mode = self._authoring_mode()
        self.preamble = SYSTEM_PROMPT if args.stock_system_prompt else ""
        self.context_flags = self._context_flags()

    def _authoring_mode(self) -> str:
        """Read the mode the campaign's campaign.json declares, defaulting to whole-document authoring."""

        try:
            value = json.loads(
                campaign_layout.config_for(self.campaign_root).read_text(encoding="utf-8")
            )
        except (OSError, UnicodeError, ValueError):
            return "file"
        mode = value.get("authoring_mode", "file") if isinstance(value, dict) else "file"
        if mode not in AUTHORING_MODES:
            raise SystemExit(f'campaign authoring_mode must be "file" or "span", got {mode!r}')
        return str(mode)

    def _context_flags(self) -> list[str]:
        """Install authoring rules without changing the CLI's authentication settings."""

        if self.args.stock_system_prompt:
            return ["--exclude-dynamic-system-prompt-sections"]
        prompt_path = self.scratch / "system-prompt.txt"
        prompt_path.write_bytes(SYSTEM_PROMPT.encode("utf-8"))
        return ["--system-prompt-file", str(prompt_path)]

    def _note_failure(self, reason: str) -> None:
        """Count one task that produced no answer, and trip once the run of them is long enough.

        Called from the handler alone, where every failing path converges exactly once. A task
        whose first call fails and whose repair succeeds never arrives here, because the answer
        cleared the run on its way out of the call.
        """

        self.consecutive_failures += 1
        if not self.tripped and self.consecutive_failures >= self.args.failure_limit:
            self.tripped = bounded_text(
                f"runner stopped after {self.consecutive_failures} consecutive failed calls; "
                f"last was {reason}",
                1200,
                label="runner-trip",
            )
            sys.stderr.write(self.tripped + "\n")
            sys.stderr.flush()

    def _call(
        self, prompt: str, task_id: str, tag: str
    ) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        """Run one session and return its patches beside what the call consumed."""

        if self.executable is None:
            raise RuntimeError("the Claude executable has not been selected")
        with CampaignCall(
            self.campaign_root, "claude_code", task_id, tag, prompt,
            self.args.runner_model, self.args.runner_effort,
            system_prompt=None if self.args.stock_system_prompt else SYSTEM_PROMPT,
        ) as saved:
            patches, measurement = self._call_provider(prompt, task_id, tag, saved)
            saved.finish(patches, measurement)
            return patches, measurement

    def _call_provider(
        self, prompt: str, task_id: str, tag: str, saved: CampaignCall,
    ) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        """Retain the provider response before validating its structured patches."""

        prompt_path = self.scratch / f"{task_id}.{tag}.prompt.txt"
        prompt_path.write_bytes(prompt.encode("utf-8"))
        command = [
            self.executable,
            "-p",
            "--safe-mode",
            "--no-session-persistence",
            "--model",
            self.args.runner_model,
            "--effort",
            self.args.runner_effort,
            "--tools",
            "",
            "--strict-mcp-config",
            "--output-format",
            "json",
            "--verbose",
            "--json-schema",
            PATCH_SCHEMA,
            *self.context_flags,
        ]
        child_environment = dict(os.environ)
        # The provider gives this environment value precedence over --effort. Let the
        # runner's explicit setting govern without changing the orchestration session.
        child_environment.pop("CLAUDE_CODE_EFFORT_LEVEL", None)
        child_environment["CLAUDE_CODE_SKIP_PROMPT_HISTORY"] = "1"
        started = time.monotonic()
        with prompt_path.open("rb") as handle:
            try:
                returncode, stdout_raw, stderr_raw = run_provider(
                    command, cwd=str(self.scratch), env=child_environment,
                    stdin=handle,
                    timeout=self.args.call_timeout,
                    on_lifecycle=self._provider_lifecycle(task_id),
                )
            except ProviderInvocationError as exc:
                saved.capture(exc.stdout, exc.stderr, exc.return_code)
                display = retained_failure_message(
                    self.scratch, provider="claude", task_id=task_id, tag=tag,
                    stdout=exc.stdout, stderr=exc.stderr,
                    failure_kind=exc.failure_kind, reason=exc.reason,
                    return_code=exc.return_code,
                )
                raise ProviderInvocationError(
                    exc.reason, exc.stdout, exc.stderr,
                    failure_kind=exc.failure_kind, return_code=exc.return_code,
                    display_reason=display,
                ) from exc
        saved.capture(stdout_raw, stderr_raw, returncode)
        elapsed = time.monotonic() - started
        text = stdout_raw.decode("utf-8", errors="replace")

        def failure(
            reason: str, *, failure_kind: str = "invalid-output",
        ) -> RuntimeError:
            return RuntimeError(retained_failure_message(
                self.scratch, provider="claude", task_id=task_id, tag=tag,
                stdout=stdout_raw, stderr=stderr_raw, failure_kind=failure_kind,
                reason=reason, return_code=returncode,
            ))

        if returncode != 0:
            # A refusal may explain itself on either stream, or on neither. Keeping only stderr
            # is what made an entire dead run undiagnosable after the fact, and a JSON result
            # explains itself in its result or error field, far past where a raw prefix ends.
            summary = (
                f"claude exited {returncode}: "
                + (spoken_failure(stderr_raw, text) or "no output on either stream")
            )
            raise failure(summary, failure_kind="nonzero-exit")
        try:
            events = json.loads(text)
        except ValueError as exc:
            excerpt = bounded_text(text, 400, label="claude-output")
            raise failure(f"claude returned unreadable output: {excerpt}") from exc
        if isinstance(events, dict):
            events = [events]
        results = [row for row in events if isinstance(row, dict) and row.get("type") == "result"]
        if not results:
            raise failure("claude returned no result event")
        result = results[-1]
        structured = result.get("structured_output")
        if not isinstance(structured, dict):
            try:
                structured = json.loads(str(result.get("result", "")))
            except ValueError as exc:
                raise failure("claude returned no structured patches") from exc
        if not isinstance(structured, dict) or set(structured) != {"patches"}:
            raise failure("claude returned an invalid patch envelope")
        patches = structured["patches"]
        if not isinstance(patches, list):
            raise failure("claude returned no patch array")
        if any(not isinstance(patch, dict) for patch in patches):
            raise failure("claude returned a non-object patch")
        usage = result.get("usage") or {}
        measurement = {
            "task_id": task_id,
            "call": tag,
            "seconds": round(elapsed, 3),
            "api_ms": result.get("duration_api_ms"),
            "input_tokens": usage.get("input_tokens"),
            "output_tokens": usage.get("output_tokens"),
            "cache_creation_tokens": usage.get("cache_creation_input_tokens"),
            "cache_read_tokens": usage.get("cache_read_input_tokens"),
            "rate_at_api_pricing_usd": result.get("total_cost_usd"),
            "session_id": result.get("session_id"),
        }
        prompt_path.unlink(missing_ok=True)
        # One answer proves the provider is reachable, so the run of failures starts over.
        self.consecutive_failures = 0
        return [dict(patch) for patch in patches], measurement

    def _solve_by_file(
        self, packet: dict[str, Any], task_id: str, report: Callable[[int], None]
    ) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        """Author a file and report the monotonically increasing locally clean count."""

        from kaizen_components.reprose_engine.runners.unit_requests import (
            decode_response, expand_defects, scope_ids, validate_response)

        spans = [span for span in (packet.get("spans") or []) if isinstance(span, dict)]
        assessment = FileAssessment(self.campaign_root, packet)
        complaints, document_findings = engine_defects(packet, spans)
        repair_action = packet.get("action") == "repair"
        target_ids = {str(span.get("span_id")) for span in spans}
        by_id: dict[str, dict[str, Any]] = {}
        if repair_action:
            by_id = {
                str(patch.get("span_id")): patch for patch in previous_patches(packet)
            }
            if document_findings:
                targets = spans
            elif complaints:
                targets = [
                    span
                    for span in spans
                    if str(span.get("span_id")) in scope_ids(packet, complaints)
                ]
                target_ids = {str(span.get("span_id")) for span in targets}
            else:
                document_findings = ["deterministic rejection was not span-attributed"]
                targets = spans
            for span_id in target_ids:
                by_id.pop(span_id, None)
            repair_rows = repair_defects(
                packet, targets, complaints, document_findings
            )
            repair_rows = expand_defects(packet, repair_rows, previous_patches(packet))
            patches, measurement = self._call(
                repair_text(
                    packet,
                    repair_rows,
                    self.preamble,
                    whole_file=bool(document_findings),
                    document_findings=document_findings,
                ),
                task_id,
                "engine-repair",
            )
        else:
            patches, measurement = self._call(
                prompt_text(packet, self.preamble), task_id, "author"
            )
        # The model answered by alias; the engine keeps span ids from here on.
        patches = decode_response(patches, packet)
        calls = [measurement]
        if "authoring_units" in packet:
            validate_response(patches, [span for span in spans if span["span_id"] in target_ids])
        for patch in patches:
            span_id = str(patch.get("span_id"))
            if span_id in target_ids:
                by_id[span_id] = patch
        patches = [
            by_id[str(span.get("span_id"))]
            for span in spans
            if str(span.get("span_id")) in by_id
        ]
        rounds = 0
        # The codes the local checks refuse before each answer is given, reported as inner_codes.
        inner: dict[str, int] = {}
        found = assessment.check(patches)
        found = attach_repair_context(
            packet, found, complaints, document_findings
        )
        count_refusal(found, inner)
        report(len(spans) - len(found))
        while found and rounds < self.args.max_repairs:
            rounds += 1
            repaired, repair_measurement = self._call(
                repair_text(packet, found, self.preamble,
                            whole_file=bool(assessment.document_findings),
                            document_findings=assessment.document_findings),
                task_id, f"repair{rounds}"
            )
            repaired = decode_response(repaired, packet)
            calls.append(repair_measurement)
            failing_ids = {str(item["span"].get("span_id")) for item in found}
            if "authoring_units" in packet:
                validate_response(repaired, [span for span in spans if span["span_id"] in failing_ids])
            target_ids.update(failing_ids)
            for patch in repaired:
                span_id = str(patch.get("span_id"))
                if span_id in failing_ids:
                    by_id[span_id] = patch
            patches = [
                by_id[str(span.get("span_id"))]
                for span in spans
                if str(span.get("span_id")) in by_id
            ]
            found = assessment.check(patches)
            found = attach_repair_context(
                packet, found, complaints, document_findings
            )
            count_refusal(found, inner)
            report(len(spans) - len(found))
        totals = {
            "rel": packet.get("rel"),
            "task_id": task_id,
            "authoring_mode": "file",
            "spans": len(spans),
            "spans_authored": len(target_ids),
            "engine_complaints": sum(len(rows) for rows in complaints.values())
            + len(document_findings),
            "calls": len(calls),
            "repair_rounds": rounds,
            "inner_codes": dict(sorted(inner.items())),
            "unresolved_spans": len(found),
            "seconds": round(sum(float(row.get("seconds") or 0) for row in calls), 3),
            "input_tokens": sum(int(row.get("input_tokens") or 0) for row in calls),
            "output_tokens": sum(int(row.get("output_tokens") or 0) for row in calls),
            "cache_creation_tokens": sum(
                int(row.get("cache_creation_tokens") or 0) for row in calls
            ),
            "cache_read_tokens": sum(int(row.get("cache_read_tokens") or 0) for row in calls),
            "rate_at_api_pricing_usd": _reported_rate(calls),
        }
        ordered = [by_id.get(str(span.get("span_id"))) for span in spans]
        if any(patch is None for patch in ordered):
            raise RuntimeError("the session did not return a patch for every assigned span")
        return [dict(patch) for patch in ordered if patch is not None], totals

    def _solve(
        self, packet: dict[str, Any], task_id: str, report: Callable[[int], None]
    ) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        """Author the packet the way the campaign asked for."""
        from kaizen_components.reprose_engine.classification.catalog import using_catalog

        authority = FileAssessment(self.campaign_root, packet)
        with using_catalog(authority.campaign.content_catalog):
            if self.authoring_mode == "span":
                return solve_by_span(self, packet, task_id, report)
            return self._solve_by_file(packet, task_id, report)

    def _reporter(self, execution_id: Any, task_id: str) -> Callable[[int], None]:
        """Return the progress sink for one task, silent while the count is unchanged."""

        sent = -1

        def report(processed: int, *, live_call: dict[str, str] | None = None) -> None:
            nonlocal sent
            if processed == sent and live_call is None:
                return
            sent = processed
            _emit(
                {"type": "task/progress", "protocol": PROTOCOL, "execution_id": execution_id,
                 "task_id": task_id, "spans_processed": processed,
                 **({"live_call": live_call} if live_call is not None else {})},
                self.write_lock,
            )

        self._live_report_task = task_id
        self._live_report = lambda call_id, state: report(
            max(0, sent), live_call={"id": call_id, "state": state},
        )
        return report

    def _provider_lifecycle(self, task_id: str) -> Callable[[str], None] | None:
        """Bind one provider attempt to the current task's progress channel."""
        if getattr(self, "_live_report_task", None) != task_id:
            return None
        call_id = uuid4().hex
        report = self._live_report
        return lambda state: report(call_id, state)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runner-model", default=None, help="model override; otherwise read configuration.toml")
    parser.add_argument("--runner-effort", default=None, help="effort override; otherwise read configuration.toml")
    parser.add_argument("--call-timeout", type=float, default=None)
    parser.add_argument("--max-repairs", type=int, default=None)
    parser.add_argument(
        "--failure-limit",
        type=int,
        default=None,
        help="consecutive failed calls after which this runner stops calling and fails every "
        "further task non-retryably; otherwise read configuration.toml",
    )
    parser.add_argument("--scratch", required=True)
    parser.add_argument(
        "--campaign-root",
        default=None,
        help="the campaign whose authoring_mode and span bank this worker uses; the engine "
        "starts the runner inside that directory, so the working directory is the default",
    )
    parser.add_argument(
        "--stock-system-prompt",
        action="store_true",
        help="keep the CLI's own system prompt and send the authoring rules in the user "
        "message, as a fallback if replacing the system prompt ever costs answer quality",
    )
    args = parser.parse_args(argv)
    try:
        resolve_runner("claude", args)
    except (SettingsError, ProviderExecutableError) as exc:
        sys.stderr.write(f"reprose-claude: {shown_error(exc)}\n")
        return 2
    if args.campaign_root is None:
        args.campaign_root = Path.cwd()
    try:
        return ClaudeRunner(args).serve()
    except (SettingsError, ProviderExecutableError, WorkContainmentError) as exc:
        sys.stderr.write(f"reprose-claude: {shown_error(exc)}\n")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
