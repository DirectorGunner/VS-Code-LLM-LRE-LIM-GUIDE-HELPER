# kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"manifest"}
"""Compose Spanish content-type PACK mappings for kaizen_components/schemas into PARTS."""

from .spanish_schema_recovery import PACK as SCHEMA_RECOVERY
from .spanish_required_actions import PACK as REQUIRED_ACTIONS
from .spanish_answers import PACK as ANSWERS

PARTS = (
    SCHEMA_RECOVERY,
    REQUIRED_ACTIONS,
    ANSWERS,
)
