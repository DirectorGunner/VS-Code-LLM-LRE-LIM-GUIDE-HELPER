"""The `manage fleet` area: register this node, read the roster, and reconcile after isolation.

Every verb here gates on `KAIZEN_DIST_MODE`. The default `off` refuses `DENIED_DIST_MODE_OFF` before
any fleet database is opened or created, so a single-machine install stays inert. Each verb reaches
the fleet plane through `kaizen_components.fleet.records`, which routes to the daemon over loopback
when one holds the fleet handle and break-glass direct-opens a store when none does.

The reads publish a roster: node identity, role, display name, and whether the node retired. Leases,
heartbeats, and coordinator epochs stay inside the coordination plane, so the projection names the
keys it returns rather than filtering a wider structure and leaking the next key added to it.
"""

from __future__ import annotations

from kaizen_components.language_text import word, command

from typing import Any

from kaizen_components.denials import KaizenDenied
from kaizen_components.savmi.request import _identifier
from kaizen_components.savmi.request import _limit
from kaizen_components.savmi.request import _payload
from kaizen_components.savmi.request import _reject_extra
from kaizen_components.savmi.search_filters import fetch_limit, read_filters

_REGISTER_FIELDS = ("role", "tailnet_name", "capabilities", "summary")
_RECONCILE_FIELDS = ("action", "hub_remote", "stale_after_s", "skew_margin_s", "summary")
_ROSTER_KEYS = ("node_id", "role", "tailnet_name", "retired")


def _roster(limit: int | None) -> dict[str, Any]:
    """The bounded node roster with the routing marker the fleet plane answered through."""

    from kaizen_components.fleet.records import fleet_digest

    digest = fleet_digest({"limit": limit})
    nodes = [{key: node.get(key) for key in _ROSTER_KEYS} for node in digest.get("nodes") or ()]
    counts = digest.get("counts") or {}
    return {
        "status": digest.get("status", "OK"),
        "project": digest.get("project"),
        "node_id": digest.get("node_id"),
        "nodes": nodes,
        "count": len(nodes),
        "total": counts.get("nodes", len(nodes)),
        "via": digest.get("via"),
    }


def _fleet(leaf, verb: str, options: dict) -> dict[str, Any]:
    if verb == "register":
        from kaizen_components.fleet.records import node_register

        payload = _payload(options)
        _reject_extra(payload, _REGISTER_FIELDS)
        return node_register(payload)
    if verb == "search":
        roster = _roster(fetch_limit(options, None, filtered=("--query",)))
        return read_filters(roster, options, status=False)
    if verb == "return":
        anchor = _identifier(leaf, options)
        roster = _roster(None)
        for node in roster["nodes"]:
            if node["node_id"] == anchor:
                return {
                    "status": "OK",
                    "record": node,
                    "project": roster["project"],
                    "via": roster["via"],
                }
        raise KaizenDenied(
            "DENIED_RECORD_NOT_FOUND",
            {"node_id": anchor, "known": [node["node_id"] for node in roster["nodes"]],
             "required_action": word('runtime.manage.adapters.fleet.node_missing', command_manage_fleet_search=command('manage', 'fleet', 'search'))},
            exit_code=1,
        )
    from kaizen_components.fleet.records import reconcile

    payload = _payload(options)
    _reject_extra(payload, _RECONCILE_FIELDS)
    return reconcile(payload)
