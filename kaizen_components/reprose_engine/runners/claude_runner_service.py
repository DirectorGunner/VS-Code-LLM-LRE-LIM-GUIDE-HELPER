"""The service side of the Claude runner: the protocol name, whole-event emission, the usage counters the engine stores, and the handling of one assigned task and of every request that arrives on stdin."""

from __future__ import annotations

import json
import math
import sys
import threading
from pathlib import Path
from typing import Any, TYPE_CHECKING

WORK_ROOT = Path(__file__).resolve().parent
if str(WORK_ROOT) not in sys.path:
    sys.path.insert(0, str(WORK_ROOT))

from provider_artifacts import bounded_text  # noqa: E402
from provider_process_jobs import ProviderInvocationError  # noqa: E402
from kaizen_components.paths import shown_error
from kaizen_components.json_text import json_text
from kaizen_components.language_text import word

if TYPE_CHECKING:
    from kaizen_components.reprose_engine.runners.codex_runner_shared import CodexRunnerShared
else:
    CodexRunnerShared = object

PROTOCOL = "reprose-runner-jsonl-v1"


def _emit(value: dict[str, Any], lock: threading.Lock) -> None:
    """Write one protocol event, whole, so concurrent writers never interleave a line."""

    raw = json_text(value, separators=(",", ":")).encode("utf-8")
    with lock:
        sys.stdout.buffer.write(raw + b"\n")
        sys.stdout.buffer.flush()


# What the engine records for a runner call, mapped from the names a session reports them under. The
# engine drops anything it does not know, so sending its vocabulary is what makes the numbers
# arrive rather than being silently discarded.
USAGE_FIELDS = {
    "calls": "calls",
    "input_tokens": "input_tokens",
    "output_tokens": "output_tokens",
    "cache_creation_tokens": "cache_creation_tokens",
    "cache_read_tokens": "cache_read_tokens",
    "repair_rounds": "repair_rounds",
    "spans_authored": "spans_authored",
    "spans_reused_from_bank": "spans_reused",
}
# The most inner codes one task reports and the longest code name.
MAX_INNER_CODES = 32
MAX_CODE_CHARS = 64


def _usage(measurement: dict[str, Any]) -> dict[str, Any]:
    """Render one task's measurement in the vocabulary the engine's call rows store, with the calls' cost at API
    pricing as cost_usd."""

    usage: dict[str, Any] = {}
    for source, target in USAGE_FIELDS.items():
        value = measurement.get(source)
        if type(value) is int and value >= 0:
            usage[target] = value
    seconds = measurement.get("seconds")
    if (type(seconds) is int or type(seconds) is float) and seconds >= 0:
        usage["duration_ms"] = int(float(seconds) * 1000)
    banked = measurement.get("spans")
    reused = usage.get("spans_reused", 0)
    if type(banked) is int and banked >= reused:
        usage["spans_banked"] = banked - reused
    cost = measurement.get("rate_at_api_pricing_usd")
    if (type(cost) is int or type(cost) is float) and math.isfinite(cost) and cost >= 0:
        usage["cost_usd"] = float(cost)
    codes = measurement.get("inner_codes")
    if isinstance(codes, dict):
        # The codes the runner's local checks refused before each answer: a mapping for the call's detail and
        # the supervisor's facts, bounded, never summed as a counter.
        usage["inner_codes"] = {
            str(code)[:MAX_CODE_CHARS]: count
            for code, count in list(codes.items())[:MAX_INNER_CODES] if type(count) is int and count > 0
        }
    return usage


class ClaudeRunnerServicePart(CodexRunnerShared):
    """The task handling and the request loop that ClaudeRunner inherits."""

    def handle(self, request: dict[str, Any]) -> None:
        """Carry one assigned task to a terminal event."""

        task_id = str(request.get("task_id"))
        execution_id = request.get("execution_id")
        packet = request.get("packet")
        if not isinstance(packet, dict):
            _emit(
                {"type": "task/failed", "protocol": PROTOCOL, "execution_id": execution_id,
                 "task_id": task_id, "retryable": False, "error": word('runtime.reprose_engine.answer.request_carried_packet')},
                self.write_lock,
            )
            return
        if self.tripped:
            # Non-retryable on purpose: a retryable refusal is resubmitted until the policy's
            # attempt limit is spent, which multiplies the cost of a provider that is already
            # refusing. The lane returns to the pool for a later, healthier run instead.
            _emit(
                {"type": "task/failed", "protocol": PROTOCOL, "execution_id": execution_id,
                 "task_id": task_id, "retryable": False,
                 "error": bounded_text(self.tripped, 400, label="runner-error")},
                self.write_lock,
            )
            return
        _emit(
            {"type": "task/started", "protocol": PROTOCOL, "execution_id": execution_id,
             "task_id": task_id},
            self.write_lock,
        )
        try:
            patches, measurement = self._solve(
                packet, task_id, self._reporter(execution_id, task_id)
            )
        except ProviderInvocationError as exc:
            outcome = "timeout" if exc.failure_kind == "timeout" else "error"
            self._note_failure(exc.display_reason)
            retryable = outcome == "timeout" or not self.tripped
            _emit(
                {"type": "task/failed", "protocol": PROTOCOL, "execution_id": execution_id,
             "task_id": task_id, "retryable": retryable,
                 "error": bounded_text(exc.display_reason, 400, label="runner-error")},
                self.write_lock,
            )
            return
        except Exception as exc:  # noqa: BLE001 - any failure is a protocol failure event
            self._note_failure(shown_error(exc))
            error = bounded_text(shown_error(exc), 400, label="runner-error")
            _emit(
                {"type": "task/failed", "protocol": PROTOCOL, "execution_id": execution_id,
                 "task_id": task_id, "retryable": not self.tripped, "error": error},
                self.write_lock,
            )
            return
        if task_id in self.cancelled:
            self.cancelled.discard(task_id)
            _emit(
                {"type": "task/interrupted", "protocol": PROTOCOL,
                 "execution_id": execution_id, "task_id": task_id},
                self.write_lock,
            )
            return
        _emit(
            {"type": "task/completed", "protocol": PROTOCOL, "execution_id": execution_id,
             "task_id": task_id, "patches": patches, "usage": _usage(measurement)},
            self.write_lock,
        )

    def serve(self) -> int:
        """Announce readiness, then carry every request that arrives until stdin closes."""

        _emit(
            {"type": "runner/ready", "protocol": PROTOCOL,
             "capabilities": ["one-task", "live-calls-v1"]},
            self.write_lock,
        )
        for raw_line in sys.stdin.buffer:
            line = raw_line.strip()
            if not line:
                continue
            try:
                request = json.loads(line.decode("utf-8"))
            except ValueError:
                continue
            if not isinstance(request, dict):
                continue
            kind = request.get("type")
            if kind == "task/cancel":
                self.cancelled.add(str(request.get("task_id")))
                continue
            if kind == "task/start":
                self.handle(request)
        return 0
