# kaizen-language-pack {"kind":"language_pack","language":"english","schema_version":1,"role":"manifest"}
"""Compose English content-type PACK mappings for kaizen_components/db_recovery into PARTS."""


from .english_help import PACK as HELP
from .english_answers import PACK as ANSWERS

PARTS = (
    HELP,
    ANSWERS,
)
