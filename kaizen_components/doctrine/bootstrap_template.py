"""Read the BOOTSTRAP.md template into ordered sections that each name the outputs they render into.

The template is hand-authored under docs/. A level-two heading opens a section and the bytes before
the first one are the preamble, ordinal 0. A section marker, one HTML comment on the first non-blank
line after the heading, names the output stems the section renders into; a section without one
renders into every output. The progressive disclosure region is a pair of markers with nothing
between them, filled per output by the renderer. Kind-specific critical selectors stay as authored.
"""

from __future__ import annotations

from kaizen_components import message_display as display
from kaizen_components.denial_display import attach_denial

import hashlib
import json
import re
from dataclasses import dataclass
from typing import NoReturn

from ..denials import KaizenDenied

TEMPLATE_PATH = "docs/BOOTSTRAP.md"
BASELINE_STEMS = ("agents", "claude")
# These root files carry local session context and are outside doctrine drift comparisons.
LOCAL_INSTRUCTION_FILES = frozenset({"AGENTS.md", "CLAUDE.md"})
ALL = "all"
DISCLOSURE_OPEN = b"<!-- kaizen-disclosure -->"
DISCLOSURE_CLOSE = b"<!-- /kaizen-disclosure -->"
SECTION_MARKER = re.compile(rb"^<!--[ \t]*kaizen-section[ \t]+(.*?)[ \t]*-->[ \t]*$")
HEADING = re.compile(rb"^## [ \t]*(.*?)[ \t]*$")
CRITICAL_LINE = re.compile(rb"\{\{critical:(definitions|rules)\}\}")
CRITICAL_REASON = "each critical kind selector must appear once on a standalone top-level line"
STEM = re.compile(r"[a-z][a-z0-9_-]*")
ACTION = (
    "mark a section on the first non-blank line after its level-two heading with "
    '<!-- kaizen-section {"targets": ["all"]} --> or a list of lowercase output stems, keep exactly one '
    "empty progressive disclosure region, and keep each critical selector on its own top-level line"
)


@dataclass(frozen=True)
class Section:
    ordinal: int
    heading: str
    targets: tuple[str, ...]
    start: int
    end: int
    body: bytes

    def renders_into(self, stem: str) -> bool:
        return ALL in self.targets or stem in self.targets


@dataclass(frozen=True)
class Template:
    source: str
    sha256: str
    sections: tuple[Section, ...]


def output_name(stem: str) -> str:
    return stem.upper() + ".md"


def stems(target_lists) -> tuple[str, ...]:
    """Every output stem the sections render into: the baseline stems plus each other stem a section names."""
    found = set(BASELINE_STEMS)
    for targets in target_lists:
        found.update(target for target in targets if target != ALL)
    return tuple(sorted(found))


def outputs(target_lists) -> tuple[str, ...]:
    """The output file names for those stems."""
    return tuple(output_name(stem) for stem in stems(target_lists))


_OWNED_ACTION = ACTION


_OWNED_CRITICAL_REASON = CRITICAL_REASON


def _critical_reason():
    if CRITICAL_REASON is not _OWNED_CRITICAL_REASON:
        return CRITICAL_REASON
    return display.text('core.manage.bootstrap_messages.template.critical')


def _action():
    """Keep explicitly replaced module wording opaque."""
    if ACTION is not _OWNED_ACTION:
        return ACTION
    return display.text('core.manage.bootstrap_messages.template.action', declaration='<!-- kaizen-section {"targets": ["all"]} -->')


def _deny(reason: str | display.Message, source: str, line: int | None = None, **details) -> NoReturn:
    action = _action()
    fields: dict[str, str | int] = {'reason': reason.canonical if isinstance(reason, display.Message) else reason,
                                    'source': source}
    if line is not None:
        fields['line'] = line
    raise attach_denial(KaizenDenied("DENIED_BOOTSTRAP_TEMPLATE", {
        **fields, **details, 'required_action': action.canonical if isinstance(action, display.Message) else action,
    }, exit_code=2), reason=reason, required_action=action)


def _targets(payload: bytes, source: str, line: int) -> tuple[str, ...]:
    try:
        value = json.loads(payload.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        _deny(display.text('core.manage.bootstrap_messages.template.json'), source, line)
    if not isinstance(value, dict) or set(value) != {"targets"}:
        _deny(display.text('core.manage.bootstrap_messages.template.fields'), source, line)
    targets = value["targets"]
    if not isinstance(targets, list) or not targets:
        _deny(display.text('core.manage.bootstrap_messages.template.targets'), source, line)
    seen: list[str] = []
    for target in targets:
        if not isinstance(target, str) or (target != ALL and STEM.fullmatch(target) is None):
            _deny(display.text('core.manage.bootstrap_messages.template.target'), source, line, target=target)
        if target in seen:
            _deny(display.text('core.manage.bootstrap_messages.template.duplicate_target'), source, line, target=target)
        seen.append(target)
    if ALL in seen and len(seen) > 1:
        _deny(display.text('core.manage.bootstrap_messages.template.all'), source, line)
    return tuple(seen)


def _prose_indexes(lines: list[bytes]) -> list[int]:
    """Indexes of every line outside a fenced code block."""
    fence, indexes = None, []
    for index, line in enumerate(lines):
        stripped = line.strip()
        if fence is None and stripped[:3] in (b"```", b"~~~"):
            fence = stripped[:3]
        elif fence is not None:
            if stripped.startswith(fence):
                fence = None
        else:
            indexes.append(index)
    return indexes


def _check_region_and_selectors(lines: list[bytes], prose: list[int], source: str) -> None:
    opens = [index for index in prose if lines[index].strip() == DISCLOSURE_OPEN]
    closes = [index for index in prose if lines[index].strip() == DISCLOSURE_CLOSE]
    if len(opens) != 1 or len(closes) != 1:
        _deny(display.text('core.manage.bootstrap_messages.template.region_count'), source, opens=len(opens), closes=len(closes))
    if closes[0] < opens[0]:
        _deny(display.text('core.manage.bootstrap_messages.template.region_order'), source, closes[0] + 1)
    for index in range(opens[0] + 1, closes[0]):
        if lines[index].strip():
            _deny(display.text('core.manage.bootstrap_messages.template.region_empty'), source, index + 1)
    critical = set()
    for index in (index for index in prose if b"{{critical" in lines[index]):
        match = CRITICAL_LINE.fullmatch(lines[index])
        if match is None or match[1] in critical:
            _deny(_critical_reason(), source, index + 1)
        critical.add(match[1])


def read_template(raw: bytes, source: str) -> Template:
    """Split the template at level-two headings and read each section's targets."""
    if b"\r" in raw:
        _deny(display.text('core.manage.bootstrap_messages.template.line_endings'), source, raw[: raw.index(b"\r")].count(b"\n") + 1)
    lines = raw.split(b"\n")
    offsets = [0]
    for line in lines:
        offsets.append(offsets[-1] + len(line) + 1)
    offsets[-1] = len(raw)
    prose = _prose_indexes(lines)
    _check_region_and_selectors(lines, prose, source)
    bounds = [0] + [index for index in prose if HEADING.match(lines[index])] + [len(lines)]
    sections: list[Section] = []
    for ordinal in range(len(bounds) - 1):
        first, last = bounds[ordinal], bounds[ordinal + 1]
        heading = ""
        if ordinal:
            match = HEADING.match(lines[first])
            assert match is not None
            heading = match[1].decode("utf-8")
        targets: tuple[str, ...] = (ALL,)
        marker: int | None = None
        content = range(first + 1 if ordinal else first, last)
        leading = next((index for index in content if lines[index].strip()), None)
        for index in content:
            match = SECTION_MARKER.match(lines[index]) if index in prose else None
            if match is None:
                continue
            if ordinal == 0 or index != leading:
                _deny(display.text('core.manage.bootstrap_messages.template.marker_position'), source, index + 1)
            targets, marker = _targets(match[1], source, index + 1), index
        start, end = offsets[first], offsets[last]
        body = raw[start:end]
        if marker is not None:
            body = raw[start:offsets[marker]] + raw[offsets[marker + 1]:end]
        sections.append(Section(ordinal, heading, targets, start, end, body))
    return Template(source, hashlib.sha256(raw).hexdigest(), tuple(sections))
