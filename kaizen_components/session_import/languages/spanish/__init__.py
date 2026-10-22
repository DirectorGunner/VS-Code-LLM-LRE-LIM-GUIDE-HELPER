# kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"manifest"}
"""Compose Spanish content-type PACK mappings for kaizen_components/session_import into PARTS."""


from .spanish_help import PACK as HELP
from .spanish_required_actions import PACK as REQUIRED_ACTIONS

PARTS = (
    HELP,
    REQUIRED_ACTIONS,
)
