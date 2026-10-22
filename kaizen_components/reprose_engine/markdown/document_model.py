"""Span, document, and internal record types the source-owned Markdown parser publishes."""

from __future__ import annotations

import re
from dataclasses import dataclass
from hashlib import sha256
from typing import Any
from typing import Final


UTF8_BOM: Final = b"\xef\xbb\xbf"


PACKET_SCHEMA_VERSION: Final = 1


_CONTEXT_CHARS: Final = 96


_PROSE_RUN_WORDS: Final = 13


_WORD_RE = re.compile(
    r"[^\W_]+(?:['\u2019][^\W_]+)*|\d+(?:[._-]\d+)*",
    re.UNICODE,
)


class MarkdownError(ValueError):
    """Base class for deterministic Markdown contract violations."""


class PatchError(MarkdownError):
    """Raised when a patch attempts to alter non-prose structure."""


@dataclass(frozen=True, slots=True)
class Span:
    """One exact, gapless character range in a parsed document.

    Offsets are character offsets in :attr:`Document.text`, which excludes a
    leading UTF-8 BOM.  ``kind`` is either ``"immutable"`` or ``"prose"``.
    Line indexes are one-based; table cell indexes are zero-based.
    """

    span_id: str
    kind: str
    start: int
    end: int
    text: str
    line_index: int
    cell_index: int | None
    heading: str | None
    context: str

    @property
    def editable(self) -> bool:
        return self.kind == "prose"

    @property
    def length(self) -> int:
        return self.end - self.start

    def to_packet(self) -> dict[str, Any]:
        """Return a JSON-compatible, order-independent span record."""

        return {
            "cell_index": self.cell_index,
            "context": self.context,
            "editable": self.editable,
            "end": self.end,
            "heading": self.heading,
            "kind": self.kind,
            "line_index": self.line_index,
            "span_id": self.span_id,
            "start": self.start,
            "text": self.text,
        }


@dataclass(frozen=True, slots=True)
class Document:
    """A strict UTF-8 source document and its complete span partition."""

    raw: bytes
    text: str
    rel: str
    spans: tuple[Span, ...]
    bom: bytes
    newline_sequences: tuple[str, ...]
    newline_style: str | None
    final_newline: str | None
    content_catalog_sha256: str = ""
    content_profile: str = ""

    @property
    def editable_spans(self) -> tuple[Span, ...]:
        return tuple(span for span in self.spans if span.editable)

    @property
    def prose_spans(self) -> tuple[Span, ...]:
        return self.editable_spans

    @property
    def immutable_spans(self) -> tuple[Span, ...]:
        return tuple(span for span in self.spans if not span.editable)

    @property
    def source_sha256(self) -> str:
        return sha256(self.raw).hexdigest()

    def to_packet(self, *, editable_only: bool = False) -> dict[str, Any]:
        """Return a deterministic JSON-compatible document packet.

        Complete packets are useful for verifier alignment.  Author callers
        that must receive only rewriteable material can request
        ``editable_only=True`` without changing span identities.
        """

        selected = self.editable_spans if editable_only else self.spans
        return {
            "bom": self.bom.hex(),
            "encoding": "utf-8",
            "final_newline": self.final_newline,
            "newline_sequences": list(self.newline_sequences),
            "newline_style": self.newline_style,
            "prose_span_count": len(self.editable_spans),
            "rel": self.rel,
            "schema_version": PACKET_SCHEMA_VERSION,
            "source_sha256": self.source_sha256,
            "span_count": len(self.spans),
            "spans": [span.to_packet() for span in selected],
        }


@dataclass(frozen=True, slots=True)
class _Line:
    index: int
    start: int
    body_end: int
    end: int
    body: str
    newline: str


@dataclass(frozen=True, slots=True)
class _Cell:
    start: int
    end: int


@dataclass(frozen=True, slots=True)
class _LexedRow:
    cells: tuple[_Cell, ...]
    ambiguous: bool = False


@dataclass(frozen=True, slots=True)
class _TableData:
    row: _LexedRow
    narrative_columns: frozenset[int]
    logical_columns: tuple[int, ...]


@dataclass(frozen=True, slots=True)
class _HeadingData:
    title_start: int
    title_end: int


@dataclass(frozen=True, slots=True)
class _LinkData:
    start: int
    end: int
    label_start: int
    label_end: int
    is_image: bool
    form: str
    identity_start: int | None
    identity_end: int | None
    complete: bool

    @property
    def label_is_identity(self) -> bool:
        return self.form in {"collapsed-reference", "shortcut-reference"}

    @property
    def label_is_rewriteable(self) -> bool:
        return (
            self.complete
            and self.form in {"inline", "full-reference"}
            and self.label_end > self.label_start
        )


@dataclass(frozen=True, slots=True)
class _ContainerView:
    """A line after immutable blockquote/list/indentation containers."""

    content_start: int
    content: str
    container_key: tuple[str, ...]
    indented_code: bool


@dataclass(frozen=True, slots=True)
class _Segment:
    kind: str
    start: int
    end: int
    line_index: int
    cell_index: int | None
    heading: str | None
    context: str
