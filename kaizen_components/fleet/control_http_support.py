"""HTTP control service over the private tailnet.

NON-AUTHORITATIVE live control. Every MUTATION this service accepts APPENDS one coord_event through the
FleetStore's single write path; the PURE reducers decide truth. The service NEVER mutates authoritative
state directly (no lease is granted here, no nodes row is force-set to "held"), it records a request
and lets :mod:`fleet.reducers` / the coordinator resolve it. It is the wire a peer on the tailnet uses
to drive the daemon over HTTP; the loopback lab remains the contract's accepted local form.

Trust model: the private tailnet IS the trust boundary, with no envelopes, keys, or
signing anywhere on this surface. Requests are plain JSON; mutating POSTs carry ``origin_node`` for
attribution, and transfers that move content carry their own SHA-256 checks against ERRORS. The bind
guard is the perimeter: a non-loopback bind requires tailnet membership, and a wildcard bind is always
refused (a control port is never world-facing).

Stdlib only (http.server ThreadingHTTPServer + urllib client). fleet/* is import-guard allowlisted for
process/network capability. Ledger content integrity is :mod:`fleet.ledger_verify`'s concern (hash
recomputation over stored rows), never a wire gate here.
"""

from __future__ import annotations

import http.client
import json
import secrets
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Callable
from urllib.parse import parse_qs, quote, urlsplit

from kaizen_components.language_text import word
from ..denials import KaizenDenied
from ..paths import shown_error
from . import net, reducers

# The env var an operator sets to enable + address the control service (supervisor reads it at boot).
CONTROL_BIND_ENV = "KAIZEN_CONTROL_BIND"

# Request body hard cap, a hostile client must not stream an unbounded body into memory.
_MAX_BODY_BYTES = 1 << 20  # 1 MiB
# How much of an OVERSIZED body the 413 path drains before closing: enough that a legitimate client
# finishing its write can read the 413 (never a mid-write reset), bounded so a hostile Content-Length
# cannot make the server read forever.
_MAX_DRAIN_BYTES = 8 << 20  # 8 MiB
_MAX_EVENTS_LIMIT = 5000

# Loopback host spellings that are always allowed to bind (no tailnet needed).
_LOOPBACK_HOSTS = {"127.0.0.1", "::1", "localhost"}
# Wildcard binds (all interfaces) are always refused, a control port is never world-facing.
_WILDCARD_HOSTS = {"", "0.0.0.0", "::"}

# HTTP status mapping by denial family: contention is 409 (conflict), everything else structured is 400.
_CONTENTION_CODES = {
    "DENIED_DISPATCH_UNLEASED",
    "DENIED_NOT_HOLDER",
    "DENIED_LEASE_NOT_HELD",
    "DENIED_LEASE_HELD",
}

_ENDPOINTS = (
    "GET /v1/probe",
    "GET /v1/health",
    "GET /v1/events",
    "POST /v1/heartbeat",
    "POST /v1/lease/claim",
    "POST /v1/lease/release",
    "POST /v1/dispatch",
    "POST /v1/steer",
    "POST /v1/cancel",
    "POST /v1/events/append",
    "POST /v1/submission/manifest",
    "POST /v1/submission/chunk",
    "POST /v1/submission/complete",
)

# --- bind guard ----------------------------------------------------------------------------------

# --- the service ---------------------------------------------------------------------------------


def _endpoints_implementation():
    from .control_endpoints import endpoints

    return endpoints


def _utc_iso() -> str:
    return _endpoints_implementation()._utc_iso()


def assert_bind_allowed(host: str, tailnet_probe: Callable[[], bool]) -> None:
    _endpoints_implementation().assert_bind_allowed(host, tailnet_probe)


def _make_handler(service: "ControlService"):
    return _endpoints_implementation()._make_handler(service)


def _status_for_code(code: str | None) -> int:
    return _endpoints_implementation()._status_for_code(code)


def _split_bind(bind: str) -> tuple[str, int]:
    return _endpoints_implementation()._split_bind(bind)


def _route_of(path: str) -> str:
    return _endpoints_implementation()._route_of(path)


def _parse_cursor(cursor: str) -> tuple[str, str] | None:
    return _endpoints_implementation()._parse_cursor(cursor)


def _first(query: dict[str, list[str]], key: str, default: str) -> str:
    return _endpoints_implementation()._first(query, key, default)


def _float_arg(value: str, default: float) -> float:
    return _endpoints_implementation()._float_arg(value, default)


class ControlService:
    """The HTTP control service over a FleetStore. Boots a ThreadingHTTPServer on ``bind`` and appends
    coord_events for every accepted mutation (never grants/mutates authoritative state directly);
    mutating POSTs are plain JSON carrying ``origin_node`` (the tailnet is the trust boundary).
    ``.address`` exposes the bound (host, port) after start (supports :0 -> a real ephemeral port).
    ``stop()`` is idempotent.

    ``logger`` is a plain CALLABLE convention (the supervisor passes its ``log`` method), NEVER assume
    a logging.Logger. The BaseHTTPRequestHandler's log_message is overridden to route through it so
    stdout/stderr stay pristine (do not regress to logging.Logger)."""

    def __init__(
        self,
        store: Any,
        identity: dict,
        *,
        bind: str,
        relay: Callable[[dict], dict] | None = None,
        tailnet_probe: Callable[[], bool] = net.on_tailnet,
        logger: Callable[[str], None] | None = None,
        long_poll_max_s: float = 25.0,
    ) -> None:
        self._store = store
        self._identity = identity
        self._relay = relay
        self._tailnet_probe = tailnet_probe
        self._logger = logger
        self._long_poll_max_s = float(long_poll_max_s)
        host, port = _split_bind(bind)
        self._bind_host = host
        self._bind_port = port
        self._httpd: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None
        self.address: tuple[str, int] | None = None
        self._started_monotonic: float | None = None

    # --- lifecycle ---------------------------------------------------------

    def start(self) -> dict[str, Any]:
        """Guard the bind, then serve_forever on a daemon thread."""
        assert_bind_allowed(self._bind_host, self._tailnet_probe)
        handler = _make_handler(self)
        httpd = ThreadingHTTPServer((self._bind_host, self._bind_port), handler)
        httpd.daemon_threads = True
        self._httpd = httpd
        host, port = httpd.server_address[0], httpd.server_address[1]
        assert isinstance(host, str)
        self.address = host, port
        thread = threading.Thread(target=httpd.serve_forever, name="kaizen-control-http", daemon=True)
        thread.start()
        self._thread = thread
        self._started_monotonic = time.monotonic()
        self._log(f"control http listening on {host}:{port}")
        return {"status": "OK", "address": f"{host}:{port}"}

    def stop(self) -> None:
        """Idempotent shutdown: stop serve_forever, close the socket, join the thread."""
        httpd = self._httpd
        if httpd is not None:
            try:
                httpd.shutdown()
            except Exception:  # noqa: BLE001 (teardown must not raise)
                pass
            try:
                httpd.server_close()
            except Exception:  # noqa: BLE001
                pass
            self._httpd = None
        thread = self._thread
        if thread is not None:
            thread.join(timeout=2.0)
            self._thread = None

    def _log(self, message: str) -> None:
        if self._logger is not None:
            try:
                self._logger(message)
            except Exception:  # noqa: BLE001 (logging must never break a control path)
                pass

    # --- request handling (called from the handler; returns (status, payload)) ------------------

    def handle_get(self, path: str, query: dict[str, list[str]]) -> tuple[int, dict[str, Any]]:
        """Dispatch GET route -> (status, payload); unsigned reads only; unknown route -> 404 DENIED_CONTROL_UNKNOWN_ENDPOINT."""
        route = _route_of(path)
        if route == "/v1/probe":
            return 200, {
                "status": "OK",
                "node_id": self._store.node_id,
                "ts": _utc_iso(),
                "endpoints": list(_ENDPOINTS),
            }
        if route == "/v1/health":
            return self._handle_health()
        if route == "/v1/events":
            return self._handle_events(query)
        return 404, {"status": "DENIED", "code": "DENIED_CONTROL_UNKNOWN_ENDPOINT", "path": path}

    def _handle_health(self) -> tuple[int, dict[str, Any]]:
        """The healthcheck: unsigned read-only (same trust as /v1/probe, liveness probes carry no
        keys), appends NOTHING. Uptime + event count + the replica-view staleness block (fleet.metrics
        pure projections), enough for a monitor to alert on a wedged or stale node without auth."""
        from . import metrics

        events = self._store.coord_events()
        uptime = time.monotonic() - self._started_monotonic if self._started_monotonic is not None else 0.0
        return 200, {
            "status": "OK",
            "node_id": self._store.node_id,
            "ts": _utc_iso(),
            "uptime_s": round(max(uptime, 0.0), 3),
            "coord_events": len(events),
            "sync_staleness": metrics.sync_staleness(events, self._store.node_id, _utc_iso()),
            "synced": bool(getattr(self._store, "hub_attached", False)),
        }

    def handle_post(self, path: str, wire: Any) -> tuple[int, dict[str, Any]]:
        """Dispatch a plain-JSON mutating POST and map structured failures to HTTP status.

        Trust model: no envelopes anywhere, because the tailnet is the boundary. Hub-exchange routes
        carry their own SHA-256 checks; attribution routes require ``origin_node`` in the body."""
        route = _route_of(path)
        body = wire if isinstance(wire, dict) else {}
        plain_routes = {
            "/v1/events/append": self._op_events_append,
            "/v1/submission/manifest": self._op_submission_manifest,
            "/v1/submission/chunk": self._op_submission_chunk,
            "/v1/submission/complete": self._op_submission_complete,
        }
        plain = plain_routes.get(route)
        if plain is not None:
            result = plain(body)
            if isinstance(result, dict) and result.get("status") in ("DENIED", "ERROR"):
                return _status_for_code(result.get("code")), result
            return 200, result
        attributed_routes = {
            "/v1/heartbeat": self._op_heartbeat,
            "/v1/lease/claim": self._op_lease_claim,
            "/v1/lease/release": self._op_lease_release,
            "/v1/dispatch": self._op_dispatch,
            "/v1/steer": self._op_steer,
            "/v1/cancel": self._op_cancel,
        }
        handler = attributed_routes.get(route)
        if handler is None:
            return 404, {"status": "DENIED", "code": "DENIED_CONTROL_UNKNOWN_ENDPOINT", "path": path}
        origin_node = body.get("origin_node")
        if not isinstance(origin_node, str) or not origin_node:
            return 400, {"status": "DENIED", "code": "DENIED_CONTROL_ORIGIN_REQUIRED",
                         "required_action": word('runtime.fleet.required_action.mutating_control_posts_carry')}
        # origin_node is wire-level attribution, not op args: handlers keep their exact body shape.
        result = handler({k: v for k, v in body.items() if k != "origin_node"}, origin_node)
        # A handler may return a structured DENIED (contention) or ERROR (relay fault) payload; both map
        # through the status table, an ERROR body must ride a 500, never a 200 (truthful HTTP status).
        if isinstance(result, dict) and result.get("status") in ("DENIED", "ERROR"):
            return _status_for_code(result.get("code")), result
        return 200, result

    # --- read: events (unsigned, long-poll-capable) ---------------------------------------------

    def _handle_events(self, query: dict[str, list[str]]) -> tuple[int, dict[str, Any]]:
        since = _first(query, "since", "")
        wait = _float_arg(_first(query, "wait", "0"), 0.0)
        limit = min(max(1, int(_float_arg(_first(query, "limit", "500"), 500.0))), _MAX_EVENTS_LIMIT)
        events, cursor = self._events_since(since, limit)
        if events or wait <= 0:
            return 200, {"status": "OK", "events": events, "cursor": cursor}
        # Long-poll: re-poll the store every 0.5s up to min(wait, long_poll_max_s); on timeout return an
        # EMPTY events list truthfully (a timeout is a truthful "nothing new", not an error).
        deadline = time.monotonic() + min(wait, self._long_poll_max_s)
        while time.monotonic() < deadline:
            time.sleep(0.5)
            events, cursor = self._events_since(since, limit)
            if events:
                break
        return 200, {"status": "OK", "events": events, "cursor": cursor}

    def _events_since(self, since: str, limit: int) -> tuple[list[dict[str, Any]], str]:
        """Return coord_events strictly after the opaque cursor ``"<created_at>|<id>"`` (ordered by
        (created_at, id)), capped at ``limit``, plus the new cursor (the last returned row's pair, or the
        incoming cursor when nothing new). An absent/empty ``since`` starts from the beginning."""
        # FleetStore returns canonical (created_at, id) order; re-sorting every long-poll tick is wasteful.
        rows = self._store.coord_events()
        after = _parse_cursor(since)
        out: list[dict[str, Any]] = []
        for row in rows:
            pair = (str(row.get("created_at") or ""), str(row.get("id") or ""))
            if after is not None and pair <= after:
                continue
            out.append(row)
            if len(out) >= max(1, limit):
                break
        if out:
            last = out[-1]
            cursor = f"{last.get('created_at')}|{last.get('id')}"
        else:
            cursor = since or ""
        return out, cursor

    # --- hub exchange (unsigned; SHA-256 integrity only) ----------------------------------------

    def _op_events_append(self, body: dict[str, Any]) -> dict[str, Any]:
        """Ingest a sibling's coord_events through the validating store path; source_event_id makes
        replay idempotent. Per-event refusals are reported, never fatal to the batch."""
        from . import hub

        events = body.get("events")
        if not isinstance(events, list):
            return {"status": "DENIED", "code": "DENIED_CONTROL_MALFORMED",
                    "required_action": word('runtime.fleet.required_action.body_carry_events_coord')}
        return hub.ingest_events(self._store, events)

    def _op_submission_manifest(self, body: dict[str, Any]) -> dict[str, Any]:
        from ..paths import TOOL_ROOT
        from . import hub

        result = hub.receive_manifest(TOOL_ROOT, body.get("manifest"))
        if result.get("status") == "OK":
            manifest = body["manifest"]
            self._store.append_coord_event(
                "submission", "received",
                summary=f"Submission staged for approval: {result['submission_id']}.",
                payload={"submission_id": result["submission_id"],
                         "machine": manifest.get("machine"), "name": manifest.get("name"),
                         "files": len(manifest.get("files") or []),
                         "manifest_sha256": manifest.get("manifest_sha256")},
            )
        return result

    def _op_submission_chunk(self, body: dict[str, Any]) -> dict[str, Any]:
        from ..paths import TOOL_ROOT
        from . import hub

        return hub.receive_chunk(TOOL_ROOT, body)

    def _op_submission_complete(self, body: dict[str, Any]) -> dict[str, Any]:
        from ..paths import TOOL_ROOT
        from . import hub

        result = hub.complete_submission(TOOL_ROOT, str(body.get("submission_id") or ""))
        if result.get("status") != "OK":
            self._store.append_coord_event(
                "submission", "failed",
                summary="Submission failed its integrity verification.",
                payload={"submission_id": body.get("submission_id"), "code": result.get("code")},
            )
        return result

    # --- mutating ops (each APPENDS a coord_event; never mutates authoritative state) ------------

    def _op_heartbeat(self, body: dict[str, Any], origin_node: str) -> dict[str, Any]:
        """A peer's liveness heartbeat. Appends heartbeat/point with the ORIGIN in the payload, it does
        NOT call store.heartbeat() (that would advance the RECEIVER's nodes.last_heartbeat; a peer's
        liveness must be attributed to the ORIGIN, not the daemon that received it). The appender column
        is truthfully the receiver; the payload carries who is actually alive."""
        payload: dict[str, Any] = {"ts": _utc_iso(), "via": "control-http", "origin_node": origin_node}
        capabilities = body.get("capabilities")
        if isinstance(capabilities, dict):
            payload["capabilities"] = capabilities
        event = self._store.append_coord_event("heartbeat", "point", summary="Peer heartbeat via control-http.", payload=payload)
        return {"status": "OK", "origin_node": origin_node, "coord_event_id": event["id"]}

    def _op_lease_claim(self, body: dict[str, Any], origin_node: str) -> dict[str, Any]:
        """Record a lease REQUEST on behalf of the origin. NEVER grants (the control service appends
        lease/requested events and the reducer/coordinator decides). origin_node rides the payload."""
        from . import coordination

        scope_key = body.get("scope_key")
        if not scope_key:
            return {"status": "DENIED", "code": "DENIED_LEASE_SCOPE_REQUIRED",
                    "required_action": word('runtime.fleet.required_action.body_carry_scope_key')}
        mode = body.get("mode", "advisory")
        try:
            ttl = int(body["ttl_s"]) if body.get("ttl_s") is not None else coordination.DEFAULT_TTL_S
        except (TypeError, ValueError):
            # A signed-but-garbage ttl_s is a structured 400, not an untyped 500.
            return {"status": "DENIED", "code": "DENIED_CONTROL_MALFORMED",
                    "required_action": word('runtime.fleet.required_action.ttl_integer')}
        return coordination.request_lease(self._store, scope_key, mode=mode, ttl_s=ttl, origin_node=origin_node)

    def _op_lease_release(self, body: dict[str, Any], origin_node: str) -> dict[str, Any]:
        """Release the origin's lease. coordination.release_lease with origin_node=envelope node, the
        verified signature substitutes for the self-node check, so a remote holder releases its OWN lease
        through the daemon. Structured denials (DENIED_NOT_HOLDER / DENIED_LEASE_NOT_HELD) surface as
        409 via the caller's status mapping."""
        from . import coordination

        scope_key = body.get("scope_key")
        if not scope_key:
            return {"status": "DENIED", "code": "DENIED_LEASE_SCOPE_REQUIRED",
                    "required_action": word('runtime.fleet.required_action.body_carry_scope_key')}
        try:
            return coordination.release_lease(self._store, scope_key, origin_node=origin_node)
        except KaizenDenied as denied:
            return denied.payload()

    def _op_dispatch(self, body: dict[str, Any], origin_node: str) -> dict[str, Any]:
        """LEASE-GATED dispatch request. The gate is AT THE REDUCER: a fresh reducers.reduce_lease over
        the store's coord_events (with the store clock as ``now``) must show the ORIGIN node as the
        active GRANTED holder of scope_key, else DENIED_DISPATCH_UNLEASED (409). When held, append
        dispatch/requested {origin_node, target_node, task, scope_key}. EXECUTION is the dispatch
        executor's job; this endpoint records the gated request only."""
        scope_key = body.get("scope_key")
        target_node = body.get("target_node")
        task = body.get("task")
        if not (scope_key and target_node and task):
            return {"status": "DENIED", "code": "DENIED_DISPATCH_FIELDS_REQUIRED",
                    "required_action": word('runtime.fleet.required_action.body_carry_scope_key_target')}
        leases = reducers.reduce_lease(self._store.coord_events(), now=_utc_iso())
        active = leases.get(scope_key)
        if not active or active.get("state") != "held" or active.get("holder") != origin_node:
            return {
                "status": "DENIED",
                "code": "DENIED_DISPATCH_UNLEASED",
                "scope_key": scope_key,
                "origin_node": origin_node,
                "current_holder": active.get("holder") if active else None,
                "required_action": word('runtime.fleet.required_action.hold_lease_scope_key'),
            }
        event = self._store.append_coord_event(
            "dispatch",
            "requested",
            summary=f"Dispatch requested to {target_node} for {scope_key}.",
            scope_key=scope_key,
            payload={"origin_node": origin_node, "target_node": target_node, "task": task, "scope_key": scope_key},
        )
        return {"status": "OK", "scope_key": scope_key, "target_node": target_node, "coord_event_id": event["id"]}

    def _op_steer(self, body: dict[str, Any], origin_node: str) -> dict[str, Any]:
        return self._relay_op("steer", body, origin_node)

    def _op_cancel(self, body: dict[str, Any], origin_node: str) -> dict[str, Any]:
        return self._relay_op("cancel", body, origin_node)

    def _relay_op(self, op: str, body: dict[str, Any], origin_node: str) -> dict[str, Any]:
        """Relay a steer/cancel to the in-process supervisor handler and surface its response VERBATIM.
        No relay configured => DENIED_CONTROL_NO_SUPERVISOR. A supervisor without live steer/cancel
        handlers answers DENIED_UNKNOWN_OP (truthful); the relay seam is proven end to end either
        way."""
        if self._relay is None:
            return {"status": "DENIED", "code": "DENIED_CONTROL_NO_SUPERVISOR",
                    "required_action": word('runtime.fleet.required_action.process_supervisor_relay_configured')}
        try:
            return self._relay({"op": op, "args": body, "origin_node": origin_node})
        except Exception as error:  # noqa: BLE001 (a relay bug is a 500, not a crashed server)
            return {"status": "ERROR", "code": "ERROR_CONTROL_INTERNAL", "message": shown_error(error)}

# --- request handler factory ---------------------------------------------------------------------

# --- HTTP status mapping -------------------------------------------------------------------------

# --- small parse helpers -------------------------------------------------------------------------

# --- client helpers (urllib; denials come back as structured JSON, not exceptions) ---------------
