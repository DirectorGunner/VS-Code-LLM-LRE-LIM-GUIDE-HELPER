# kaizen-language-pack {"kind":"language_pack","language":"english","schema_version":1,"role":"manifest"}
"""Compose English content-type PACK mappings for kaizen_components/orchestration into PARTS."""

from .english_choices import PACK as CHOICES
from .english_help import PACK as HELP
from .english_selectors_main import PACK as SELECTORS_MAIN
from .english_selectors_verbs import PACK as SELECTORS_VERBS
from .english_selectors_arguments import PACK as SELECTORS_ARGUMENTS
from .english_required_actions import PACK as REQUIRED_ACTIONS
from .english_answers import PACK as ANSWERS
from .english_adapters_daemon_availability import PACK as ADAPTERS_DAEMON_AVAILABILITY
from .english_adapters_required_actions import PACK as ADAPTERS_REQUIRED_ACTIONS
from .english_adapters_answers import PACK as ADAPTERS_ANSWERS
from .english_supervision_help import PACK as SUPERVISION_HELP
from .english_supervision_required_actions import PACK as SUPERVISION_REQUIRED_ACTIONS
from .english_supervision_answers import PACK as SUPERVISION_ANSWERS

PARTS = (
    CHOICES,
    HELP,
    SELECTORS_MAIN,
    SELECTORS_VERBS,
    SELECTORS_ARGUMENTS,
    REQUIRED_ACTIONS,
    ANSWERS,
    ADAPTERS_DAEMON_AVAILABILITY,
    ADAPTERS_REQUIRED_ACTIONS,
    ADAPTERS_ANSWERS,
    SUPERVISION_HELP,
    SUPERVISION_REQUIRED_ACTIONS,
    SUPERVISION_ANSWERS,
)
