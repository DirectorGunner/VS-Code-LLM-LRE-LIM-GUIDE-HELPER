# kaizen-language-pack {"kind":"language_pack","language":"english","schema_version":1,"role":"manifest"}
"""Compose English content-type PACK mappings for kaizen_components/graph into PARTS."""


from .english_help import PACK as HELP
from .english_required_actions import PACK as REQUIRED_ACTIONS
from .english_answers import PACK as ANSWERS
from .english_wiki import PACK as WIKI

PARTS = (
    HELP,
    REQUIRED_ACTIONS,
    ANSWERS,
    WIKI,
)
