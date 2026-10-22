# kaizen-language-pack {"kind":"language_pack","language":"english","schema_version":1,"role":"manifest"}
"""Compose English content-type PACK mappings for kaizen_components/schemas into PARTS."""

from .english_schema_recovery import PACK as SCHEMA_RECOVERY
from .english_required_actions import PACK as REQUIRED_ACTIONS
from .english_answers import PACK as ANSWERS

PARTS = (
    SCHEMA_RECOVERY,
    REQUIRED_ACTIONS,
    ANSWERS,
)
