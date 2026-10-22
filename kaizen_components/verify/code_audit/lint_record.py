"""The lint record: for each file a lint of a path or paths checked, its content hash, its finding count and when it was
checked, one row per file updated in place, because it is a measurement and not a record of history. A run task naming
a code file completes on that file's row, which `adapt task complete` reads by its path.
"""
from __future__ import annotations

from collections import Counter
from typing import Any

from kaizen_components.db import now, write_tx
from kaizen_components.hashing import file_sha256
from kaizen_components.paths import SOURCE_ROOT


def record_lint(answer: dict[str, Any]) -> int:
    """Write each checked file's row from a path lint's answer, keyed by its path relative to the source root as the
    answer names it, and return the rows written."""

    counts = Counter(row["path"] for row in answer.get("findings", ()))
    root = SOURCE_ROOT.resolve()
    checked_at = now()
    rows = [(path, file_sha256(root / path), counts.get(path, 0), checked_at) for path in answer.get("checked", ())]
    if not rows:
        return 0

    def operation(conn: Any, _attempt: int) -> int:
        for row in rows:
            conn.execute(
                "INSERT INTO verification_code_lint_record (path, content_sha256, finding_count, checked_at) "
                "VALUES (?, ?, ?, ?) ON CONFLICT(path) DO UPDATE SET content_sha256=excluded.content_sha256, "
                "finding_count=excluded.finding_count, checked_at=excluded.checked_at",
                row,
            )
        return len(rows)

    return write_tx(operation)


__all__ = ["record_lint"]
