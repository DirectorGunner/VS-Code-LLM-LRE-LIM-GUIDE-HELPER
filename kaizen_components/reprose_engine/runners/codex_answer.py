"""Read one bounded Codex final answer through identity-bound file evidence."""

from __future__ import annotations

import stat
from pathlib import Path

from kaizen_components.paths import shown_error
from kaizen_components.language_text import word
from kaizen_components.reprose_engine.monitor.controller_bounds import ControllerError
from kaizen_components.reprose_engine.monitor.controller_publication_guard import (
    GuardedDirectory,
    held_directory_guard,
)


AnswerEvidence = tuple[bytes | None, str, str, int | None, str]


def read_guarded_answer_evidence(
    directory: GuardedDirectory,
    name: str,
    *,
    max_bytes: int,
) -> AnswerEvidence:
    """Read one answer relative to an already-held owned directory."""

    observed_size: int | None = None
    try:
        try:
            expected = directory.entry_stat(name)
        except FileNotFoundError:
            return None, "absent", "final answer file was not created", None, "unavailable"
        observed_size = expected.st_size
        redirected = bool(
            stat.S_ISLNK(expected.st_mode)
            or getattr(expected, "st_file_attributes", 0)
            & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)
        )
        if redirected or not stat.S_ISREG(expected.st_mode):
            return (
                None,
                "unreadable",
                "final answer is not a plain file",
                expected.st_size,
                "stat-snapshot",
            )
        if expected.st_size > max_bytes:
            # Hashing here would consume attacker-controlled bytes beyond the ceiling,
            # so this stat-only refusal deliberately carries no full-content digest.
            return (
                None,
                "oversized",
                f"final answer is {expected.st_size} bytes; limit is {max_bytes}",
                expected.st_size,
                "stat-snapshot",
            )
        with directory.binary_reader(
            name,
            expected,
            label=word('runtime.reprose_engine.answer.codex_final_answer'),
        ) as handle:
            raw = handle.read(max_bytes + 1)
    except (ControllerError, OSError, RuntimeError) as exc:
        return (
            None,
            "unreadable",
            f"final answer cannot be read safely: {shown_error(exc)}",
            observed_size,
            "stat-snapshot" if observed_size is not None else "unavailable",
        )
    if len(raw) > max_bytes:
        return (
            None,
            "oversized",
            f"final answer exceeds {max_bytes} bytes while reading",
            len(raw),
            "read-lower-bound",
        )
    return raw, "retained", "", len(raw), "retained"


def read_answer_evidence(
    scratch: Path,
    answer_path: Path,
    *,
    max_bytes: int,
) -> AnswerEvidence:
    """Read a plain direct child exactly, without consuming oversized content."""

    try:
        selected_scratch = Path(scratch)
        candidate = Path(answer_path)
        if candidate.parent != selected_scratch:
            return (
                None,
                "unreadable",
                "final answer path escapes runner scratch",
                None,
                "unavailable",
            )
        held_scratch = selected_scratch.resolve(strict=True)
        scratch_evidence = held_scratch.lstat()
    except FileNotFoundError:
        return None, "absent", "final answer file was not created", None, "unavailable"
    except (OSError, RuntimeError) as exc:
        return (
            None,
            "unreadable",
            f"final answer cannot be inspected: {shown_error(exc)}",
            None,
            "unavailable",
        )
    try:
        with held_directory_guard(held_scratch, ()) as scratch_guard:
            if not scratch_guard.matches_stat(scratch_evidence):
                raise ControllerError("final answer scratch changed before it was held")
            return read_guarded_answer_evidence(
                scratch_guard,
                candidate.name,
                max_bytes=max_bytes,
            )
    except (ControllerError, OSError, RuntimeError) as exc:
        return (
            None,
            "unreadable",
            f"final answer cannot be read safely: {shown_error(exc)}",
            None,
            "unavailable",
        )


__all__ = (
    "AnswerEvidence",
    "read_answer_evidence",
    "read_guarded_answer_evidence",
)
