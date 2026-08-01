"""HTTP control service over the private tailnet (v8 M11 wire; CP-4 trust model).

NON-AUTHORITATIVE live control. Every MUTATION this service accepts APPENDS one coord_event through the
FleetStore's single write path; the PURE reducers decide truth. The service NEVER mutates authoritative
state directly (no lease is granted here, no nodes row is force-set to "held") -- it records a request
and lets :mod:`fleet.reducers` / the coordinator resolve it. It is the wire a peer on the tailnet uses
to drive the daemon over HTTP; the loopback lab remains the contract's accepted local form.

Trust model (CP-4 owner ruling): the private tailnet IS the trust boundary — no envelopes, keys, or
signing anywhere on this surface. Requests are plain JSON; mutating POSTs carry ``origin_node`` for
attribution, and transfers that move content carry their own SHA-256 checks against ERRORS. The bind
guard is the perimeter: a non-loopback bind requires tailnet membership, and a wildcard bind is always
refused (a control port is never world-facing).

Stdlib only (http.server ThreadingHTTPServer + urllib client). fleet/* is import-guard allowlisted for
process/network capability. Ledger content integrity is :mod:`fleet.ledger_verify`'s concern (hash
recomputation over stored rows), never a wire gate here.
"""

from __future__ import annotations

from .control_http_support import (
    Any,
    BaseHTTPRequestHandler,
    CONTROL_BIND_ENV,
    Callable,
    ControlService,
    KaizenDenied,
    ThreadingHTTPServer,
    _CONTENTION_CODES,
    _ENDPOINTS,
    _LOOPBACK_HOSTS,
    _MAX_BODY_BYTES,
    _MAX_DRAIN_BYTES,
    _MAX_EVENTS_LIMIT,
    _WILDCARD_HOSTS,
    annotations,
    datetime,
    http,
    json,
    net,
    parse_qs,
    quote,
    reducers,
    secrets,
    threading,
    time,
    timezone,
    urllib,
    urlsplit,
)
from .control_endpoints.endpoints import (
    _first,
    _float_arg,
    _get,
    _make_handler,
    _parse_cursor,
    _post,
    _route_of,
    _send,
    _split_bind,
    _status_for_code,
    _utc_iso,
    assert_bind_allowed,
    get_events,
    post,
    probe,
)

__all__ = [
    "Any",
    "BaseHTTPRequestHandler",
    "CONTROL_BIND_ENV",
    "Callable",
    "ControlService",
    "KaizenDenied",
    "ThreadingHTTPServer",
    "annotations",
    "assert_bind_allowed",
    "datetime",
    "get_events",
    "http",
    "json",
    "net",
    "parse_qs",
    "post",
    "probe",
    "quote",
    "reducers",
    "secrets",
    "threading",
    "time",
    "timezone",
    "urllib",
    "urlsplit",
]
