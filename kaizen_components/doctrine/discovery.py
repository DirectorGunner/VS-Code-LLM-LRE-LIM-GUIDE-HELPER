"""Discover marked doctrine and design references within the bounded source roots."""

from __future__ import annotations

from kaizen_components import message_display as display
from kaizen_components.denial_display import attach_denial

from dataclasses import dataclass
from pathlib import Path

from ..denials import KaizenDenied
from .document_metadata import directives, document_kind, invalid, markdown_tokens
from .markdown_records import parse_records

FIXED_RULE_DOCS: tuple[tuple[str, str], ...] = (
    ("INS", "setup/SETUP.md"),
    ("KS", "docs/KAIZEN_SYSTEM.md"),
)


@dataclass(frozen=True)
class Document:
    path: str
    raw: bytes
    text: str
    kind: str
    family: str = ""


def _projection_denial(code, fields, *, exit_code):
    action = fields["required_action"]
    canonical = action.canonical if isinstance(action, display.Message) else action
    return attach_denial(KaizenDenied(code, {**fields, "required_action": canonical}, exit_code=exit_code),
                         required_action=action)


def read_documents(repo_root: Path) -> tuple[Document, ...]:
    """Classify and parse one immutable byte snapshot of each admitted source."""
    fixed = {path: family for family, path in FIXED_RULE_DOCS}
    candidates = sorted(path.relative_to(repo_root).as_posix()
                        for path in (repo_root / "docs").glob("*")
                        if path.is_file() and path.suffix in {".md", ".html"}
                        and path.relative_to(repo_root).as_posix() not in fixed)
    candidates.extend(fixed)
    documents = []
    for relative in candidates:
        path = repo_root / relative
        try:
            raw = path.read_bytes()
            text = raw.decode("utf-8")
        except (OSError, UnicodeDecodeError) as error:
            raise _projection_denial("DENIED_DOCTRINE_DOC_MISSING", {
                "source_doc": relative, "reason": type(error).__name__,
                "required_action": display.text('core.manage.projection_messages.discovery.read'),
            }, exit_code=2) from error
        kind = document_kind(text, relative)
        family = fixed.get(relative, "")
        if family and kind != "rules":
            invalid(relative, display.text('core.manage.projection_messages.discovery.marker'))
        if family and any(name != "document" for name, _data, _span in
                          directives(markdown_tokens(text, relative), relative)):
            invalid(relative, display.text('core.manage.projection_messages.discovery.format'))
        if kind is None:
            continue
        if kind == "rules" and not family:
            records = parse_records(text, relative, "rule")
            families = {record.metadata["id"].split("-")[0] for record in records}
            if len(families) != 1:
                invalid(relative, display.text('core.manage.projection_messages.discovery.family'))
            family = families.pop()
        documents.append(Document(relative, raw, text, kind, family))
    return tuple(documents)


def discover_documents(repo_root: Path) -> tuple[tuple, tuple, tuple]:
    """Return ordered rule (family, path), definition path, and tracked source tuples."""
    documents = read_documents(Path(repo_root))
    return (tuple((doc.family, doc.path) for doc in documents if doc.kind == "rules"),
            tuple(doc.path for doc in documents if doc.kind == "definitions"),
            tuple(doc.path for doc in documents))
