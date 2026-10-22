# kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"manifest"}
"""Compose Spanish content-type PACK mappings for kaizen_components/backends into PARTS."""


from .spanish_help import PACK as HELP
from .spanish_required_actions import PACK as REQUIRED_ACTIONS
from .spanish_answers import PACK as ANSWERS
from .spanish_openai_compatibility_help import PACK as OPENAI_COMPATIBILITY_HELP
from .spanish_openai_compatibility_required_actions import PACK as OPENAI_COMPATIBILITY_REQUIRED_ACTIONS

PARTS = (
    HELP,
    REQUIRED_ACTIONS,
    ANSWERS,
    OPENAI_COMPATIBILITY_HELP,
    OPENAI_COMPATIBILITY_REQUIRED_ACTIONS,
)
