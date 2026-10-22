"""Track one submitted monitor-runner task's immutable identity and progress."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any
from typing import Mapping


@dataclass(slots=True)
class RunnerTaskState:
    execution_id: str
    spans_total: int
    started: bool = False
    spans_processed: int = -1

    def validate_nonterminal(self, event: Mapping[str, Any]) -> str | None:
        event_type = event["type"]
        if event_type == "task/started":
            if self.started or self.spans_processed >= 0:
                return "task/started is duplicated or out of order"
            self.started = True
            return None
        if event_type != "task/progress":
            return None
        progress = event["spans_processed"]
        if progress > self.spans_total:
            return "task/progress exceeds the assigned span count"
        if progress < self.spans_processed:
            return "task/progress regressed"
        self.spans_processed = progress
        return None


__all__ = ("RunnerTaskState",)
