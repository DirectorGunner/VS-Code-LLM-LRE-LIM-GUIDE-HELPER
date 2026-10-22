"""SupervisorProviderCapturePart: typed denials for the retired capture plane.

Session/revise and session/audit-mode rode the retired provider_io_entries / model_io_entries
payload planes. The Part survives as the routed denial surface so the MRO,
supervision package exports, and boot_control routes stay stable, and there is
no recreation path. Observed sessions arrive through the normalized session
import instead.
"""

from __future__ import annotations

from typing import Any, TYPE_CHECKING
from kaizen_components.language_text import word

if TYPE_CHECKING:
    from kaizen_components.orchestration.supervisor_shared import SupervisorShared
else:
    SupervisorShared = object


_RETIRED = {
    "status": "DENIED",
    "code": "DENIED_LEGACY_EXECUTION_STREAM_RETIRED",
    "required_action": (
        word('runtime.orchestration.supervision.required_action.raw_provider_model_payload')
    ),
}


class SupervisorProviderCapturePart(SupervisorShared):
    def _handle_session_revise(self, args: dict[str, Any]) -> dict[str, Any]:
        del args
        return dict(_RETIRED)

    def _handle_session_audit_mode(self, args: dict[str, Any]) -> dict[str, Any]:
        del args
        return dict(_RETIRED)
