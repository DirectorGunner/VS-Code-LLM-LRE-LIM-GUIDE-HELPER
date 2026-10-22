# kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"manifest"}
"""Compose Spanish content-type PACK mappings for kaizen_components/database_lifecycle into PARTS."""

from .spanish_database_messages import PACK as DATABASE_MESSAGES
from .spanish_runtime_messages import PACK as RUNTIME_MESSAGES
from .spanish_required_actions import PACK as REQUIRED_ACTIONS
from .spanish_answers import PACK as ANSWERS

PARTS = (
    DATABASE_MESSAGES,
    RUNTIME_MESSAGES,
    REQUIRED_ACTIONS,
    ANSWERS,
)
