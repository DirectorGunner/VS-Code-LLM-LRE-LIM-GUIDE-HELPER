# kaizen-language-pack {"kind":"language_pack","language":"english","schema_version":1,"role":"manifest"}
"""Compose English content-type PACK mappings for kaizen_components/backends into PARTS."""


from .english_help import PACK as HELP
from .english_required_actions import PACK as REQUIRED_ACTIONS
from .english_answers import PACK as ANSWERS
from .english_openai_compatibility_help import PACK as OPENAI_COMPATIBILITY_HELP
from .english_openai_compatibility_required_actions import PACK as OPENAI_COMPATIBILITY_REQUIRED_ACTIONS

PARTS = (
    HELP,
    REQUIRED_ACTIONS,
    ANSWERS,
    OPENAI_COMPATIBILITY_HELP,
    OPENAI_COMPATIBILITY_REQUIRED_ACTIONS,
)
