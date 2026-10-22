"""Report filler: shadow word runs, repeated phrase cycles, near repeats, and single typos."""

from __future__ import annotations

from collections import Counter
from collections.abc import Sequence
from difflib import SequenceMatcher
from typing import Any
from .markdown_patterns import _COLON_NUMERIC_RE, _COORDINATE_TUPLE_RE, _NUMBER_UNIT_RE, _WORD_RE
from .verbatim_overlap import _alphanumeric_shadow, _alphanumeric_shadow_with_positions
from .verdicts import Finding, VerificationPolicy, _SpanView, _finding


def _filler_findings(
    span: _SpanView,
    candidate: str,
    policy: VerificationPolicy,
) -> list[Finding]:
    return _filler_text_findings(
        candidate,
        policy,
        source=span.text,
        span_id=span.span_id,
    )


def _numeric_shape_ranges(value: str) -> list[tuple[int, int]]:
    """Locate coordinate triples and colon composites, retaining decimal portions."""

    ranges = [match.span() for match in _COORDINATE_TUPLE_RE.finditer(value)]
    for match in _COLON_NUMERIC_RE.finditer(value):
        end = match.end()
        if value[end:end + 1] == "." and value[end + 1:end + 2].isdigit():
            final_component = value.rfind(":", match.start(), end) + 1
            number = _NUMBER_UNIT_RE.match(value, final_component)
            if number is not None:
                end = number.end()
        ranges.append((match.start(), end))
    return ranges


def _mask_source_preserved_numeric_shapes(source: str, candidate: str) -> str:
    """Hide exact source-count-limited numeric shapes, never bare numeric words."""

    remaining = Counter(source[start:end] for start, end in _numeric_shape_ranges(source))
    if not remaining:
        return candidate
    masked = list(candidate)
    for start, end in _numeric_shape_ranges(candidate):
        value = candidate[start:end]
        if remaining[value] <= 0:
            continue
        remaining[value] -= 1
        masked[start:end] = " " * (end - start)
    return "".join(masked)


_REPETITION_CODES = frozenset({"FID_REPEATED_WORD_RUN", "FID_REPEATED_PHRASE_CYCLE"})


def _without_numeric_shapes(value: str) -> str:
    masked = list(value)
    for start, end in _numeric_shape_ranges(value):
        masked[start:end] = " " * (end - start)
    return "".join(masked)


def _mask_source_preserved_repetition(source: str, candidate: str, policy: VerificationPolicy) -> str:
    """Hide word runs copied from the source that already repeat there, never an added copy.

    Source and candidate words align one to one, so a repeating literal or expression the source
    holds is not candidate-made repetition, while a duplicate the candidate adds stays visible.
    Numeric shapes keep their own count-limited mask and take no part in the alignment.
    """

    source_words = [match.group(0).casefold() for match in _WORD_RE.finditer(_without_numeric_shapes(source))]
    matches = list(_WORD_RE.finditer(candidate))
    if not source_words or not matches:
        return candidate
    candidate_words = [match.group(0).casefold() for match in matches]
    masked = list(candidate)
    aligned = SequenceMatcher(None, source_words, candidate_words, autojunk=False)
    for _, first, size in aligned.get_matching_blocks():
        if not size:
            continue
        start, end = matches[first].start(), matches[first + size - 1].end()
        findings = _filler_text_findings(candidate[start:end], policy, span_id="source-preserved")
        if {finding.code for finding in findings} & _REPETITION_CODES:
            masked[start:end] = " " * (end - start)
    return "".join(masked)


def _shadow_word_run(
    candidate: str,
    words: Sequence[str],
    threshold: int,
) -> tuple[str, int, int] | None:
    """Find a repeated word hidden by connector or boundary corruption."""

    shadow, positions = _alphanumeric_shadow_with_positions(candidate)
    if not shadow:
        return None
    matches = list(_WORD_RE.finditer(candidate))
    normalized_words = [_alphanumeric_shadow(word) for word in words]
    for word in dict.fromkeys(normalized_words):
        if len(word) < 2:
            continue
        shadow_index = shadow.find(word * threshold)
        if shadow_index >= 0:
            source_offset = positions[shadow_index]
            word_index = sum(
                1 for match in matches if match.end() <= source_offset
            )
            return word, word_index, threshold

    # Joining every boundary can turn the whole run into one token.  Restrict
    # this recovery to a substantial repeated unit to avoid classifying short
    # naturally periodic words such as ``hahaha`` as corruption.
    for word_index, word in enumerate(normalized_words):
        for width in range(3, len(word) // threshold + 1):
            unit = word[:width]
            repetitions = len(word) // width
            if repetitions < threshold or word != unit * repetitions:
                continue
            return unit, word_index, repetitions
    return None


def _shadow_phrase_cycle(
    candidate: str,
    words: Sequence[str],
) -> tuple[int, int, int, list[str]] | None:
    """Find a 2-5-word padding cycle after ignoring boundary connectors."""

    shadow, positions = _alphanumeric_shadow_with_positions(candidate)
    if not shadow:
        return None
    matches = list(_WORD_RE.finditer(candidate))
    normalized_words = [_alphanumeric_shadow(word) for word in words]
    for start in range(len(words)):
        for width in range(2, 6):
            end = start + width
            if end > len(words):
                continue
            phrase_words = normalized_words[start:end]
            if len(set(phrase_words)) == 1 or any(
                len(word) < 2 for word in phrase_words
            ):
                continue
            phrase_shadow = "".join(phrase_words)
            if len(phrase_shadow) < 6:
                continue
            shadow_index = shadow.find(phrase_shadow * 2)
            if shadow_index < 0:
                continue
            repetitions = 2
            cursor = shadow_index + 2 * len(phrase_shadow)
            while shadow.startswith(phrase_shadow, cursor):
                repetitions += 1
                cursor += len(phrase_shadow)
            source_offset = positions[shadow_index]
            word_index = sum(
                1 for match in matches if match.end() <= source_offset
            )
            return word_index, width, repetitions, list(words[start:end])
    return None


def _single_typo_kind(expected: str, actual: str) -> str | None:
    """Classify one substitution, insertion, deletion, or transposition."""

    if expected == actual or abs(len(expected) - len(actual)) > 1:
        return None
    if len(expected) == len(actual):
        mismatches = [
            index
            for index, (left, right) in enumerate(
                zip(expected, actual, strict=True)
            )
            if left != right
        ]
        if len(mismatches) == 1:
            return "substitution"
        if (
            len(mismatches) == 2
            and mismatches[1] == mismatches[0] + 1
            and expected[mismatches[0]] == actual[mismatches[1]]
            and expected[mismatches[1]] == actual[mismatches[0]]
        ):
            return "transposition"
        return None

    shorter, longer = (
        (expected, actual)
        if len(expected) < len(actual)
        else (actual, expected)
    )
    short_index = 0
    long_index = 0
    skipped = False
    while short_index < len(shorter) and long_index < len(longer):
        if shorter[short_index] == longer[long_index]:
            short_index += 1
            long_index += 1
            continue
        if skipped:
            return None
        skipped = True
        long_index += 1
    kind = "insertion" if len(actual) > len(expected) else "deletion"
    return kind


def _near_repeated_word_run(
    words: Sequence[str],
) -> tuple[int, str, str, str] | None:
    """Find exactly three equal words plus one single-typo outlier."""

    for start in range(len(words) - 3):
        window = list(words[start : start + 4])
        counts = Counter(window)
        bases = [word for word, count in counts.items() if count == 3]
        if len(bases) != 1 or len(counts) != 2:
            continue
        base = bases[0]
        outlier = next(word for word in window if word != base)
        if len(base) < 4 or len(outlier) < 3:
            continue
        typo_kind = _single_typo_kind(base, outlier)
        if typo_kind is not None:
            return start, base, outlier, typo_kind
    return None


def _near_repeated_phrase_cycle(
    words: Sequence[str],
) -> tuple[int, int, int, list[str], str, str, str] | None:
    """Find three 2-5-word cycles containing exactly one near-token typo."""

    for start in range(len(words)):
        for width in range(2, 6):
            end = start + 3 * width
            if end > len(words):
                continue
            window = list(words[start:end])
            phrase: list[str] = []
            for offset in range(width):
                variants = [window[offset + repetition * width] for repetition in range(3)]
                counts = Counter(variants)
                expected, count = min(
                    counts.items(), key=lambda item: (-item[1], item[0])
                )
                if count < 2:
                    phrase = []
                    break
                phrase.append(expected)
            if not phrase or len(set(phrase)) == 1:
                continue
            mismatches = [
                (offset, expected, actual)
                for offset, actual in enumerate(window)
                for expected in (phrase[offset % width],)
                if actual != expected
            ]
            if len(mismatches) != 1:
                continue
            _offset, expected, actual = mismatches[0]
            if len(expected) < 4 or len(actual) < 3:
                continue
            typo_kind = _single_typo_kind(expected, actual)
            if typo_kind is not None:
                return start, width, 3, phrase, expected, actual, typo_kind
    return None


def _filler_text_findings(
    candidate: str,
    policy: VerificationPolicy,
    *,
    source: str | None = None,
    adjacency_text: tuple[str, str] | None = None,
    span_id: str,
    span_ids: Sequence[str] | None = None,
    line_index: int | None = None,
    cell_index: int | None = None,
) -> list[Finding]:
    filler_candidate = (
        _mask_source_preserved_repetition(
            source, _mask_source_preserved_numeric_shapes(source, candidate), policy
        )
        if source is not None
        else candidate
    )
    words = [
        match.group(0).casefold() for match in _WORD_RE.finditer(filler_candidate)
    ]
    diversity_words = words
    if adjacency_text is not None:
        filler_candidate = _mask_source_preserved_repetition(
            adjacency_text[0], _mask_source_preserved_numeric_shapes(*adjacency_text), policy
        )
        words = [match.group(0).casefold() for match in _WORD_RE.finditer(filler_candidate)]
    findings: list[Finding] = []
    context: dict[str, Any] = {}
    if span_ids is not None:
        context["span_ids"] = list(span_ids)
    if line_index is not None:
        context["line_index"] = line_index
    if cell_index is not None:
        context["cell_index"] = cell_index
    repeated_word_found = False
    index = 0
    while index < len(words):
        end = index + 1
        while end < len(words) and words[end] == words[index]:
            end += 1
        length = end - index
        if length >= policy.repeat_word_run:
            findings.append(
                _finding(
                    "FID",
                    "FID_REPEATED_WORD_RUN",
                    "Candidate contains a repeated-word corruption run.",
                    span_id=span_id,
                    word=words[index],
                    start_word_index=index,
                    run_length=length,
                    **context,
                )
            )
            repeated_word_found = True
            break
        index = end

    if not repeated_word_found:
        shadow_run = _shadow_word_run(
            filler_candidate, words, policy.repeat_word_run
        )
        if shadow_run is not None:
            word, start, repetitions = shadow_run
            findings.append(
                _finding(
                    "FID",
                    "FID_REPEATED_WORD_RUN",
                    "Candidate contains a boundary-obscured repeated-word corruption run.",
                    span_id=span_id,
                    word=word,
                    start_word_index=start,
                    run_length=repetitions,
                    match_mode="alphanumeric-shadow",
                    **context,
                )
            )
            repeated_word_found = True

    if not repeated_word_found:
        near_run = _near_repeated_word_run(words)
        if near_run is not None:
            start, word, outlier, typo_kind = near_run
            findings.append(
                _finding(
                    "FID",
                    "FID_REPEATED_WORD_RUN",
                    "Candidate contains a one-typo repeated-word corruption run.",
                    span_id=span_id,
                    word=word,
                    outlier=outlier,
                    typo_kind=typo_kind,
                    start_word_index=start,
                    run_length=4,
                    match_mode="single-edit-near-repeat",
                    **context,
                )
            )

    cycle = _repeated_phrase_cycle(words)
    if cycle is not None:
        start, width, repetitions, phrase = cycle
        findings.append(
            _finding(
                "FID",
                "FID_REPEATED_PHRASE_CYCLE",
                "Candidate contains a repeated 2-5-word padding cycle.",
                span_id=span_id,
                start_word_index=start,
                cycle_words=width,
                repetitions=repetitions,
                phrase=phrase,
                **context,
            )
        )
    else:
        shadow_cycle = _shadow_phrase_cycle(filler_candidate, words)
        if shadow_cycle is not None:
            start, width, repetitions, phrase = shadow_cycle
            findings.append(
                _finding(
                    "FID",
                    "FID_REPEATED_PHRASE_CYCLE",
                    "Candidate contains a boundary-obscured repeated padding cycle.",
                    span_id=span_id,
                    start_word_index=start,
                    cycle_words=width,
                    repetitions=repetitions,
                    phrase=phrase,
                    match_mode="alphanumeric-shadow",
                    **context,
                )
            )
        else:
            near_cycle = _near_repeated_phrase_cycle(words)
            if near_cycle is not None:
                (
                    start,
                    width,
                    repetitions,
                    phrase,
                    expected,
                    outlier,
                    typo_kind,
                ) = near_cycle
                findings.append(
                    _finding(
                        "FID",
                        "FID_REPEATED_PHRASE_CYCLE",
                        "Candidate contains a one-typo repeated padding cycle.",
                        span_id=span_id,
                        start_word_index=start,
                        cycle_words=width,
                        repetitions=repetitions,
                        phrase=phrase,
                        expected=expected,
                        outlier=outlier,
                        typo_kind=typo_kind,
                        match_mode="single-edit-near-repeat",
                        **context,
                    )
                )

    size = policy.low_diversity_window
    # Index atoms affect adjacency, not the whole-unit prose diversity guard.
    words = diversity_words
    if len(words) >= size:
        for start in range(len(words) - size + 1):
            window = words[start : start + size]
            counts = Counter(window)
            unique_ratio = len(counts) / size
            dominant_word, dominant_count = min(
                counts.items(), key=lambda item: (-item[1], item[0])
            )
            dominant_ratio = dominant_count / size
            if (
                unique_ratio <= policy.low_diversity_max_unique_ratio
                and dominant_ratio >= policy.low_diversity_min_dominant_ratio
            ):
                findings.append(
                    _finding(
                        "FID",
                        "FID_LOW_DIVERSITY_FILLER",
                        "Candidate contains a low-diversity filler window.",
                        span_id=span_id,
                        start_word_index=start,
                        window_words=size,
                        unique_words=len(counts),
                        dominant_word=dominant_word,
                        dominant_count=dominant_count,
                        **context,
                    )
                )
                break
    return findings


def _repeated_phrase_cycle(
    words: Sequence[str],
) -> tuple[int, int, int, list[str]] | None:
    for start in range(len(words)):
        for width in range(2, 6):
            if start + 2 * width > len(words):
                continue
            phrase = list(words[start : start + width])
            if len(set(phrase)) == 1:
                continue
            repetitions = 1
            cursor = start + width
            while cursor + width <= len(words) and list(words[cursor : cursor + width]) == phrase:
                repetitions += 1
                cursor += width
            if repetitions >= 2:
                return start, width, repetitions, phrase
    return None
