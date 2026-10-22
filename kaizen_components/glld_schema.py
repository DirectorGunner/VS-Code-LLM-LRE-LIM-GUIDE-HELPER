"""Application-level reference declarations of the lesson pipeline: LEARNING, LEARNED, GOTCHA."""

from __future__ import annotations


GLLD_REFERENCES: list[tuple[str, str, str, str]] = [
    ("gotcha", "source_learned_id", "learned", "id"),
    ("gotcha", "fix_plan_id", "plans", "id"),
]


__all__ = ["GLLD_REFERENCES"]
