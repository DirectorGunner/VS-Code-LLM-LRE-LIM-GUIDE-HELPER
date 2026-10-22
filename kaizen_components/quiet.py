"""Keep noisy optional-library output off stderr.

The CLI reserves stderr for the structured ``--output_json`` envelope, so any line a library leaks there
corrupts machine-readable output, such as HuggingFace/transformers download progress bars and load
warnings. Wrap the library call in ``quiet_stderr(...)`` to contain it.
"""

from __future__ import annotations

import contextlib
import io
import logging
import warnings
from collections.abc import Iterator


@contextlib.contextmanager
def quiet_stderr(*logger_names: str) -> Iterator[None]:
    """Silence the named loggers (to ERROR) and capture stray stderr + Python warnings for the block.

    Logger levels and stderr redirection are block-scoped and restored on exit; captured stderr is
    intentionally discarded. Exceptions raised inside (e.g. ``KaizenDenied``) still propagate, so the
    caller's structured error envelope prints cleanly after restoration.
    """
    loggers = [logging.getLogger(name) for name in logger_names]
    prior_levels = [logger.level for logger in loggers]
    try:
        for logger in loggers:
            logger.setLevel(logging.ERROR)
        with contextlib.redirect_stderr(io.StringIO()), warnings.catch_warnings():
            warnings.simplefilter("ignore")
            yield
    finally:
        for logger, level in zip(loggers, prior_levels):
            logger.setLevel(level)
