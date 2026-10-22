"""Keep literal data from joining independent narrative units during verification."""
from __future__ import annotations

from dataclasses import replace


def split_owned_ranges(owned_ranges, text):
    from types import SimpleNamespace
    from .catalog import active_catalog
    from .evidence import document_matches
    from .ownership import current_view

    # Match pristine source only, including paragraph/cell rules and scope.
    document = current_view().get("document")
    if not hasattr(document, "spans") or not hasattr(document, "text"):
        document = SimpleNamespace(text=text, rel=current_view().get("rel", ""), spans=())
    cuts = [(match.start, match.end) for match in document_matches(document, active_catalog())
            if match.prose_boundary and match.action == "preserve"]
    if not cuts:
        return owned_ranges
    result = []
    for owned in owned_ranges:
        intervals = [(owned.start, owned.end)]
        for left, right in cuts:
            updated = []
            for start, end in intervals:
                if right <= start or left >= end:
                    updated.append((start, end))
                else:
                    if start < left:
                        updated.append((start, left))
                    if right < end:
                        updated.append((right, end))
            intervals = updated
        result.extend(replace(owned, start=start, end=end) for start, end in intervals)
    return tuple(result)
