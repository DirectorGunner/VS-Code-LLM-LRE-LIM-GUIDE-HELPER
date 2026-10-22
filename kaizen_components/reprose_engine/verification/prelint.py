"""Fail-closed pre-acceptance linter for one span rewrite.

Catches common defect classes before integration. A warning returns the lane to author repair; the deterministic
verifier remains the final publication authority. A note is a judgment the gate leaves to others: the negation and
modality differences of ``meaning_checks``, which the whole-file verifier records as review findings for the
supervisor, and the tense or voice shifts only the author can judge.

Checks cover modality and negation (as notes), protected tokens and numbers, originality, repetition, no-op
replacements, and unusual length.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from kaizen_components.paths import shown_error
from . import meaning_checks
from .meaning_checks import _CODE_SPAN_RE, _WORD_RE, _normalize, _words
from .prose_findings import SpanAuthorityError, _prelint_fidelity_findings, _submission_prelint
from .text_signatures import _longest_common_word_run, _word_occurrences


def _first_alpha_word(text: str) -> str | None:
    stripped = _CODE_SPAN_RE.sub(" ", text)
    for match in _WORD_RE.finditer(stripped):
        return match.group(0)
    return None


def lint_span(
    source: str,
    replacement: str,
    *,
    run_words: int = 13,
    include_fidelity: bool = True,
    include_negation: bool = True,
    include_verbatim: bool = True,
) -> dict:
    """Return {"warnings": [...], "notes": [...]}.

    A warning marks a change a deterministic gate rejects, and the author loop treats it as fix-or-justify. A note
    marks a judgment the gate leaves to others: a negation or modality difference no declared equivalence resolved,
    which the whole-file verifier records for review, or a tense or voice shift that passes on an API description
    and fails on console-command text.
    """
    warnings: list[dict] = []
    notes: list[dict] = []

    def warn(code: str, detail: str, **details: object) -> None:
        warnings.append({"code": code, "detail": detail, **details})

    def note(code: str, detail: str, **details: object) -> None:
        notes.append({"code": code, "detail": detail, **details})

    if _normalize(source) == _normalize(replacement):
        warn("NOOP_RISK", "replacement is normalized-identical to source")

    notes.extend(meaning_checks.modality_findings(source, replacement))
    if include_negation:
        notes.extend(meaning_checks.negation_findings(source, replacement))

    if include_fidelity:
        warnings.extend(_prelint_fidelity_findings(source, replacement))

    # leading-verb inflection: note tier. Reviewers accepted Set->Sets on API
    # descriptions but rejected Toggle->Toggles on console-command text; only
    # the author can tell which kind of span this is.
    sf, rf = _first_alpha_word(source), _first_alpha_word(replacement)
    if sf and rf and sf.lower() != rf.lower():
        sl, rl = sf.lower(), rf.lower()
        if sl + "s" == rl or rl + "s" == sl or sl + "es" == rl or rl + "es" == sl:
            note(
                "IMPERATIVE_DRIFT",
                f"leading verb '{sf}' -> '{rf}': KEEP imperative if this describes "
                "a console/exec command; acceptable for API descriptions",
            )

    # verbatim run (approximate; verifier is authoritative). The runner switches this span-alone run off and
    # measures the unit's authored spans through the verifier's own overlap instead.
    src_all = _words(source)
    rep_all = _words(replacement)
    if include_verbatim:
        run = _longest_common_word_run(
            _word_occurrences(source), _word_occurrences(replacement)
        )
        if int(run["run_length"]) >= run_words:
            warn(
                "VERBATIM_RUN",
                f"{run['run_length']} consecutive shared words (limit {run_words})",
                **run,
                limit=run_words,
            )

    # repeated word run in the replacement
    rep_matches = list(_WORD_RE.finditer(replacement))
    streak = 1
    for previous, current in zip(rep_matches, rep_matches[1:]):
        separator = replacement[previous.end():current.start()]
        adjacent = bool(separator) and separator.isspace()
        streak = streak + 1 if adjacent and current.group().lower() == previous.group().lower() else 1
        if streak >= 3:
            warn("REPEATED_WORD", f"'{current.group().lower()}' repeated {streak}x in a row")
            break

    # length anomaly
    if src_all:
        ratio = len(rep_all) / len(src_all)
        if ratio < 0.40 or ratio > 2.60:
            note("LENGTH_ANOMALY", f"replacement is {ratio:.2f}x source word count")

    return {"warnings": warnings, "notes": notes}


def lint_submission(
    prepared: object,
    patches: Sequence[Mapping[str, str]],
    *,
    run_words: int = 13,
) -> dict[str, list[dict]]:
    """Prelint one authenticated prepared submission at its true ownership levels: each span's warnings and notes,
    then each logical unit's negation notes and fidelity warnings."""

    try:
        from ..campaign.configuration import PreparedSource
        from ..classification.catalog import active_catalog, using_catalog

        if type(prepared) is not PreparedSource:
            raise TypeError("prepared must be an authenticated PreparedSource")
        with using_catalog(prepared.content_catalog or active_catalog()):
            return _submission_prelint(
                prepared,
                patches,
                lambda source, candidate: lint_span(
                    source, candidate, run_words=run_words, include_fidelity=False, include_negation=False
                ),
                lambda source, candidate: {
                    "warnings": [], "notes": meaning_checks.negation_findings(source, candidate),
                },
            )
    except SpanAuthorityError as exc:
        raise PrelintAuthorityError(shown_error(exc), details=exc.details) from exc
    except (AttributeError, KeyError, TypeError, ValueError) as exc:
        raise PrelintError(shown_error(exc)) from exc


class PrelintError(ValueError):
    """The packet or patch envelope cannot be interpreted safely."""


class PrelintAuthorityError(PrelintError):
    """A valid patch envelope names a different ordered source-span authority."""

    def __init__(self, message: str, *, details: Mapping[str, object]) -> None:
        super().__init__(message)
        self.details = dict(details)


__all__ = ["lint_span", "lint_submission"]
