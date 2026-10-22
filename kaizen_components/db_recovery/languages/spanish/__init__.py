# kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"manifest"}
"""Compose Spanish content-type PACK mappings for kaizen_components/db_recovery into PARTS."""


from .spanish_help import PACK as HELP
from .spanish_answers import PACK as ANSWERS

PARTS = (
    HELP,
    ANSWERS,
)
