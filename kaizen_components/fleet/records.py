"""Fleet record handlers behind `manage fleet`: payload dict in, dict out.

Each handler:
- gates on ``KAIZEN_DIST_MODE != off`` (default ``off`` stays inert, DENIED_DIST_MODE_OFF, exit 2);
- ROUTES via :func:`_route`: when a live daemon holds the pidfile, the call goes through the daemon
  loopback (the daemon owns the single fleet.db handle); otherwise it BREAK-GLASS direct-opens a
  FleetStore (refused if a daemon is live), does the work, and closes.

- :func:`node_register`: register or update this node in the fleet.
- :func:`fleet_digest`: the fleet projection (nodes + coordinator + leases) the roster reads reduce.
- :func:`reconcile`: reconcile after isolation or node loss: reconcile | sweep | status.
- :func:`_local_approval_lookup`: the local approval read the daemon's dispatch-apply leg gates on.
"""

from __future__ import annotations

from kaizen_components.language_text import command, flag, word

import os
from typing import Any, Callable

from ..denials import KaizenDenied
from ..orchestration.modes import dist_mode
from ..paths import TOOL_ROOT
from ..schemas import validate_record
from . import store as fleet_store


def _integer_field(field: str) -> str:
    if field == 'stale_after_s':
        return word('field.stale_after_s')
    if field == 'skew_margin_s':
        return word('field.skew_margin_s')
    return field


def _integer(value: Any, field: str) -> int | None:
    """Parse an optional integer payload field or raise a structured payload denial."""
    if value is None:
        return None
    try:
        return int(value)
    except (TypeError, ValueError) as error:
        raise KaizenDenied(
            "DENIED_PAYLOAD_VALUE",
            {"field": field, "required_action": word('runtime.manage.fleet_messages.input.integer', field=_integer_field(field))},
            exit_code=2,
        ) from error


def _require_dist_mode() -> str:
    """Refuse when distribution is off (the default). Keeps every off-mode path inert: no fleet.db is
    ever created, no coord row written, until an operator opts in via KAIZEN_DIST_MODE=observe|active."""
    mode = dist_mode()
    if mode == "off":
        raise KaizenDenied(
            "DENIED_DIST_MODE_OFF",
            {
                "dist_mode": mode,
                "required_action": word('runtime.manage.fleet_messages.mode.off'),
            },
            exit_code=2,
        )
    return mode


def _route(
    op: str,
    op_args: dict[str, Any],
    *,
    send_request: Callable[..., dict] | None = None,
    readonly: bool = False,
) -> dict[str, Any]:
    """Route a fleet op to the daemon loopback when a daemon is live, else break-glass direct-open.

    ``send_request`` is injectable (tests pass a fake to assert the loopback decision without a running
    daemon). When no daemon is live, the op runs against a break-glass FleetStore (opened, used via
    ``op_args['run']``, and closed). ``op_args['run']`` is a callable ``(store) -> dict``."""
    run: Callable[[fleet_store.FleetStore], dict[str, Any]] = op_args["run"]
    if fleet_store.daemon_is_live():
        client = send_request if send_request is not None else _loopback_send
        result = client(op, op_args.get("wire", {}))
        result.setdefault("via", "loopback")
        return result
    # Existing-only reads never initialize or repair fleet state. Writers retain break-glass rules.
    store = fleet_store.open_store_readonly() if readonly else fleet_store.open_store_breakglass()
    try:
        result = run(store)
    finally:
        store.close()
    result.setdefault("via", "break-glass")
    return result


def _loopback_send(op: str, wire_args: dict[str, Any]) -> dict[str, Any]:
    """Real loopback client: reach the daemon that holds fleet.db through the control files its holder record
    names, resolve its token and transport, and send ``{op, args}``."""
    from pathlib import Path

    from ..orchestration import loopback
    from . import holder

    record = holder.live_holder()
    if record is None:
        raise KaizenDenied(
            "DENIED_FLEET_DAEMON_NO_TOKEN",
            {"required_action": word('runtime.manage.fleet_messages.holder.exited')},
            exit_code=1,
        )
    runtime = Path(str(record.get("runtime_dir", "")))
    tokenfile = runtime / "control.token"
    if not tokenfile.is_file():
        raise KaizenDenied(
            "DENIED_FLEET_DAEMON_NO_TOKEN",
            {"required_action": word('runtime.manage.fleet_messages.holder.token')},
            exit_code=1,
        )
    token = tokenfile.read_text(encoding="utf-8").strip()
    response = loopback.send_request(
        Path(str(record.get("data_root", ""))), runtime, {"op": op, "token": token, "args": wire_args, "epoch": 0}
    )
    response.setdefault("via", "loopback")
    return response


# --- node register -------------------------------------------------------------------------------

def node_register(payload: dict[str, Any]) -> dict[str, Any]:
    """Register (or update) this node in the fleet. Body {role, tailnet_name?, capabilities?, summary?}."""
    _require_dist_mode()
    role = payload.get("role")
    if not role:
        raise KaizenDenied(
            "DENIED_NODE_ROLE_REQUIRED",
            {"required_action": word('runtime.manage.fleet_messages.input.role', command=command("manage", "fleet", "register"), flag=flag('--input_json'), field=word('field.role'), choices='|'.join((word('choice.node_role.coordinator'), word('choice.node_role.worker'), word('choice.node_role.hub'), word('choice.node_role.model-server'))))},
            exit_code=2,
        )
    tailnet_name = payload.get("tailnet_name")
    capabilities = payload.get("capabilities")
    summary = payload.get("summary") or f"Register node as {role}."

    # Validate the record shape up front (mode-off never reaches here, so this validates a real intent).
    validate_record(
        "fleet_node",
        {
            k: v
            for k, v in {
                "node_id": fleet_store.identity.node_id(),
                "role": role,
                "tailnet_name": tailnet_name,
                "capabilities_json": capabilities if isinstance(capabilities, dict) else None,
                "summary": summary,
            }.items()
            if v not in (None, "")
        },
    )

    def run(store: fleet_store.FleetStore) -> dict[str, Any]:
        return store.register_node(role, tailnet_name=tailnet_name, capabilities=capabilities)

    return _route(
        "fleet/node-register",
        {"run": run, "wire": {"role": role, "tailnet_name": tailnet_name, "capabilities": capabilities, "summary": summary}},
    )


# --- fleet digest --------------------------------------------------------------------------------

def fleet_digest(payload: dict[str, Any]) -> dict[str, Any]:
    """The fleet digest, nodes (with heartbeat age) + coordinator + leases projection, computed
    fresh from coord_events. An optional ``limit`` caps the nodes listed."""
    _require_dist_mode()
    limit = payload.get("limit")

    def run(store: fleet_store.FleetStore) -> dict[str, Any]:
        return store.digest_readonly(limit=limit)

    return _route("fleet/digest", {"run": run, "wire": {"limit": limit}}, readonly=True)


def _local_approval_lookup(approval_id: str) -> dict[str, Any] | None:
    """Read a local approval row (kaizen.db) as the ``{state, ...}`` shape apply_dispatch gates on.
    The dispatcher's OWN approval (on THIS laptop) authorizes applying a returned patch into THIS
    worktree, so the lookup reads kaizen.db (never fleet.db); a missing approval returns None
    (⇒ DENIED_DISPATCH_APPLY_UNAPPROVED)."""
    from .. import db

    row = db.fetch_one(
        "SELECT id, session_id, state, decided_by FROM approval_requests "
        "WHERE id = ?",
        (approval_id,),
    )
    if row is None:
        return None
    return {"id": row[0], "session_id": row[1], "state": row[2], "decided_by": row[3]}


# --- reconcile -----------------------------------------------------------------------------------

def reconcile(payload: dict[str, Any]) -> dict[str, Any]:
    """Reconcile after isolation or node loss: validate the body up front, then
    _route("fleet/reconcile", ...) so a live daemon serves it over loopback and break-glass otherwise.

    ``action`` selects the leg (default ``reconcile``):
    - ``reconcile``: pull the coord ledger, (optionally) git-fetch, then auto-adopt this node's iso
      scopes or refuse ``DENIED_ISO_CONFLICT`` on overlap (surface-and-confirm);
    - ``sweep``: reclaim heartbeat-stale nodes' leases + cancel their non-terminal dispatches;
    - ``status``: this replica's existing isolation posture without a pull or other mutation.

    Body {action?, hub_remote?, stale_after_s?, skew_margin_s?, summary?}. The git_runner is passed ONLY
    when a hub_remote is EXPLICITLY provided (body or the ``KAIZEN_GIT_HUB_REMOTE`` env), the public
    surface never defaults git operations onto the real repo; with a hub_remote the runner is built on
    paths.TOOL_ROOT and fetch/publish target that explicit operator remote. ``allow_publish`` stays False
    from the public surface: publication is owner-gated, no flag enables it."""
    _require_dist_mode()
    action = payload.get("action") or "reconcile"
    if action not in ("reconcile", "sweep", "status"):
        raise KaizenDenied(
            "DENIED_RECONCILE_ACTION_REQUIRED",
            {"action": action, "required_action": word('runtime.manage.fleet_messages.input.action', command=command("manage", "fleet", "reconcile"), flag=flag('--input_json'), field=word('field.action'), choices='|'.join((word('choice.fleet_action.reconcile'), word('choice.fleet_action.sweep'), word('choice.fleet_action.status'))))},
            exit_code=2,
        )
    # hub_remote comes from the body, falling back to the env the mirror layer reads.
    hub_remote = payload.get("hub_remote") or os.environ.get("KAIZEN_GIT_HUB_REMOTE") or None
    stale_after_s = payload.get("stale_after_s")
    skew_margin_s = payload.get("skew_margin_s")
    stale_value = _integer(stale_after_s, "stale_after_s")
    skew_value = _integer(skew_margin_s, "skew_margin_s")
    summary = payload.get("summary") or f"Reconcile {action}."

    validate_record(
        "fleet_reconcile",
        {
            k: v
            for k, v in {
                "action": action,
                "hub_remote": hub_remote if action == "reconcile" else None,
                "stale_after_s": int(stale_value) if stale_value is not None else None,
                "skew_margin_s": int(skew_value) if skew_value is not None else None,
                # allow_publish is owner-gated, the public surface never enables it, so it is recorded False.
                "allow_publish": False,
                "summary": summary,
            }.items()
            if v not in (None, "")
        },
    )

    def run(store: fleet_store.FleetStore) -> dict[str, Any]:
        from . import coordination, reconcile as reconcile_engine

        if action == "status":
            return {"status": "OK", **reconcile_engine.offline_status(store)}
        if action == "sweep":
            kwargs: dict[str, Any] = {}
            if stale_value is not None:
                kwargs["stale_after_s"] = float(stale_value)
            if skew_value is not None:
                kwargs["skew_margin_s"] = float(skew_value)
            return reconcile_engine.sweep_stale_nodes(store, **kwargs)
        # reconcile: a git_runner is built ONLY when the operator gave an explicit hub_remote (fetch/
        # publish target that remote); allow_publish stays False (owner-gated).
        git_runner = coordination._default_git_runner(str(TOOL_ROOT)) if hub_remote else None
        return reconcile_engine.reconcile(
            store, git_runner, hub_remote=hub_remote, allow_publish=False
        )

    return _route(
        "fleet/reconcile",
        {
            "run": run,
            "wire": {
                "action": action, "hub_remote": hub_remote,
                "stale_after_s": stale_after_s, "skew_margin_s": skew_margin_s, "summary": summary,
            },
        },
        readonly=action == "status",
    )
