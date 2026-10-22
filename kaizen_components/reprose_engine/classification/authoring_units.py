"""Interpret template eligibility over source-owned logical units and ordered parts."""

from kaizen_components.language_text import word
from kaizen_components.message_display import (
    capture as owned_capture, exception as display_exception, text as owned_text,
)
from fnmatch import fnmatchcase

from .bounded_regex import ClassificationError, Pattern
from .catalog import active_catalog, pattern, using_catalog
from .matchers import match_ranges
from .ownership import source_view


def _select(unit, document, catalog, policies):
    matches = []
    container = "table_cell" if unit["cell_index"] is not None else "paragraph"
    if unit["kind"] not in {"paragraph", "cell"}:
        return None
    for policy in policies:
        scope = policy["scope"]
        if container not in scope["containers"]:
            continue
        if scope.get("paths") and not any(fnmatchcase(document.rel.casefold(), path.casefold()) for path in scope["paths"]):
            continue
        if "heading" in scope and not Pattern(scope["heading"], rule_id=policy["id"]).search(unit["spans"][0].heading or ""):
            continue
        if "match" in policy and not match_ranges(policy["match"], unit["source_raw"], catalog.patterns, policy["id"]):
            continue
        matches.append(policy)
    if not matches:
        return None
    highest = max(item["priority"] for item in matches)
    selected = [item for item in matches if item["priority"] == highest]
    if len(selected) != 1:
        raise display_exception(
            ClassificationError,
            'template.authority.authoring.ambiguous',
            rel=owned_capture(document.rel),
            line=owned_capture(unit['line_index']),
            policies=owned_capture([item['id'] for item in selected]),
        )
    return selected[0]


def authoring_units(document, *, catalog=None, policies=None, decisions=None):
    from ..verification.prose_units import _logical_prose_units

    catalog = catalog or active_catalog()
    policies = catalog.authoring if policies is None else policies
    if not policies:
        return []
    result = []
    with using_catalog(catalog), source_view(rel=document.rel, document=document):
        for unit in _logical_prose_units(document.spans, {}, document.text):
            policy = _select(unit, document, catalog, policies)
            decision = {"start": unit["start"], "end": unit["end"], "container": unit["kind"],
                        "policy_id": policy["id"] if policy else None, "eligible": False,
                        "reason": word('runtime.reprose_engine.classification.answer.authoring_policy_selects_structural')}
            if decisions is not None:
                decisions.append(decision)
            if policy is None:
                continue
            if unit["end"] - unit["start"] > policy["max_unit_chars"]:
                raise display_exception(
                    ClassificationError,
                    'template.authority.authoring.bound',
                    rel=owned_capture(document.rel),
                    line=owned_capture(unit['line_index']),
                    policy=owned_capture(policy['id']),
                )
            word_pattern = pattern(policy["word_pattern"])
            counts = {span.span_id: len(word_pattern.findall(span.text)) for span in unit["spans"]}
            eligible = [span for span in unit["spans"] if counts[span.span_id] >= policy["minimum_fragment_words"]]
            short = policy.get("short_fragment")
            if short:
                ranges = match_ranges(short["match"], unit["source_raw"], catalog.patterns, policy["id"])
                eligible = [span for span in eligible if counts[span.span_id] > short["maximum_words"] or any(
                    unit["start"] + start <= span.start and span.end <= unit["start"] + end for start, end in ranges
                )]
            word_count = sum(counts[span.span_id] for span in eligible)
            decision.update(words=word_count, minimum_unit_words=policy["minimum_unit_words"],
                            minimum_fragment_words=policy["minimum_fragment_words"],
                            excluded_part_ids=[span.span_id for span in unit["spans"] if span not in eligible],
                            reason=word('runtime.reprose_engine.classification.answer.selected_prose_below_templates'))
            if word_count < policy["minimum_unit_words"]:
                continue
            decision.update(eligible=True, reason=word('runtime.reprose_engine.classification.answer.selected_authoring_policy'))
            parts, cursor = [], unit["start"]
            for span in eligible:
                if cursor < span.start:
                    parts.append({"kind": "immutable", "start": cursor, "end": span.start,
                                  "text": document.text[cursor:span.start]})
                parts.append({"kind": "editable", "start": span.start, "end": span.end,
                              "span_id": span.span_id, "text": span.text,
                              "allow_unchanged": len(eligible) > 1 and counts[span.span_id] <= policy["unchanged_fragment_max_words"]})
                cursor = span.end
            if cursor < unit["end"]:
                parts.append({"kind": "immutable", "start": cursor, "end": unit["end"],
                              "text": document.text[cursor:unit["end"]]})
            result.append({"unit_id": f"unit-{unit['start']}-{unit['end']}", "policy_id": policy["id"],
                           "policy_revision": policy["revision"], "presentation": policy["presentation"],
                           "container": unit["kind"], "line_index": unit["line_index"],
                           "heading": eligible[0].heading, "parts": parts})
    return result


def part_authority(units):
    return {part["span_id"]: {"unit_id": unit["unit_id"], "allow_unchanged": part["allow_unchanged"]}
            for unit in units for part in unit["parts"] if part["kind"] == "editable"}


def unchanged_parts(document):
    return {key for key, value in part_authority(authoring_units(document)).items() if value["allow_unchanged"]}
