"""Explicit formatted consumers in the runtime message namespace, one module per key family."""

from .runtime_formats_adapt import ADAPT_FORMAT_KEYS
from .runtime_formats_answer import ANSWER_FORMAT_KEYS
from .runtime_formats_daemon import DAEMON_FORMAT_KEYS
from .runtime_formats_discovery import DISCOVERY_FORMAT_KEYS
from .runtime_formats_flag import FLAG_FORMAT_KEYS
from .runtime_formats_guard import GUARD_FORMAT_KEYS
from .runtime_formats_improve import IMPROVE_FORMAT_KEYS
from .runtime_formats_lane import LANE_FORMAT_KEYS
from .runtime_formats_launcher import LAUNCHER_FORMAT_KEYS
from .runtime_formats_manage import MANAGE_FORMAT_KEYS
from .runtime_formats_neutral import NEUTRAL_FORMAT_KEYS
from .runtime_formats_recovery import RECOVERY_FORMAT_KEYS
from .runtime_formats_required_action import REQUIRED_ACTION_FORMAT_KEYS
from .runtime_formats_rollback import ROLLBACK_FORMAT_KEYS
from .runtime_formats_savmi import SAVMI_FORMAT_KEYS
from .runtime_formats_scope import SCOPE_FORMAT_KEYS
from .runtime_formats_template import TEMPLATE_FORMAT_KEYS
from .runtime_formats_verify import VERIFY_FORMAT_KEYS

RUNTIME_FORMAT_KEYS = frozenset().union(
    ADAPT_FORMAT_KEYS,
    ANSWER_FORMAT_KEYS,
    DAEMON_FORMAT_KEYS,
    DISCOVERY_FORMAT_KEYS,
    FLAG_FORMAT_KEYS,
    GUARD_FORMAT_KEYS,
    IMPROVE_FORMAT_KEYS,
    LANE_FORMAT_KEYS,
    LAUNCHER_FORMAT_KEYS,
    MANAGE_FORMAT_KEYS,
    NEUTRAL_FORMAT_KEYS,
    RECOVERY_FORMAT_KEYS,
    REQUIRED_ACTION_FORMAT_KEYS,
    ROLLBACK_FORMAT_KEYS,
    SAVMI_FORMAT_KEYS,
    SCOPE_FORMAT_KEYS,
    TEMPLATE_FORMAT_KEYS,
    VERIFY_FORMAT_KEYS,
)
