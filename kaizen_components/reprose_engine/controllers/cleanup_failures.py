"""Preserve cleanup interrupts while attaching every later teardown finding."""

from __future__ import annotations

from typing import NoReturn


def reraise_with_cleanup(
    primary: BaseException | None,
    cleanup: BaseException,
    *,
    primary_label: str,
    cleanup_label: str,
) -> NoReturn:
    """Raise the first interrupt, otherwise the primary error, with the peer noted."""

    if (primary is None or isinstance(primary, Exception)) and not isinstance(
        cleanup, Exception
    ):
        if primary is not None:
            cleanup.add_note(
                f"{primary_label}: {type(primary).__name__}: {primary}"
            )
        raise cleanup.with_traceback(cleanup.__traceback__)
    if primary is None:
        raise cleanup.with_traceback(cleanup.__traceback__)
    primary.add_note(f"{cleanup_label}: {type(cleanup).__name__}: {cleanup}")
    raise primary.with_traceback(primary.__traceback__)


__all__ = ["reraise_with_cleanup"]
