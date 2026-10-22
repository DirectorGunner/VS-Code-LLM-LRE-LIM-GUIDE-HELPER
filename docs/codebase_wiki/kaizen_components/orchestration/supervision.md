# `kaizen_components/orchestration/supervision`

[Up: `kaizen_components/orchestration`](../orchestration.md) · [Codebase wiki](../../CODEBASE_WIKI.md)

Static mixins for the public Supervisor facade.

## Files

- `__init__.py`: Static mixins for the public Supervisor facade.
- `adapter_lifecycle.py`: SupervisorAdapterLifecyclePart implementation fragment.
- `approvals.py`: SupervisorApprovalsPart implementation fragment.
- `boot_control.py`: SupervisorBootControlPart implementation fragment.
- `capability_refresh.py`: SupervisorCapabilityRefreshPart implementation fragment.
- `capability_storage.py`: SupervisorCapabilityStoragePart implementation fragment.
- `continuation_history.py`: SupervisorContinuationHistoryPart implementation fragment.
- `continuation_resume.py`: SupervisorContinuationResumePart implementation fragment: eligibility, profile and prompt of a resume.
- `continuation_resume_steps.py`: SupervisorContinuationResumeStepsPart: the steps of a driven conversation resume, on one shared resume state.
- `diff_approvals.py`: SupervisorDiffApprovalsPart implementation fragment.
- `dispatch.py`: SupervisorDispatchPart implementation fragment.
- `fleet_control.py`: SupervisorFleetControlPart implementation fragment.
- `lifecycle.py`: SupervisorLifecyclePart implementation fragment.
- `local_capabilities.py`: SupervisorLocalCapabilitiesPart implementation fragment.
- `local_platform_probe.py`: SupervisorLocalPlatformProbePart implementation fragment.
- `provider_capture.py`: SupervisorProviderCapturePart: typed denials for the retired capture plane.
- `provider_targets.py`: SupervisorProviderTargetsPart implementation fragment.
- `runtime_loop.py`: SupervisorRuntimeLoopPart implementation fragment.
- `runtime_registration.py`: SupervisorRuntimeRegistrationPart implementation fragment.
- `session_bindings.py`: SupervisorSessionBindingsPart implementation fragment.
- `session_capabilities.py`: SupervisorSessionCapabilitiesPart implementation fragment.
- `session_commands.py`: SupervisorSessionCommandsPart implementation fragment.
- `session_events.py`: SupervisorSessionEventsPart implementation fragment.
- `session_preparation.py`: Bounded validation and profile preparation shared by session start and resume.
- `session_profile.py`: SupervisorSessionProfilePart implementation fragment.
- `session_requests.py`: SupervisorSessionRequestsPart implementation fragment.
- `session_start.py`: SupervisorSessionStartPart implementation fragment: the admission checks and preparation of a session start.
- `session_start_steps.py`: SupervisorSessionStartStepsPart: the steps of an admitted session start, on one shared start state.
- `turn_launch.py`: SupervisorTurnLaunchPart implementation fragment.
- `vendor_preflight.py`: SupervisorVendorPreflightPart implementation fragment.
- `vendor_runtime.py`: Contained vendor process homes and their exact cleanup boundaries.
- `workflow_relaunch.py`: SupervisorWorkflowRelaunchPart implementation fragment.
- `workflow_revision.py`: SupervisorWorkflowRevisionPart implementation fragment.
- `workflow_routes.py`: SupervisorWorkflowRoutesPart implementation fragment.

## Calls into other folders, as caller and callee pairs

- [`kaizen_components`](../../kaizen_components.md): 158
- [`kaizen_components/orchestration`](../orchestration.md): 106
- [`kaizen_components/fleet`](../fleet.md): 28
- [`kaizen_components/database_lifecycle`](../database_lifecycle.md): 23
- [`kaizen_components/orchestration/adapters`](adapters.md): 10
- [`kaizen_components/orchestration/workflow_contract_runtime`](workflow_contract_runtime.md): 10
- [`kaizen_components/session_record_store`](../session_record_store.md): 10
- [`kaizen_components/fleet/coordination_leases`](../fleet/coordination_leases.md): 8
- [`kaizen_components/orchestration/policy_snapshots`](policy_snapshots.md): 8
- [`kaizen_components/backends`](../backends.md): 1
- [`kaizen_components/doctrine`](../doctrine.md): 1
- [`kaizen_components/manage`](../manage.md): 1
- [`kaizen_components/orchestration/history_queries`](history_queries.md): 1

## Calls from other folders, as caller and callee pairs

- [`tests/records`](../../tests/records.md): 25
- [`tests`](../../tests.md): 5
