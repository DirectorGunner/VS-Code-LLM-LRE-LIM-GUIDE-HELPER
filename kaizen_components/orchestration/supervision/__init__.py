"""Static mixins for the public Supervisor facade."""

from .lifecycle import SupervisorLifecyclePart
from .session_bindings import SupervisorSessionBindingsPart
from .boot_control import SupervisorBootControlPart
from .runtime_registration import SupervisorRuntimeRegistrationPart
from .provider_capture import SupervisorProviderCapturePart
from .workflow_routes import SupervisorWorkflowRoutesPart
from .workflow_relaunch import SupervisorWorkflowRelaunchPart
from .workflow_revision import SupervisorWorkflowRevisionPart
from .fleet_control import SupervisorFleetControlPart
from .diff_approvals import SupervisorDiffApprovalsPart
from .approvals import SupervisorApprovalsPart
from .dispatch import SupervisorDispatchPart
from .session_capabilities import SupervisorSessionCapabilitiesPart
from .provider_targets import SupervisorProviderTargetsPart
from .capability_refresh import SupervisorCapabilityRefreshPart
from .capability_storage import SupervisorCapabilityStoragePart
from .local_platform_probe import SupervisorLocalPlatformProbePart
from .local_capabilities import SupervisorLocalCapabilitiesPart
from .vendor_preflight import SupervisorVendorPreflightPart
from .session_preparation import SupervisorSessionPreparationPart
from .session_start import SupervisorSessionStartPart
from .session_profile import SupervisorSessionProfilePart
from .session_requests import SupervisorSessionRequestsPart
from .turn_launch import SupervisorTurnLaunchPart
from .continuation_history import SupervisorContinuationHistoryPart
from .continuation_resume import SupervisorContinuationResumePart
from .session_commands import SupervisorSessionCommandsPart
from .adapter_lifecycle import SupervisorAdapterLifecyclePart
from .session_events import SupervisorSessionEventsPart
from .runtime_loop import SupervisorRuntimeLoopPart

__all__ = [
    "SupervisorAdapterLifecyclePart",
    "SupervisorApprovalsPart",
    "SupervisorBootControlPart",
    "SupervisorCapabilityRefreshPart",
    "SupervisorCapabilityStoragePart",
    "SupervisorContinuationHistoryPart",
    "SupervisorContinuationResumePart",
    "SupervisorDiffApprovalsPart",
    "SupervisorDispatchPart",
    "SupervisorFleetControlPart",
    "SupervisorLifecyclePart",
    "SupervisorLocalCapabilitiesPart",
    "SupervisorLocalPlatformProbePart",
    "SupervisorProviderCapturePart",
    "SupervisorProviderTargetsPart",
    "SupervisorRuntimeLoopPart",
    "SupervisorRuntimeRegistrationPart",
    "SupervisorSessionBindingsPart",
    "SupervisorSessionCapabilitiesPart",
    "SupervisorSessionCommandsPart",
    "SupervisorSessionEventsPart",
    "SupervisorSessionPreparationPart",
    "SupervisorSessionProfilePart",
    "SupervisorSessionRequestsPart",
    "SupervisorSessionStartPart",
    "SupervisorTurnLaunchPart",
    "SupervisorVendorPreflightPart",
    "SupervisorWorkflowRelaunchPart",
    "SupervisorWorkflowRevisionPart",
    "SupervisorWorkflowRoutesPart",
]
