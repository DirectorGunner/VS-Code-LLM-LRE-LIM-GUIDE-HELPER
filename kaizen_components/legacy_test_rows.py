"""Fail closed when obsolete callers request production-table test rows."""

from __future__ import annotations

from typing import Any

from .denials import KaizenDenied


def product_row_flag(args: Any) -> int:
    """Return the only admitted production-row flag after retiring ``--test``."""
    return reject_legacy_test_write(getattr(args, "test", False))


def reject_legacy_test_write(value: Any) -> int:
    """Reject a truthy legacy marker and otherwise return the canonical normal-row value."""
    if bool(value):
        raise KaizenDenied(
            "DENIED_LEGACY_TEST_MODE",
            {"required_action": "write retained test data through the typed internal test-data API"},
            exit_code=2,
        )
    return 0
