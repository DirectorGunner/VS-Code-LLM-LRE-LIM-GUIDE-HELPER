"""Verify delegation records."""
from __future__ import annotations

from typing import Any
from kaizen_components.planning_support import reject_unknown
from kaizen_components.verification_receipts import _COMMON_FIELDS
from kaizen_components.verification_receipts import record_receipt


def record_delegation_review(payload: dict[str, Any]) -> dict[str, Any]:
    """Record exactly one bound review without executing its checks or creating a blocker."""
    from kaizen_components.delegation_review import cited_review_shape

    reject_unknown(payload, _COMMON_FIELDS | {"review"})
    review = payload.get("review")
    cited_review_shape(review)
    return record_receipt({key: value for key, value in payload.items() if key != "review"}, [review],
                          source_command="verify delegation record")

