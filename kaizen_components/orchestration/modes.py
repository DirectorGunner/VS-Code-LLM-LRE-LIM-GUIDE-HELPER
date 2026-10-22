"""Distribution and session mode seams.

Config seams only: nothing in the shipped data plane consumes these values yet,
so ``KAIZEN_DIST_MODE=off`` (the default) leaves every existing code path
byte-identical. The runtime consumers are the supervisor and the fleet plane.
"""

from __future__ import annotations

import os

from kaizen_components.language_text import word
from ..denials import KaizenDenied

DIST_MODES: tuple[str, ...] = ("off", "observe", "active")
CONTROLLERS: tuple[str, ...] = ("kaizen_controlled", "externally_controlled")
SESSION_MODES: tuple[str, ...] = ("observe", "orchestrate")

DIST_MODE_ENV = "KAIZEN_DIST_MODE"

# Authoritative Claude turn-budget ceiling shared by the supervisor (write/validation path) and the
# zero-process session_reads projection. It lives in this light, supervisor-free config module so
# session_reads can import the single source of truth without importing the daemon runtime; the two
# projections must agree on the max_turns cap they report for a Claude leg.
CLAUDE_MAX_TURNS_CEILING = 32


def _parse(value: str | None, allowed: tuple[str, ...], field: str, default: str) -> str:
    if value is not None and not isinstance(value, str):
        raise KaizenDenied(
            "DENIED_MODE_INVALID",
            {
                "field": field,
                "value": repr(value),
                "allowed": list(allowed),
                "required_action": word('runtime.orchestration.required_action.set_to_one_of', field=field, allowed='|'.join(allowed)),
            },
            exit_code=2,
        )
    raw = (value if value is not None else default).strip().lower()
    if raw not in allowed:
        raise KaizenDenied(
            "DENIED_MODE_INVALID",
            {
                "field": field,
                "value": raw,
                "allowed": list(allowed),
                "required_action": word('runtime.orchestration.required_action.set_to_one_of', field=field, allowed='|'.join(allowed)),
            },
            exit_code=2,
        )
    return raw


def parse_dist_mode(value: str | None) -> str:
    return _parse(value, DIST_MODES, "dist_mode", "off")


def parse_controller(value: str | None) -> str:
    # The canonical controller classification, independent of engine, access, or billing.
    return _parse(value, CONTROLLERS, "controller", "externally_controlled")


def parse_session_mode(value: str | None) -> str:
    return _parse(value, SESSION_MODES, "session_mode", "observe")


def dist_mode(env: dict[str, str] | None = None) -> str:
    """Read ``KAIZEN_DIST_MODE``; default ``off``. An invalid value denies loudly
    (a config typo silently falling back to ``off`` would mask a fleet misconfig)."""
    source = os.environ if env is None else env
    return parse_dist_mode(source.get(DIST_MODE_ENV))
