# kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"manifest"}
"""Compose Spanish content-type PACK mappings for kaizen_components/doctrine into PARTS."""

from .spanish_rules import PACK as RULES

from .spanish_help import PACK as HELP
from .spanish_answers import PACK as ANSWERS

PARTS = (
    HELP,
    RULES,
    ANSWERS,
)
