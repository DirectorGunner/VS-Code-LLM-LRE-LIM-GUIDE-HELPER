# kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"manifest"}
"""Compose Spanish content-type PACK mappings for kaizen_components/scope into PARTS."""

from .spanish_effects import PACK as EFFECTS
from .spanish_examples import PACK as EXAMPLES
from .spanish_fields_leaves import PACK as FIELDS_LEAVES
from .spanish_fields_shared import PACK as FIELDS_SHARED
from .spanish_help import PACK as HELP
from .spanish_purposes import PACK as PURPOSES
from .spanish_selectors_areas import PACK as SELECTORS_AREAS
from .spanish_selectors_arguments import PACK as SELECTORS_ARGUMENTS
from .spanish_selectors_main import PACK as SELECTORS_MAIN
from .spanish_selectors_verbs import PACK as SELECTORS_VERBS
from .spanish_choices import PACK as CHOICES
from .spanish_reports import PACK as REPORTS
from .spanish_answers import PACK as ANSWERS
from .spanish_draft import PACK as DRAFT

PARTS = (
    EFFECTS,
    EXAMPLES,
    FIELDS_LEAVES,
    FIELDS_SHARED,
    HELP,
    PURPOSES,
    SELECTORS_AREAS,
    SELECTORS_ARGUMENTS,
    SELECTORS_MAIN,
    SELECTORS_VERBS,
    CHOICES,
    REPORTS,
    ANSWERS,
    DRAFT,
)
