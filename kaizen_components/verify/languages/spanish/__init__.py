# kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"manifest"}
"""Compose Spanish content-type PACK mappings for kaizen_components/verify into PARTS."""

from .spanish_effects import PACK as EFFECTS
from .spanish_evidence import PACK as EVIDENCE
from .spanish_fields_leaves import PACK as FIELDS_LEAVES
from .spanish_fields_shared import PACK as FIELDS_SHARED
from .spanish_help import PACK as HELP
from .spanish_operation_messages import PACK as OPERATION_MESSAGES
from .spanish_purposes import PACK as PURPOSES
from .spanish_selectors_areas import PACK as SELECTORS_AREAS
from .spanish_selectors_arguments import PACK as SELECTORS_ARGUMENTS
from .spanish_selectors_main import PACK as SELECTORS_MAIN
from .spanish_selectors_verbs import PACK as SELECTORS_VERBS
from .spanish_answers import PACK as ANSWERS
from .spanish_code_audit_help import PACK as CODE_AUDIT_HELP
from .spanish_code_audit_answers import PACK as CODE_AUDIT_ANSWERS

PARTS = (
    EFFECTS,
    EVIDENCE,
    FIELDS_LEAVES,
    FIELDS_SHARED,
    HELP,
    OPERATION_MESSAGES,
    PURPOSES,
    SELECTORS_AREAS,
    SELECTORS_ARGUMENTS,
    SELECTORS_MAIN,
    SELECTORS_VERBS,
    ANSWERS,
    CODE_AUDIT_HELP,
    CODE_AUDIT_ANSWERS,
)
