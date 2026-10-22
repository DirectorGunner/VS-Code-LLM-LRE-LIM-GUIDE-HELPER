"""Fixed protocol identifiers, the interpreter, and the hard limits every controller part is held to."""

from __future__ import annotations

import re
import sys
from pathlib import Path


PROTOCOL = "reprose-runner-jsonl-v1"


DEFAULT_EVENT_LIMIT = 200


DEFAULT_LINE_LIMIT = 1024 * 1024


DEFAULT_DIAGNOSTIC_LIMIT = 64 * 1024


# Observation bounds limit materialization, not configured execution capacity.
MAX_ACTIVE_CLAIMS = 200


# A group can observe many controllers, but the GUI never needs to materialize more rows.
MAX_AGGREGATE_CLAIMS = 200


ACTIVE_CONTROLLER_STATUSES = frozenset({"running", "draining", "stopping"})
LIVE_CONTROLLER_STATUSES = ACTIVE_CONTROLLER_STATUSES | {"starting", "idle", "waiting"}


# A controller's ID names its row in the campaign database and prefixes its workers' task holders, so it is short,
# lowercase and free of the holder separator: ``<harness>-<pid>`` for a joined controller, ``direct-<hex>-<pid>`` for
# a direct one.
CONTROLLER_ID_PATTERN = re.compile(r"[a-z0-9][a-z0-9_-]{0,31}")


PYTHON = Path(sys.executable).resolve()


class ControllerError(RuntimeError):
    """A controller or runner contract failed closed."""
