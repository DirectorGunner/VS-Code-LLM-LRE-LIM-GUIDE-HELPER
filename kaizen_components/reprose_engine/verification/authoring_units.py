"""Independently enforce complete-unit change and bounded unchanged-fragment policy."""
import re

from ..classification.authoring_units import authoring_units
from ..markdown.document_model import Document
from .verdicts import _finding


def unit_change_authority(document, required, patch_map):
    if not isinstance(document, Document) or required is None:
        return set(), []
    allowed, findings = set(), []
    for unit in authoring_units(document):
        editable = [part for part in unit["parts"] if part["kind"] == "editable"]
        ids = {part["span_id"] for part in editable}
        if not ids <= set(required) or not ids <= patch_map.keys():
            continue
        allowed.update(part["span_id"] for part in editable if part["allow_unchanged"])
        source = "".join(part["text"] for part in unit["parts"])
        candidate = "".join(patch_map[part["span_id"]] if part["kind"] == "editable" else part["text"]
                            for part in unit["parts"])
        if re.sub(r"\s+", " ", source).strip().casefold() == re.sub(r"\s+", " ", candidate).strip().casefold():
            findings.append(_finding("FID", "FID_REQUIRED_UNIT_NOOP",
                                     "A required authoring unit must change substantively.",
                                     span_id=editable[0]["span_id"], span_ids=[part["span_id"] for part in editable],
                                     unit_id=unit["unit_id"], policy_id=unit["policy_id"]))
    return allowed, findings
