# kaizen-language-pack {"kind":"language_pack","language":"english","schema_version":1,"role":"manifest"}
"""Compose English content-type PACK mappings for kaizen_components/skill_management into PARTS."""

from .english_adapter_messages import PACK as ADAPTER_MESSAGES
from .english_skill_core import PACK as SKILL_CORE
from .english_required_actions import PACK as REQUIRED_ACTIONS
from .english_answers import PACK as ANSWERS

PARTS = (
    ADAPTER_MESSAGES,
    SKILL_CORE,
    REQUIRED_ACTIONS,
    ANSWERS,
)
