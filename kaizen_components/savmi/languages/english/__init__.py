# kaizen-language-pack {"kind":"language_pack","language":"english","schema_version":1,"role":"manifest"}
"""Compose English content-type PACK mappings for kaizen_components/savmi into PARTS."""

from .english_choices import PACK as CHOICES
from .english_effects import PACK as EFFECTS
from .english_evidence import PACK as EVIDENCE
from .english_examples import PACK as EXAMPLES
from .english_fields_shared import PACK as FIELDS_SHARED
from .english_help import PACK as HELP
from .english_output import PACK as OUTPUT
from .english_selectors_areas import PACK as SELECTORS_AREAS
from .english_selectors_arguments import PACK as SELECTORS_ARGUMENTS
from .english_selectors_identifiers import PACK as SELECTORS_IDENTIFIERS
from .english_selectors_verbs import PACK as SELECTORS_VERBS

PARTS = (
    CHOICES,
    EFFECTS,
    EVIDENCE,
    EXAMPLES,
    FIELDS_SHARED,
    HELP,
    OUTPUT,
    SELECTORS_AREAS,
    SELECTORS_ARGUMENTS,
    SELECTORS_IDENTIFIERS,
    SELECTORS_VERBS,
)
