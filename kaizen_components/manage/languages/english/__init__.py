# kaizen-language-pack {"kind":"language_pack","language":"english","schema_version":1,"role":"manifest"}
"""Compose English content-type PACK mappings for kaizen_components/manage into PARTS."""

from .english_document import PACK as DOCUMENT
from .english_effects import PACK as EFFECTS
from .english_evidence import PACK as EVIDENCE
from .english_examples import PACK as EXAMPLES
from .english_fields_leaves import PACK as FIELDS_LEAVES
from .english_fields_shared import PACK as FIELDS_SHARED
from .english_help import PACK as HELP
from .english_intake import PACK as INTAKE
from .english_operation_messages import PACK as OPERATION_MESSAGES
from .english_purposes import PACK as PURPOSES
from .english_rule_workflow import PACK as RULE_WORKFLOW
from .english_rules import PACK as RULES
from .english_selectors_areas import PACK as SELECTORS_AREAS
from .english_selectors_arguments import PACK as SELECTORS_ARGUMENTS
from .english_selectors_main import PACK as SELECTORS_MAIN
from .english_selectors_verbs import PACK as SELECTORS_VERBS
from .english_required_actions import PACK as REQUIRED_ACTIONS
from .english_answers import PACK as ANSWERS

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
