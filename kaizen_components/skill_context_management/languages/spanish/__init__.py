# kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"manifest"}
"""Compose Spanish content-type PACK mappings for kaizen_components/skill_context_management into PARTS."""

from .spanish_adapter_messages import PACK as ADAPTER_MESSAGES
from .spanish_skill_core import PACK as SKILL_CORE
from .spanish_required_actions import PACK as REQUIRED_ACTIONS

PARTS = (
    ADAPTER_MESSAGES,
    SKILL_CORE,
    REQUIRED_ACTIONS,
)
