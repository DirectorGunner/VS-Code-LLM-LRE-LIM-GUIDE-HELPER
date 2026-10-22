# kaizen-language-pack {"kind":"language_pack","language":"english","schema_version":1,"role":"manifest"}
"""Compose English content-type PACK mappings for kaizen_components/database_lifecycle into PARTS."""

from .english_database_messages import PACK as DATABASE_MESSAGES
from .english_runtime_messages import PACK as RUNTIME_MESSAGES
from .english_required_actions import PACK as REQUIRED_ACTIONS
from .english_answers import PACK as ANSWERS

PARTS = (
    DATABASE_MESSAGES,
    RUNTIME_MESSAGES,
    REQUIRED_ACTIONS,
    ANSWERS,
)
