"""Savmi lifecycle reads."""
from __future__ import annotations

from types import SimpleNamespace
from typing import Any
from kaizen_components.savmi.search_filters import fetch_limit, read_filters


def _lifecycle_search(table: str, options: dict) -> dict[str, Any]:
    """GOTCHA, LEARNING, and LEARNED rows: the store applies the text query natively and this
    applies --status, so the read scans to the ceiling when a status is asked for."""
    from kaizen_components.task_records import list_records, query_records

    query = options.get("--query")
    namespace = SimpleNamespace(query=query, limit=fetch_limit(options, None, filtered=("--status",)),
                                status=None, category=None)
    listed = query_records(table, namespace) if query else list_records(table, namespace)
    return read_filters(listed, options, query=False)

