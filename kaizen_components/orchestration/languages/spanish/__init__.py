# kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"manifest"}
"""Compose Spanish content-type PACK mappings for kaizen_components/orchestration into PARTS."""

from .spanish_choices import PACK as CHOICES
from .spanish_help import PACK as HELP
from .spanish_selectors_main import PACK as SELECTORS_MAIN
from .spanish_selectors_verbs import PACK as SELECTORS_VERBS
from .spanish_selectors_arguments import PACK as SELECTORS_ARGUMENTS
from .spanish_required_actions import PACK as REQUIRED_ACTIONS
from .spanish_answers import PACK as ANSWERS
from .spanish_adapters_daemon_availability import PACK as ADAPTERS_DAEMON_AVAILABILITY
from .spanish_adapters_required_actions import PACK as ADAPTERS_REQUIRED_ACTIONS
from .spanish_adapters_answers import PACK as ADAPTERS_ANSWERS
from .spanish_supervision_help import PACK as SUPERVISION_HELP
from .spanish_supervision_required_actions import PACK as SUPERVISION_REQUIRED_ACTIONS
from .spanish_supervision_answers import PACK as SUPERVISION_ANSWERS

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
