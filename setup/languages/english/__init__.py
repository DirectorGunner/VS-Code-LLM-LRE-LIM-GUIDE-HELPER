# kaizen-language-pack {"kind":"language_pack","language":"english","schema_version":1,"role":"manifest"}
"""Compose English content-type PACK mappings for setup into PARTS."""

from .english_help import PACK as HELP
from .english_selectors_arguments import PACK as SELECTORS_ARGUMENTS

PARTS = (
    HELP,
    SELECTORS_ARGUMENTS,
)
