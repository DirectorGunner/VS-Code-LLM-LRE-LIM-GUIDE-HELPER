# kaizen-language-pack {"kind":"language_pack","language":"english","schema_version":1,"role":"manifest"}
"""Compose English content-type PACK mappings for kaizen_components/reprose_engine into PARTS."""

from .english_allocation_errors import PACK as ALLOCATION_ERRORS
from .english_discovery_messages import PACK as DISCOVERY_MESSAGES
from .english_engine_messages import PACK as ENGINE_MESSAGES
from .english_guard_messages import PACK as GUARD_MESSAGES
from .english_help import PACK as HELP
from .english_provider_messages import PACK as PROVIDER_MESSAGES
from .english_reprose_settings import PACK as REPROSE_SETTINGS
from .english_answers import PACK as ANSWERS
from .english_campaign_selectors_verbs import PACK as CAMPAIGN_SELECTORS_VERBS
from .english_campaign_selectors_arguments import PACK as CAMPAIGN_SELECTORS_ARGUMENTS
from .english_campaign_help import PACK as CAMPAIGN_HELP
from .english_campaign_answers import PACK as CAMPAIGN_ANSWERS
from .english_classification_help import PACK as CLASSIFICATION_HELP
from .english_classification_answers import PACK as CLASSIFICATION_ANSWERS
from .english_controllers_lane_messages import PACK as CONTROLLERS_LANE_MESSAGES
from .english_controllers_launch_messages import PACK as CONTROLLERS_LAUNCH_MESSAGES
from .english_controllers_recovery_messages import PACK as CONTROLLERS_RECOVERY_MESSAGES
from .english_controllers_rollback_messages import PACK as CONTROLLERS_ROLLBACK_MESSAGES
from .english_controllers_required_actions import PACK as CONTROLLERS_REQUIRED_ACTIONS
from .english_controllers_answers import PACK as CONTROLLERS_ANSWERS
from .english_monitor_guard_messages import PACK as MONITOR_GUARD_MESSAGES
from .english_monitor_answers import PACK as MONITOR_ANSWERS

PARTS = (
    ALLOCATION_ERRORS,
    DISCOVERY_MESSAGES,
    ENGINE_MESSAGES,
    GUARD_MESSAGES,
    HELP,
    PROVIDER_MESSAGES,
    REPROSE_SETTINGS,
    ANSWERS,
    CAMPAIGN_SELECTORS_VERBS,
    CAMPAIGN_SELECTORS_ARGUMENTS,
    CAMPAIGN_HELP,
    CAMPAIGN_ANSWERS,
    CLASSIFICATION_HELP,
    CLASSIFICATION_ANSWERS,
    CONTROLLERS_LANE_MESSAGES,
    CONTROLLERS_LAUNCH_MESSAGES,
    CONTROLLERS_RECOVERY_MESSAGES,
    CONTROLLERS_ROLLBACK_MESSAGES,
    CONTROLLERS_REQUIRED_ACTIONS,
    CONTROLLERS_ANSWERS,
    MONITOR_GUARD_MESSAGES,
    MONITOR_ANSWERS,
)
