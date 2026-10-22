# kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"manifest"}
"""Compose Spanish content-type PACK mappings for kaizen_components/graph into PARTS."""


from .spanish_help import PACK as HELP
from .spanish_required_actions import PACK as REQUIRED_ACTIONS
from .spanish_answers import PACK as ANSWERS
from .spanish_wiki import PACK as WIKI

PARTS = (
    HELP,
    REQUIRED_ACTIONS,
    ANSWERS,
    WIKI,
)
