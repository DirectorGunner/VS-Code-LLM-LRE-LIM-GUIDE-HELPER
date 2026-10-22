"""SupervisorFleetControlPart implementation fragment."""

from __future__ import annotations

from pathlib import Path
from typing import Any, TYPE_CHECKING

from kaizen_components.language_text import word
from ...paths import shown_error
from ..control_presentation import denial_payload

from ..supervisor_core import (
    KaizenDenied,
    _Namespace,
)

if TYPE_CHECKING:
    from kaizen_components.orchestration.session_drive_support import DrivenSession
    from kaizen_components.orchestration.supervisor_shared import SupervisorShared
else:
    SupervisorShared = object


def _text_field(args: dict[str, Any], name: str) -> str:
    """One text field a fleet operation cannot run without, or the refusal naming it."""
    value = args.get(name)
    if not isinstance(value, str) or not value:
        raise KaizenDenied("DENIED_FLEET_FIELD_REQUIRED", {
            "field": name,
            "required_action": word('runtime.orchestration.supervision.required_action.fleet_field', field=name),
        }, exit_code=2)
    return value


class SupervisorFleetControlPart(SupervisorShared):
    def repo_root_work_handoff_dir(self) -> Path:
        """The shadow-handoff patch-artifact directory under the runtime dir."""
        return self.runtime_dir / "handoff-artifacts"

    def _handle_fleet(self, op: str, args: dict[str, Any]) -> dict[str, Any]:
        """Serve a fleet op against the daemon-held handle. The daemon is the SOLE fleet.db opener, so
        fleet ops route here rather than opening a second handle."""
        if self._fleet is None:
            return {"status": "DENIED", "code": "DENIED_FLEET_NOT_ACTIVE",
                    "required_action": word('runtime.orchestration.supervision.required_action.distribution_off_fleet_db')}
        try:
            if op == "fleet/node-register":
                return self._fleet.register_node(
                    args.get("role"),
                    tailnet_name=args.get("tailnet_name"),
                    capabilities=args.get("capabilities"),
                )
            if op == "fleet/heartbeat":
                return self._fleet.heartbeat()
            if op == "fleet/digest":
                return self._fleet.digest(limit=args.get("limit"))
            if op == "fleet/coordinator":
                return self._handle_fleet_coordinator(args)
            if op == "fleet/lease":
                return self._handle_fleet_lease(args)
            if op == "fleet/dispatch":
                return self._handle_fleet_dispatch(args)
            if op == "fleet/reconcile":
                return self._handle_fleet_reconcile(args)
            if op == "fleet/hub":
                return self._handle_fleet_hub(args)
            if op == "fleet/metrics":
                # built-in metrics over the daemon-held handle (stats() and metrics stay
                # daemon-only surfaces; pure projections, appends nothing).
                from ...fleet import metrics

                return metrics.fleet_metrics(self._fleet)
            return self._fleet.stats()
        except KaizenDenied as denied:
            # A grantor/holder refusal is a structured DENIED payload, not a daemon error.
            return denied.payload()
        except Exception as error:  # noqa: BLE001 (a fleet op error must not kill the accept loop)
            return {"status": "ERROR", "code": "ERROR_FLEET_OP", "op": op, "message": shown_error(error)}

    def _handle_fleet_hub(self, args: dict[str, Any]) -> dict[str, Any]:
        """Hub exchange against the daemon-held handle: push | pull | apply over the star topology."""
        from ...fleet import hub
        from ...paths import TOOL_ROOT

        action = args.get("action")
        if action == "push":
            return hub.push_events(self._fleet, _text_field(args, "hub_url"))
        if action == "pull":
            return hub.pull_events(self._fleet, _text_field(args, "hub_url"))
        if action == "apply":
            return hub.apply_submission(
                self._fleet, TOOL_ROOT, str(args.get("submission_id") or ""),
                str(args.get("mode") or "stage"),
            )
        return {"status": "DENIED", "code": "DENIED_HUB_ACTION",
                "required_action": word('runtime.orchestration.supervision.required_action.action_push_pull_apply')}

    def _handle_fleet_coordinator(self, args: dict[str, Any]) -> dict[str, Any]:
        """The coordinator-role engine against the daemon-held handle: claim | transfer | release.

        transfer carries the REQUIRED epoch fence over the wire; a wire dict without ``assumed_epoch``
        refuses DENIED_FENCE_EPOCH_REQUIRED exactly as the break-glass leg does, so the loopback route
        cannot become the unfenced back door."""
        from ...fleet import coordination

        action = args.get("action")
        summary = args.get("summary")
        if action == "claim":
            return coordination.claim_coordinator(self._fleet, mode=args.get("mode", "roaming"), summary=summary)
        if action == "transfer":
            return coordination.transfer_coordinator(
                self._fleet, _text_field(args, "to_node"), summary=summary, assumed_epoch=args.get("assumed_epoch")
            )
        if action == "release":
            return coordination.release_coordinator(self._fleet, summary=summary)
        return {"status": "DENIED", "code": "DENIED_COORDINATOR_ACTION_REQUIRED",
                "required_action": word('runtime.orchestration.supervision.required_action.action_claim_transfer_release')}

    def _handle_fleet_lease(self, args: dict[str, Any]) -> dict[str, Any]:
        """The lease engine against the daemon-held handle: request | grant | renew | release | handoff.

        grant/renew carry the REQUIRED epoch fence over the wire; a wire dict without ``assumed_epoch``
        refuses DENIED_FENCE_EPOCH_REQUIRED exactly as the break-glass leg does, so the loopback route
        cannot become the unfenced back door."""
        from ...fleet import coordination

        action = args.get("action")
        summary = args.get("summary")
        ttl = int(args["ttl_s"]) if args.get("ttl_s") is not None else coordination.DEFAULT_TTL_S
        if action == "request":
            return coordination.request_lease(
                self._fleet, _text_field(args, "scope_key"), mode=args.get("mode", "advisory"),
                ttl_s=ttl, summary=summary,
            )
        if action == "grant":
            return coordination.grant_lease(
                self._fleet, _text_field(args, "scope_key"), _text_field(args, "holder"), ttl_s=ttl, summary=summary,
                assumed_epoch=args.get("assumed_epoch"),
            )
        if action == "renew":
            return coordination.renew_lease(
                self._fleet, _text_field(args, "scope_key"), ttl_s=ttl, summary=summary,
                assumed_epoch=args.get("assumed_epoch"),
            )
        if action == "release":
            return coordination.release_lease(self._fleet, _text_field(args, "scope_key"), summary=summary)
        if action == "handoff":
            artifact_dir = self.repo_root_work_handoff_dir()
            engine = coordination.HandoffEngine(
                self._fleet, str(self.workspace_root), allow_wip_commit=False, allow_push=False,
                artifact_dir=str(artifact_dir),
            )
            return engine.shadow_handoff(_text_field(args, "scope_key"))
        return {"status": "DENIED", "code": "DENIED_LEASE_ACTION_REQUIRED",
                "required_action": word('runtime.orchestration.supervision.required_action.action_request_grant_renew')}

    def _handle_fleet_dispatch(self, args: dict[str, Any]) -> dict[str, Any]:
        """The remote dispatch engine against the daemon-held handle: request | accept | start | complete |
    fail | cancel |
        apply | list a remote dispatch. apply reads the local approval request from
        the session records (kaizen.db), the laptop's approval gates the apply into its own worktree."""
        from ...fleet import dispatch_remote

        action = args.get("action")
        summary = args.get("summary")
        if action == "request":
            return dispatch_remote.request_dispatch(
                self._fleet, target_node=_text_field(args, "target_node"), task=_text_field(args, "task"),
                scope_key=_text_field(args, "scope_key"), required_leases=args.get("required_leases"), summary=summary,
            )
        if action == "accept":
            return dispatch_remote.accept_dispatch(self._fleet, _text_field(args, "dispatch_id"), summary=summary)
        if action == "start":
            return dispatch_remote.start_dispatch(self._fleet, _text_field(args, "dispatch_id"), summary=summary)
        if action == "complete":
            return dispatch_remote.complete_dispatch(
                self._fleet, _text_field(args, "dispatch_id"), artifact_name=args.get("artifact_name"),
                artifact_sha=args.get("artifact_sha"), branch=args.get("branch"), summary=summary,
            )
        if action == "fail":
            return dispatch_remote.fail_dispatch(
                self._fleet, _text_field(args, "dispatch_id"), args.get("reason") or "unspecified", summary=summary,
            )
        if action == "cancel":
            return dispatch_remote.cancel_dispatch(
                self._fleet, _text_field(args, "dispatch_id"), reason=args.get("reason"), summary=summary,
            )
        if action == "apply":
            from ...fleet.records import _local_approval_lookup

            return dispatch_remote.apply_dispatch(
                self._fleet, None, _text_field(args, "dispatch_id"), artifact_path=_text_field(args, "artifact_path"),
                approval_id=_text_field(args, "approval_id"), approvals_lookup=_local_approval_lookup,
                repo_root=str(self.workspace_root), summary=summary,
            )
        if action == "list":
            return dispatch_remote.list_dispatches(self._fleet)
        return {"status": "DENIED", "code": "DENIED_DISPATCH_ACTION_REQUIRED",
                "required_action": word('runtime.orchestration.supervision.required_action.action_request_accept_start')}

    def _handle_fleet_reconcile(self, args: dict[str, Any]) -> dict[str, Any]:
        """`manage fleet reconcile` against the daemon-held handle: reconcile | sweep | status. Routes the same
        wire args to the reconcile engine over the daemon-held store. A git_runner is built ONLY when the
        operator gave an explicit hub_remote; allow_publish stays False (owner-gated, no daemon path
        enables publication)."""
        from ...fleet import coordination, reconcile

        action = args.get("action") or "reconcile"
        if action == "status":
            return {"status": "OK", **reconcile.offline_status(self._fleet)}
        if action == "sweep":
            kwargs: dict[str, Any] = {}
            if args.get("stale_after_s") is not None:
                kwargs["stale_after_s"] = float(args["stale_after_s"])
            if args.get("skew_margin_s") is not None:
                kwargs["skew_margin_s"] = float(args["skew_margin_s"])
            return reconcile.sweep_stale_nodes(self._fleet, **kwargs)
        if action == "reconcile":
            hub_remote = args.get("hub_remote")
            git_runner = coordination._default_git_runner(str(self.workspace_root)) if hub_remote else None
            return reconcile.reconcile(self._fleet, git_runner, hub_remote=hub_remote, allow_publish=False)
        return {"status": "DENIED", "code": "DENIED_RECONCILE_ACTION_REQUIRED",
                "required_action": word('runtime.orchestration.supervision.required_action.action_reconcile_sweep_status')}

    # --- loopback control ops (steer/cancel/approve/attach) + dispatch executor -----------------

    def _my_node_id(self) -> str | None:
        """This daemon's fleet node id when distribution is on, else None (off-mode has no node)."""
        if self._fleet is None:
            return None
        return self._fleet.node_id

    def _handle_steer(self, args: dict[str, Any]) -> dict[str, Any]:
        """Record a steer instruction. session_id present ⇒ append a session-scoped
        user_instruction; agent_run_id present ⇒ log the relay for that run. An unknown session
        surfaces as its STRUCTURED denial."""
        instruction = args.get("instruction")
        session_id = args.get("session_id")
        agent_run_id = args.get("agent_run_id")
        if not instruction:
            return {"status": "DENIED", "code": "DENIED_STEER_INSTRUCTION_REQUIRED",
                    "required_action": word('runtime.orchestration.supervision.required_action.steer_needs_instruction')}
        if not (session_id or agent_run_id):
            return {"status": "DENIED", "code": "DENIED_STEER_TARGET_REQUIRED",
                    "required_action": word('runtime.orchestration.supervision.required_action.steer_needs_session_id')}
        recorded: dict[str, Any] = {"status": "OK", "steered": True}
        try:
            if session_id:
                from ...session_record_store.records_and_timeline import instruction_add

                ns = _Namespace(session_id=session_id, body=instruction,
                                summary=f"steer: {instruction[:80]}", payload_json=None,
                                payload_json_file=None)
                result = instruction_add(ns)
                recorded["instruction_id"] = result["id"]
                recorded["session_id"] = session_id
            if agent_run_id:
                # A live steer reaches the adapter through session/steer, and the durable
                # instruction is the session instruction row written above when a session id
                # was named.
                self.log(f"steer relayed for {agent_run_id}: {str(instruction)[:80]}")
                recorded["agent_run_id"] = agent_run_id
        except KaizenDenied as denied:
            # Unknown run/session (or a fenced-session refusal) surfaces truthfully as its structured
            # denial, the relay seam reaches the real handler and gets a real answer.
            return denial_payload(denied)
        except Exception as error:  # noqa: BLE001 (a steer error must not kill the accept loop)
            return {"status": "ERROR", "code": "ERROR_STEER", "message": shown_error(error)}
        return recorded

    def _handle_cancel(self, args: dict[str, Any]) -> dict[str, Any]:
        """Truthful-cancel a run (never pretend-resume). If this daemon owns a LIVE child for the
        run: kill_tree + a force-finalize (conclusion 'canceled', dangling spans closed as leak). Else
        if the run exists and is non-terminal: force-finalize truthfully. Reports what ACTUALLY happened
        (killed_child + finalized), never a fabricated resume."""
        agent_run_id = args.get("agent_run_id")
        if not agent_run_id:
            return {"status": "DENIED", "code": "DENIED_CANCEL_RUN_REQUIRED",
                    "required_action": word('runtime.orchestration.supervision.required_action.cancel_needs_agent_run')}
        # Liveness truth is this node's own registries; there is no durable
        # run ledger to reduce. Kill the owned child if one exists, finalize the live
        # driven session if one is registered, and report exactly what happened.
        killed_child = False
        child = self._children.get(agent_run_id)
        if child is not None:
            try:
                child.kill_tree()
                killed_child = True
            except Exception:  # noqa: BLE001 (a kill failure still finalizes truthfully)
                pass
            self._children.pop(agent_run_id, None)
            self._clear_ownership(agent_run_id)
        session = self._get_driven(str(agent_run_id))
        if session is None and not killed_child:
            return {"status": "DENIED", "code": "DENIED_AGENT_RUN_NOT_FOUND",
                    "agent_run_id": agent_run_id, "required_action": word('runtime.orchestration.supervision.required_action.such_live_run_node')}
        if session is not None:
            self._finalize_driven(str(agent_run_id), "canceled", {
                "status": "CANCELED", "error_code": "RUN_CANCELED", "fatal": True,
            }, termination_proven=True)
        return {"status": "OK", "agent_run_id": agent_run_id, "killed_child": killed_child,
                "finalized": session is not None, "conclusion": "canceled"}

    def _release_broker_waiter(self, session_id: str, agent_run_id: str,
                               correlation_id: str, decision: Any) -> bool:
        """Release the exact waiter; stash a rich approved decision for approve-before-park recovery, and discard a non-approved request's staged diff snapshot."""

        session = self._get_driven(agent_run_id)
        if session is None or session.session_id != session_id:
            return False
        approval_id = session.live_approval_id(correlation_id)
        released = session.resolve_waiter(correlation_id, decision)
        normalized = getattr(decision, "decision", decision)
        if not released and normalized == "approved":
            with self._approved_broker_payloads_lock:
                self._approved_broker_payloads[(agent_run_id, correlation_id)] = decision
        if normalized != "approved" and approval_id is not None:
            self._diff_snapshots.discard(approval_id)
        return released

    def _session_write_fence(self, session_id: str) -> tuple[str, str | None, int | None] | None:
        """Returns `(session_id, this-node, node_epoch)` write fence; None off-mode or when the session is unfenced (owning_node NULL)."""
        node_id = self._my_node_id()
        if node_id is None:
            return None
        from ... import db

        row = db.fetch_one(
            "SELECT owning_node, node_epoch FROM kaizen_agent_sessions WHERE id = ?",
            (session_id,),
        )
        if row is None or row[0] is None:
            return None
        return (session_id, node_id, int(row[1]) if row[1] is not None else None)

    def _ensure_diff_writer_claim(self, session: DrivenSession) -> dict[str, Any] | None:
        """Hold the workspace writer lease before approval-time target rehash."""

        token = session.writer_claim_token
        if token is not None:
            return self._writer_lease.verify(token, agent_run_id=session.agent_run_id)
        claim, denial = self._acquire_writer_claim(
            session.permission_mode, session_id=session.session_id, agent_run_id=session.agent_run_id,
        )
        if denial is not None:
            return denial
        if claim is None:
            return self._writer_lease.recovery_denial()
        session.set_writer_claim(claim.claim_id)
        child_denial = self._track_current_adapter_child(session)
        return child_denial

