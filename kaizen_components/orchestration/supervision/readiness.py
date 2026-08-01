"""Domain-scoped readiness for the supervisor gates that used to read one flat boolean.

``_model_io_ready`` was a single boolean standing for the whole database: any integrity fault
anywhere -- a stale child in the run graph, a rebuildable vector shard (ARC-051) -- darkened provider
writes, capability advertisement, and the Workflow probe together. The partitioned report
(``database_lifecycle/integrity_report.py``) gives each consumer its own question, and ARC-066
requires an operation to consult only the domains it depends on. Every former flag reader now names
its domain at the call site, so what a site depends on is readable where it is read rather than
inferred from an attribute name.

The accessor is a MODULE-LEVEL function, not a mixin method. The supervision parts are flat mixins
with no shared base, and a test may instantiate one part alone as a probe
(``tests/supervisor_cases/engine_registration.py``); a method hung on one part would not exist on
another. A function reading state off the object it is handed works for a lone part, for a
``Supervisor.__new__`` fixture, and for the real daemon alike.

It fails CLOSED on every uncertainty: a missing attribute, an absent block, an unevaluated block, or
a block whose ``ready`` is anything but ``True``. Absence is never read as readiness. Unlike
``integrity_report.integrity_domain``, which raises so ``_initialize_model_io``'s handler can darken
deliberately, these consumers have no such handler -- raising in them would escape as an unhandled
error instead of the structured denial each one is written to return.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, NamedTuple

# Supervisor attribute holding the domain blocks whose gate is OPEN, keyed by domain name. Each
# value is a block of the partitioned report exactly as the gate measured it -- boot takes it from
# `integrity_domain` and stores it unedited. Distinct from `_integrity_recheck`, which is the whole
# last evaluation the STATUS surface projects and which an operator recheck replaces: a gate opens
# once, after the stranded-row recovery that accompanies it, and stays as it was opened.
GATE_DOMAINS_ATTRIBUTE = "_gate_domains"

# Source tree the consumer-map contract test sweeps. Declared here so the sweep's input set is
# closed: moving a consumer outside this package is a deliberate registry edit, not a silent escape.
CONSUMER_PACKAGE = "kaizen_components/orchestration/supervision"

# Accessor names the contract test greps for when it enumerates readiness sites in source.
READINESS_ACCESSOR_NAMES = ("domain_ready",)

# Attributes this migration retired. The contract test proves each has zero live references left --
# by AST sweep, not grep, because the retired name survives legitimately in module prose.
RETIRED_ATTRIBUTES = ("_model_io_ready",)

# `gate` decides whether an operation proceeds or returns a denial; `status` only reports.
CONSUMER_KINDS = ("gate", "status")


class ConsumerSite(NamedTuple):
    """One source site whose behaviour depends on one domain's readiness.

    ``module`` is relative to ``CONSUMER_PACKAGE`` and ``symbol`` is the enclosing function, so a
    consumer that moves to another function fails the contract test rather than passing on a
    per-module set comparison that cannot see the move.
    """

    module: str
    symbol: str
    domain: str
    kind: str


DOMAIN_CONSUMERS: tuple[ConsumerSite, ...] = (
    # Advertisement: what the capability catalog and the engine gate are willing to publish.
    ConsumerSite("capability_storage.py", "_materialize_capabilities", "model_provider_writes", "gate"),
    ConsumerSite("capability_storage.py", "_materialize_capabilities", "model_provider_writes", "gate"),
    ConsumerSite("capability_storage.py", "_materialize_capabilities", "model_provider_writes", "gate"),
    ConsumerSite("local_capabilities.py", "_claude_capability", "model_provider_writes", "gate"),
    ConsumerSite("session_profile.py", "_gate_driven_engine", "model_provider_writes", "gate"),
    ConsumerSite("workflow_routes.py", "_mint_workflow_probe_stop_capability", "model_provider_writes", "gate"),
    ConsumerSite("workflow_routes.py", "_consume_workflow_probe_stop_capability", "model_provider_writes", "gate"),
    # Write and capture: everything that would durably persist an exchange or a hook occurrence.
    ConsumerSite("hook_records.py", "_codex_hooks_record", "model_provider_writes", "gate"),
    ConsumerSite("provider_capture.py", "_handle_capture_record", "model_provider_writes", "gate"),
    ConsumerSite("provider_capture.py", "_handle_capture_record_pair", "model_provider_writes", "gate"),
    ConsumerSite("provider_capture.py", "_handle_session_revise", "model_provider_writes", "gate"),
    ConsumerSite("provider_capture.py", "_handle_session_audit_mode", "model_provider_writes", "gate"),
    ConsumerSite("session_bindings.py", "_audit_adapter_approval", "model_provider_writes", "gate"),
    # Reporting only: the boot stage code, which names why a stage closed and gates nothing.
    ConsumerSite("boot_control.py", "_boot_claimed", "model_provider_writes", "status"),
)


def domain_ready(supervisor: Any, domain: str) -> bool:
    """True only when ``domain``'s gate was measured open. Every other state is False.

    A strict ``bool``: three of these sites publish the result straight into a capability payload,
    and one is read where the flag's tri-state used to need an ``is not True`` identity test.
    """

    blocks = getattr(supervisor, GATE_DOMAINS_ATTRIBUTE, None)
    if not isinstance(blocks, Mapping):
        return False
    block = blocks.get(domain)
    if not isinstance(block, Mapping):
        return False
    return bool(block.get("evaluated")) and block.get("ready") is True
