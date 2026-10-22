# kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"manifest"}
"""Compose Spanish content-type PACK mappings for kaizen_components/manage into PARTS."""

from .spanish_document import PACK as DOCUMENT
from .spanish_effects import PACK as EFFECTS
from .spanish_evidence import PACK as EVIDENCE
from .spanish_examples import PACK as EXAMPLES
from .spanish_fields_leaves import PACK as FIELDS_LEAVES
from .spanish_fields_shared import PACK as FIELDS_SHARED
from .spanish_help import PACK as HELP
from .spanish_intake import PACK as INTAKE
from .spanish_operation_messages import PACK as OPERATION_MESSAGES
from .spanish_purposes import PACK as PURPOSES
from .spanish_rule_workflow import PACK as RULE_WORKFLOW
from .spanish_rules import PACK as RULES
from .spanish_selectors_areas import PACK as SELECTORS_AREAS
from .spanish_selectors_arguments import PACK as SELECTORS_ARGUMENTS
from .spanish_selectors_main import PACK as SELECTORS_MAIN
from .spanish_selectors_verbs import PACK as SELECTORS_VERBS
from .spanish_required_actions import PACK as REQUIRED_ACTIONS
from .spanish_answers import PACK as ANSWERS

PARTS = (
    DOCUMENT,
    EFFECTS,
    EVIDENCE,
    EXAMPLES,
    FIELDS_LEAVES,
    FIELDS_SHARED,
    HELP,
    INTAKE,
    OPERATION_MESSAGES,
    PURPOSES,
    RULE_WORKFLOW,
    RULES,
    SELECTORS_AREAS,
    SELECTORS_ARGUMENTS,
    SELECTORS_MAIN,
    SELECTORS_VERBS,
    REQUIRED_ACTIONS,
    ANSWERS,
)
