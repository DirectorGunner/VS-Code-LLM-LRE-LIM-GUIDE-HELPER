"""Render each instruction file from the synced template sections that target it, the progressive disclosure list
of the published documents it lists and the critical doctrine items it carries."""

from kaizen_components import message_display as display
from kaizen_components.denial_display import attach_denial

import html
import itertools
import re
from urllib.parse import quote
from typing import NoReturn

from markdown_it import MarkdownIt

from ..denials import KaizenDenied
from .bootstrap_template import ALL, CRITICAL_LINE, DISCLOSURE_CLOSE, DISCLOSURE_OPEN, output_name, stems
from .item_metadata import critical_outputs, in_force
from .portable_metadata import document_targets, unique_documents, validate_document_metadata

CRITICAL_TEXT = {
    "selector": "each critical kind selector must appear once on a standalone top-level line",
    "missing": "published critical items require their kind selector in each output they render into",
}
ACTION = ("keep one empty progressive disclosure region in the template, and put {{critical:definitions}} and "
          "{{critical:rules}} each on its own line in every output that holds a critical item of that kind")


_OWNED_ACTION = ACTION


_OWNED_CRITICAL_TEXT = CRITICAL_TEXT
_DEFAULT_CRITICAL_TEXT = CRITICAL_TEXT.copy()


def _critical_reason(kind):
    value = CRITICAL_TEXT[kind]
    if CRITICAL_TEXT is not _OWNED_CRITICAL_TEXT or value is not _DEFAULT_CRITICAL_TEXT.get(kind):
        return value
    if kind == 'selector':
        return display.text('core.manage.bootstrap_messages.disclosure.critical_selector')
    if kind == 'missing':
        return display.text('core.manage.bootstrap_messages.disclosure.critical_missing')
    return value


def _action():
    """Keep explicitly replaced module wording opaque."""
    if ACTION is not _OWNED_ACTION:
        return ACTION
    return display.text('core.manage.bootstrap_messages.disclosure.action', definitions='{{critical:definitions}}', rules='{{critical:rules}}')


def _deny(reason, **details) -> NoReturn:
    action = _action()
    raise attach_denial(KaizenDenied("DENIED_RULE_DISCLOSURE", {
        'reason': reason.canonical if isinstance(reason, display.Message) else reason,
        **details, 'required_action': action.canonical if isinstance(action, display.Message) else action,
    }, exit_code=2), reason=reason, required_action=action)


def _label(text):
    return html.escape(text).replace("\\", "\\\\").replace("[", "\\[").replace("]", "\\]")


def _serves(outputs, stem: str) -> bool:
    """Whether a document's targets or an item's critical outputs include the output named by stem."""
    return ALL in outputs or stem in outputs


def render_disclosure_list(template: bytes, documents: list[tuple[str, dict]], stem: str) -> bytes:
    """Fill the progressive disclosure region with one line per project document with a loading condition whose
    targets include this output, linked relative to the root."""
    unique_documents(documents)
    if template.count(DISCLOSURE_OPEN) != 1 or template.count(DISCLOSURE_CLOSE) != 1:
        _deny(display.text('core.manage.bootstrap_messages.disclosure.region_count'))
    start, end = template.index(DISCLOSURE_OPEN) + len(DISCLOSURE_OPEN), template.index(DISCLOSURE_CLOSE)
    if end < start:
        _deny(display.text('core.manage.bootstrap_messages.disclosure.region_order'))
    lines = []
    for path, metadata in sorted(documents, key=lambda pair: pair[1]["document_id"]):
        metadata = validate_document_metadata(metadata, path)
        if metadata["scope"] != "project" or "load_when" not in metadata or \
                not _serves(document_targets(metadata), stem):
            continue
        link = quote(path, safe="/._-")
        line = f"- [{_label(metadata['title'])}]({link}): {_label(metadata['coverage'])}. {_label(metadata['load_when'])}."
        lines.append(line.encode("utf-8"))
    return template[:start] + b"\n" + b"\n".join(lines) + b"\n" + template[end:]


def _critical_text(identities, revisions: dict[str, dict], public: dict[str, dict]) -> bytes:
    """The critical items' bodies grouped by document in document order, each group under its document's title and
    each definition under its term one level below."""
    ordered = sorted(identities, key=lambda key: (revisions[key]["placement"]["document_id"],
                                                  revisions[key]["placement"]["order"], key))
    groups = []
    for document_id, members in itertools.groupby(ordered, key=lambda key: revisions[key]["placement"]["document_id"]):
        bodies = []
        for identity in members:
            record = revisions[identity]
            if record["kind"] == "definition":
                # A term labels its unchanged body; Markdown punctuation in the term stays literal.
                term = re.sub(r"([\\`*_{}\[\]()#+.!|>~-])", r"\\\1", record["term"].strip())
                bodies.append(("#### " + html.escape(term) + "\n\n").encode("utf-8") + record["body"].encode("utf-8"))
            else:
                bodies.append(record["body"].encode("utf-8"))
        title = ("### " + _label(public[document_id]["title"]) + "\n\n").encode("utf-8")
        groups.append(title + b"\n\n".join(bodies))
    return b"\n\n".join(groups)


def render_instructions(template: bytes, revisions: dict[str, dict], documents: list[tuple[str, dict]],
                        stem: str) -> bytes:
    """Caller supplies published selections; draft heads are never consulted by this renderer. The output named by stem
    lists the project documents whose targets include it and carries the critical items whose critical outputs include
    it."""
    public = {metadata["document_id"]: metadata for _, metadata in documents
              if metadata["scope"] == "project" and _serves(document_targets(metadata), stem)}
    for identity, record in revisions.items():
        document = public.get(record["placement"]["document_id"])
        if document is not None and record["audience"] == "project" and in_force(record["metadata"]) and \
                not critical_outputs(record["metadata"]) and not document.get("load_when"):
            _deny(display.text('core.manage.bootstrap_messages.disclosure.loading_condition'),
                  document_id=document["document_id"], entity_id=identity, target=stem)

    def listed_kind(record):
        document = public.get(record["placement"]["document_id"])
        return document["kind"] if document else None

    kinds = {"rule": "rules", "definition": "definitions"}
    critical = {plural: {identity for identity, record in revisions.items() if record["kind"] == kind
                        and record["audience"] == "project" and _serves(critical_outputs(record["metadata"]), stem)
                        and listed_kind(record) == plural}
                for kind, plural in kinds.items()}
    text = template.decode("utf-8")
    offsets = [0] + [match.end() for match in re.finditer(rb"\r\n|\r|\n", template)]
    if offsets[-1] != len(template):
        offsets.append(len(template))
    tokens = MarkdownIt("commonmark").parse(text)
    selectors, critical_seen = [], set()
    for token in tokens:
        if token.type != "inline" or not token.map or "{{critical" not in token.content:
            continue
        start, end = offsets[token.map[0]], offsets[token.map[1]]
        source_line = template[start:end].rstrip(b"\r\n")
        match = CRITICAL_LINE.fullmatch(source_line)
        if token.level != 1 or match is None or token.map[1] != token.map[0] + 1:
            _deny(_critical_reason('selector'))
        kind = match[1].decode("ascii")
        if kind in critical_seen:
            _deny(_critical_reason('selector'), kind=kind)
        critical_seen.add(kind)
        ending = b"\r\n" if template[start:end].endswith(b"\r\n") else b"\n" if template[start:end].endswith(b"\n") else b""
        selectors.append((start, end, kind, ending))
    for kind in critical:
        if critical[kind] and kind not in critical_seen:
            _deny(_critical_reason('missing'), kind=kind, entity_ids=sorted(critical[kind]))
    result = template
    for start, end, kind, ending in sorted(selectors, reverse=True):
        body = _critical_text(critical[kind], revisions, public)
        if body:
            result = result[:start] + body + ending + result[end:]
        else:
            result = result[:start] + result[_past_blank(result, start, end):]
    return result


def _past_blank(text: bytes, start: int, end: int) -> int:
    """Where an empty selector line's removal ends: past the blank line after it when the text starts there or a blank
    line precedes it, so the blank lines on its two sides become one."""
    if start == 0 or text[:start].endswith((b"\n\n", b"\r\n\r\n")):
        for blank in (b"\r\n", b"\n"):
            if text.startswith(blank, end):
                return end + len(blank)
    return end


def render_outputs(synced: dict, documents: list[tuple[str, dict]], revisions: dict[str, dict]) -> dict[str, bytes]:
    """One file per output the synced sections target: its sections in ordinal order, then the list and the rules."""
    sections = sorted(synced["sections"], key=lambda section: section["ordinal"])
    rendered = {}
    for stem in stems(section["targets"] for section in sections):
        template = b"".join(section["body"].encode("utf-8") for section in sections
                            if ALL in section["targets"] or stem in section["targets"])
        rendered[output_name(stem)] = render_instructions(render_disclosure_list(template, documents, stem), revisions,
                                                          documents, stem)
    return rendered
