"""Apply active definitions to source views and retain rule-level explanations."""
from __future__ import annotations

from kaizen_components.message_display import (
    capture as owned_capture, exception as display_exception, text as owned_text,
)

from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from fnmatch import fnmatchcase

from .bounded_regex import ClassificationError, Pattern
from .catalog import active_catalog
from .matchers import match_ranges

_VIEW = ContextVar("reprose_content_view", default={})


def current_view():
    return _VIEW.get()


@dataclass(frozen=True)
class Match:
    start: int
    end: int
    rule_id: str
    action: str
    content_kind: str
    reason: str
    prose_boundary: bool = False


@contextmanager
def source_view(**values):
    token = _VIEW.set({**_VIEW.get(), **values})
    try:
        yield
    finally:
        _VIEW.reset(token)


def matching_rules(text: str, *, container: str = "inline", **context) -> tuple[Match, ...]:
    catalog = active_catalog()
    view = {**_VIEW.get(), **context}
    found = []
    for rule in catalog.rules:
        scope = rule.get("scope", {})
        if container not in scope.get("containers", ("inline",)):
            continue
        paths = scope.get("paths", ())
        if paths and not any(fnmatchcase(view.get("rel", "").casefold(), value.casefold()) for value in paths):
            continue
        if any(Pattern(scope[name], rule_id=rule["id"]).search(view.get(name) or "") is None
               for name in ("heading", "previous_line", "next_line") if name in scope):
            continue
        effect = rule["effect"]
        ranges = match_ranges(rule["match"], text, catalog.patterns, rule["id"])
        for start, end in ranges:
            found.append(Match(start, end, rule["id"], effect["action"],
                               effect["content_kind"], effect["reason"], effect.get("prose_boundary", False)))
    return tuple(sorted(found, key=lambda item: (item.start, item.end, item.rule_id)))


def preserved_ranges(text: str, *, container: str = "inline", defer_review: bool = False, **context):
    matches = matching_rules(text, container=container, **context)
    review = [item for item in matches if item.action == "review"]
    if review and not defer_review:
        item = review[0]
        raise display_exception(
            ClassificationError,
            'template.authority.ownership.review',
            rule_id=owned_capture(item.rule_id),
            start=owned_capture(item.start),
            end=owned_capture(item.end),
            reason=owned_capture(item.reason),
        )
    return [(item.start, item.end) for item in matches if item.action == "preserve"]


def preserved_file(rel: str) -> bool:
    return bool(preserved_ranges(rel, container="file", rel=rel)) or any(
        fnmatchcase(rel.casefold(), pattern.casefold())
        for pattern in _VIEW.get().get("functional_path_patterns", ())
    )


def preserved_line(value: str) -> bool:
    return any(start == 0 and end == len(value) for start, end in preserved_ranges(
        value, container="line", defer_review=True,
    ))
