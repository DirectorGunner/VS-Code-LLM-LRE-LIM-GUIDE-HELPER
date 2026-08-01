"""Q12 code-vector lifecycle package."""

from typing import Any


def code_vectors(args: Any) -> dict[str, object]:
    """Load the Q12 command only after the control database has finished importing."""

    from .command import code_vectors as dispatch

    return dispatch(args)

__all__ = ["code_vectors"]
