"""The citation grammar: a place in a document, written as text.

    kaizen_components/plan_qa_records.py:248 @fd340f2 #a3f9e1

A repository-relative path, one line or a line range, an edition that fixes the document at a
point in its history, and a pincite that abbreviates the hash of the cited lines. Omitting the
line reference cites the whole file. The edition is a commit for code and a record timestamp
for an observed transcript; the caller names which edition kinds its record admits. Short
forms stand in a sequence for the preceding citation: ``id.:301`` keeps its path and edition
with new lines, and ``id.`` keeps its lines as well.

Parsing, validation, and rendering live here. Nothing here touches a process, a socket, or
the database; hashing a cited span against a tree is citation_evidence.
"""

from __future__ import annotations

from kaizen_components.language_text import word

import re
from dataclasses import dataclass
from functools import lru_cache
from typing import Any, NoReturn

from .denials import KaizenDenied

EDITION_KINDS: dict[str, str] = {
    "commit": r"[0-9a-fA-F]{7,64}",
    "timestamp": r"\d{4}-\d{2}-\d{2}T[0-9:.+Z-]+",
}
_EDITION_NAMES = {"commit": 'runtime.savmi.citation.edition_commit', "timestamp": 'runtime.savmi.citation.edition_timestamp'}
_PINCITE = r"[0-9a-fA-F]{6,64}"
_COMMIT = re.compile(EDITION_KINDS["commit"])
_SHORT_LINE = re.compile(
    r"^id\.:(?P<start>\d+)(?:-(?P<end>\d+))?(?:\s+#(?P<pincite>" + _PINCITE + r"))?$"
)
_SHORT_SAME = re.compile(r"^id\.(?:\s+#(?P<pincite>" + _PINCITE + r"))?$")


@dataclass(frozen=True)
class Citation:
    """One parsed citation, a short form already expanded against its predecessor."""

    cited_text: str
    path: str
    line_start: int | None
    line_end: int | None
    edition: str | None
    pincite: str | None

    @property
    def whole_file(self) -> bool:
        return self.line_start is None

    @property
    def line_span(self) -> tuple[int, int] | None:
        """The cited lines as (start, end), or None when the citation cites the whole file."""
        if self.line_start is None:
            return None
        return self.line_start, self.line_start if self.line_end is None else self.line_end

    @property
    def is_commit(self) -> bool:
        return self.edition is not None and _COMMIT.fullmatch(self.edition) is not None

    @property
    def uncommitted(self) -> bool:
        return not self.is_commit


def _deny(text: str, reason: str) -> NoReturn:
    raise KaizenDenied("DENIED_CITATION_INVALID", {"citation": text, "reason": reason}, exit_code=2)


@lru_cache(maxsize=None)
def _grammar(admit: tuple[str, ...]) -> re.Pattern[str]:
    unknown = [kind for kind in admit if kind not in EDITION_KINDS]
    if unknown or not admit:
        raise ValueError(f"admitted editions must be kinds in EDITION_KINDS: {admit!r}")
    edition = "|".join(EDITION_KINDS[kind] for kind in admit)
    return re.compile(
        r"^(?P<path>[^\s:@#]+)"
        r"(?::(?P<start>\d+)(?:-(?P<end>\d+))?)?"
        r"(?:\s+@(?P<edition>" + edition + r"))?"
        r"(?:\s+#(?P<pincite>" + _PINCITE + r"))?$"
    )


def _shape(admit: tuple[str, ...]) -> str:
    names = word('runtime.savmi.citation.edition_or').join(word(_EDITION_NAMES[kind]) for kind in admit)
    return word('runtime.savmi.citation.shape', names=names)


def _short_form(text: str, prior: Citation) -> Citation:
    short_line = _SHORT_LINE.match(text)
    if short_line:
        start = int(short_line.group("start"))
        end = int(short_line.group("end") or start)
        pincite = short_line.group("pincite")
    else:
        start, end = prior.line_start, prior.line_end
        same = _SHORT_SAME.match(text)
        assert same is not None
        pincite = same.group("pincite")
    if start is not None and end is not None and (start < 1 or end < start):
        _deny(text, word('runtime.savmi.citation.line_range'))
    return Citation(
        cited_text=text, path=prior.path, line_start=start, line_end=end,
        edition=prior.edition, pincite=pincite.lower() if pincite else None,
    )


def parse_citation(
    text: Any, admit: tuple[str, ...] = ("commit",), short_forms: bool = False,
    prior: Citation | None = None,
) -> Citation:
    """Parse one citation field.

    With ``short_forms`` a short form expands against ``prior``, the preceding citation of the
    same sequence, and a short form with no predecessor is denied. Without it a short form is
    denied outright, which is the rule for a lone field such as an evidence reference.
    """

    citation = " ".join(str(text).split())
    if not citation:
        _deny(citation, word('runtime.savmi.citation.empty'))
    if _SHORT_LINE.match(citation) or _SHORT_SAME.match(citation):
        if not short_forms:
            _deny(citation, word('runtime.savmi.citation.short_lone'))
        if prior is None:
            _deny(citation, word('runtime.savmi.citation.short_prior'))
        return _short_form(citation, prior)
    match = _grammar(tuple(admit)).match(citation)
    if match is None:
        _deny(citation, _shape(tuple(admit)))
    path = match.group("path")
    if "/" not in path and "." not in path:
        _deny(citation, word('runtime.savmi.citation.path'))
    start = int(match.group("start")) if match.group("start") else None
    end = int(match.group("end")) if match.group("end") else start
    if start is not None and end is not None and (start < 1 or end < start):
        _deny(citation, word('runtime.savmi.citation.line_range'))
    edition = match.group("edition")
    if edition and _COMMIT.fullmatch(edition):
        edition = edition.lower()
    pincite = match.group("pincite")
    return Citation(
        cited_text=citation, path=path.replace("\\", "/"), line_start=start, line_end=end,
        edition=edition, pincite=pincite.lower() if pincite else None,
    )


def parse_citations(texts: list[Any], admit: tuple[str, ...] = ("commit",)) -> list[Citation]:
    """Parse one sequence of citations, expanding each short form against its predecessor."""

    citations: list[Citation] = []
    for text in texts:
        prior = citations[-1] if citations else None
        citations.append(parse_citation(text, admit, short_forms=True, prior=prior))
    return citations


def validate_evidence_ref(text: Any) -> str:
    """Deny an evidence reference that is not one well-formed citation; return it normalized.

    An evidence reference cites code at a commit or an observed record at its timestamp, so
    both edition kinds are admitted, and a short form has no predecessor to expand against.
    """

    return format_citation(parse_citation(text, admit=("commit", "timestamp")))


def _lines(citation: Citation) -> str:
    if citation.line_start is None:
        return ""
    if citation.line_end is None or citation.line_end == citation.line_start:
        return f":{citation.line_start}"
    return f":{citation.line_start}-{citation.line_end}"


def format_citation(citation: Citation) -> str:
    """Render the full form; parsing the result gives the same fields back."""

    text = citation.path + _lines(citation)
    if citation.edition:
        text += f" @{citation.edition}"
    if citation.pincite:
        text += f" #{citation.pincite}"
    return text


def format_sequence(citations: list[Citation]) -> list[str]:
    """Render a sequence, using a short form wherever the predecessor's path and edition repeat."""

    texts: list[str] = []
    prior: Citation | None = None
    for citation in citations:
        same_document = (
            prior is not None
            and citation.path == prior.path
            and citation.edition == prior.edition
        )
        tail = f" #{citation.pincite}" if citation.pincite else ""
        if same_document and prior is not None and (citation.line_start, citation.line_end) == (
            prior.line_start, prior.line_end
        ):
            texts.append("id." + tail)
        elif same_document and citation.line_start is not None:
            texts.append("id." + _lines(citation) + tail)
        else:
            texts.append(format_citation(citation))
        prior = citation
    return texts


__all__ = [
    "Citation",
    "EDITION_KINDS",
    "format_citation",
    "format_sequence",
    "parse_citation",
    "parse_citations",
    "validate_evidence_ref",
]
