# kaizen-language-pack {"kind":"language_pack","language":"english","schema_version":1,"role":"manifest"}
"""Compose English content-type PACK mappings for kaizen_components/improve into PARTS."""

from .english_evidence import PACK as EVIDENCE
from .english_fields_leaves import PACK as FIELDS_LEAVES
from .english_fields_shared import PACK as FIELDS_SHARED
from .english_help import PACK as HELP
from .english_operation_messages import PACK as OPERATION_MESSAGES
from .english_purposes import PACK as PURPOSES
from .english_runtime_messages import PACK as RUNTIME_MESSAGES
from .english_selectors_areas import PACK as SELECTORS_AREAS
from .english_selectors_arguments import PACK as SELECTORS_ARGUMENTS
from .english_selectors_main import PACK as SELECTORS_MAIN
from .english_selectors_verbs import PACK as SELECTORS_VERBS

PARTS = (
    EVIDENCE,
    FIELDS_LEAVES,
    FIELDS_SHARED,
    HELP,
    OPERATION_MESSAGES,
    PURPOSES,
    RUNTIME_MESSAGES,
    SELECTORS_AREAS,
    SELECTORS_ARGUMENTS,
    SELECTORS_MAIN,
    SELECTORS_VERBS,
)
