# kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"manifest"}
"""Compose Spanish content-type PACK mappings for kaizen_components/savmi into PARTS."""

from .spanish_choices import PACK as CHOICES
from .spanish_effects import PACK as EFFECTS
from .spanish_evidence import PACK as EVIDENCE
from .spanish_examples import PACK as EXAMPLES
from .spanish_fields_shared import PACK as FIELDS_SHARED
from .spanish_help import PACK as HELP
from .spanish_output import PACK as OUTPUT
from .spanish_selectors_areas import PACK as SELECTORS_AREAS
from .spanish_selectors_arguments import PACK as SELECTORS_ARGUMENTS
from .spanish_selectors_identifiers import PACK as SELECTORS_IDENTIFIERS
from .spanish_selectors_verbs import PACK as SELECTORS_VERBS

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
