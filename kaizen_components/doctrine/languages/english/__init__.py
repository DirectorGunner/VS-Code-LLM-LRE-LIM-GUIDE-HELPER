# kaizen-language-pack {"kind":"language_pack","language":"english","schema_version":1,"role":"manifest"}
"""Compose English content-type PACK mappings for kaizen_components/doctrine into PARTS."""

from .english_rules import PACK as RULES

from .english_help import PACK as HELP
from .english_answers import PACK as ANSWERS

PARTS = (
    HELP,
    RULES,
    ANSWERS,
)
