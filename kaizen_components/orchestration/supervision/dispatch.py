"""SupervisorDispatchPart implementation fragment."""

from __future__ import annotations

from typing import Any, TYPE_CHECKING

from ...paths import shown_error
from ..control_presentation import denial_payload

from kaizen_components.language_text import word

from ..supervisor_core import (
    KaizenDenied,
    json,
)

if TYPE_CHECKING:
    from kaizen_components.orchestration.supervisor_shared import SupervisorShared
else:
    SupervisorShared = object


class SupervisorDispatchPart(SupervisorShared):
    def _handle_attach(self, args: dict[str, Any]) -> dict[str, Any]:
        """Cross-machine attach over loopback: take a session's ownership + bump its epoch, with
        new_owning_node = THIS daemon's node. A stale expected_node_epoch refuses DENIED_STALE_FENCE."""
        session_id = args.get("session_id")
        expected_owning_node = args.get("expected_owning_node")
        expected_node_epoch = args.get("expected_node_epoch")
        node_id = self._my_node_id()
        if node_id is None:
            return {"status": "DENIED", "code": "DENIED_FLEET_NOT_ACTIVE",
                    "required_action": word('daemon.request.attach_fleet', command=word('daemon.command.attach'))}
        if not (session_id and expected_owning_node is not None and expected_node_epoch is not None):
            return {"status": "DENIED", "code": "DENIED_ATTACH_FIELDS_REQUIRED",
                    "required_action": word('daemon.request.attach_fields', command=word('daemon.command.attach'))}
        try:
            from ...session_record_store.records_and_timeline import attach_session

            return attach_session(
                session_id, new_owning_node=node_id,
                expected_owning_node=expected_owning_node, expected_node_epoch=int(expected_node_epoch),
            )
        except KaizenDenied as denied:
            return denial_payload(denied)
        except Exception as error:  # noqa: BLE001 (an attach error must not kill the accept loop)
            return {"status": "ERROR", "code": "ERROR_ATTACH", "message": shown_error(error)}

    def _handle_dispatch_poll(self, args: dict[str, Any]) -> dict[str, Any]:
        """One executor cycle: accept/start/run/complete self-targeted requested dispatches (bounded).
        Returns {executed: [...], skipped: n}. No fleet ⇒ DENIED_FLEET_NOT_ACTIVE."""
        if self._fleet is None:
            return {"status": "DENIED", "code": "DENIED_FLEET_NOT_ACTIVE",
                    "required_action": word('daemon.request.fleet_unavailable')}
        limit = int(args["max"]) if args.get("max") is not None else 1
        return self._poll_dispatches(max_per_poll=limit)

    def _handle_orchestrate(self, args: dict[str, Any]) -> dict[str, Any]:
        """The headless start-work verb: a convenience = a remote dispatch request to SELF (this
        node, which must hold the granted lease on scope) + an immediate dispatch/poll cycle. Returns
        {request, poll}. No fleet ⇒ DENIED_FLEET_NOT_ACTIVE; the request refuses DENIED_DISPATCH_UNLEASED
        when this node does not hold the lease (surfaced structured)."""
        if self._fleet is None:
            return {"status": "DENIED", "code": "DENIED_FLEET_NOT_ACTIVE",
                    "required_action": word('daemon.request.fleet_unavailable')}
        scope_key = args.get("scope")
        task = args.get("task")
        if not (scope_key and task):
            return {"status": "DENIED", "code": "DENIED_ORCHESTRATE_FIELDS_REQUIRED",
                    "required_action": word('daemon.request.orchestrate_fields', command=word('daemon.command.orchestrate'), scope=word('daemon.flag.scope'), task=word('daemon.flag.task'))}
        from ...fleet import dispatch_remote

        try:
            request = dispatch_remote.request_dispatch(
                self._fleet, target_node=self._fleet.node_id, task=task, scope_key=scope_key,
                summary=f"Orchestrate (self-dispatch) {task}.",
            )
        except KaizenDenied as denied:
            return denial_payload(denied)
        poll = self._poll_dispatches(max_per_poll=1)
        return {"status": "OK", "request": request, "poll": poll}

    def _poll_dispatches(self, *, max_per_poll: int = 1) -> dict[str, Any]:
        """The dispatch executor, loopback/CLI-driven, NO background thread (deterministic).

        Read a FRESH reduce_dispatches; for each dispatch whose target is THIS node in state 'requested'
        (bounded by max_per_poll): accept -> start -> run the injected ``self._dispatch_runner(task,
        workdir)`` in a scratch worktree dir under RUNTIME_DIR/dispatch-work/<id> -> write the returned
        patch bytes to RUNTIME_DIR/dispatch-artifacts/<id>.patch -> complete_dispatch with basename +
        sha256. DEFAULT runner is None ⇒ skip execution and fail_dispatch('no runner configured')
        TRUTHFULLY (a real deployment wires an adapter; tests inject a runner). A runner EXCEPTION ⇒
        fail_dispatch(reason class) truthfully. Returns {status, executed: [...], skipped: n}."""
        from ...fleet import dispatch_remote

        node_id = self._fleet.node_id
        reduced = dispatch_remote.current_dispatches(self._fleet)
        pending = sorted(
            (d for d in reduced.values()
             if d.get("target_node") == node_id and d.get("state") == "requested"),
            key=lambda d: (str(d.get("created_at") or ""), str(d.get("dispatch_id") or "")),
        )
        executed: list[dict[str, Any]] = []
        skipped = 0
        for entry in pending[: max(0, max_per_poll)]:
            dispatch_id = entry["dispatch_id"]
            try:
                executed.append(self._execute_one_dispatch(dispatch_id, entry))
            except KaizenDenied as denied:
                # A transition refusal (e.g. a race stole the dispatch) is recorded and skipped, not fatal.
                self.log(f"dispatch {dispatch_id} skipped: {denied.code}")
                skipped += 1
        return {"status": "OK", "executed": executed, "skipped": skipped, "pending": len(pending)}

    def _execute_one_dispatch(self, dispatch_id: str, entry: dict[str, Any]) -> dict[str, Any]:
        """Accept -> start -> run -> complete/fail ONE dispatch. Truthful: a missing runner or a runner
        exception fails the dispatch with a real reason (never a fabricated completion)."""
        from ...fleet import dispatch_remote

        dispatch_remote.accept_dispatch(self._fleet, dispatch_id)
        dispatch_remote.start_dispatch(self._fleet, dispatch_id)
        row_payload = self._dispatch_row_task(dispatch_id)
        task = row_payload.get("task", "")
        if self._dispatch_runner is None:
            # TRUTHFUL: no runner wired (the default). A real deployment injects an adapter runner.
            dispatch_remote.fail_dispatch(self._fleet, dispatch_id, "no runner configured")
            return {"dispatch_id": dispatch_id, "state": "failed", "reason": word('runtime.orchestration.supervision.answer.runner_configured')}
        workdir = self.runtime_dir / "dispatch-work" / dispatch_id
        workdir.mkdir(parents=True, exist_ok=True)
        try:
            produced = self._dispatch_runner(task, str(workdir))
        except Exception as error:  # noqa: BLE001 (a runner failure fails the dispatch truthfully)
            self.log(f"dispatch {dispatch_id} runner error: {shown_error(error)}")
            dispatch_remote.fail_dispatch(self._fleet, dispatch_id, f"runner error: {type(error).__name__}")
            return {"dispatch_id": dispatch_id, "state": "failed", "reason": word('runtime.orchestration.supervision.answer.runner_error', name=type(error).__name__)}
        artifact_text = (produced or {}).get("artifact_text", "") if isinstance(produced, dict) else ""
        branch = (produced or {}).get("branch") if isinstance(produced, dict) else None
        artifacts_dir = self.runtime_dir / "dispatch-artifacts"
        artifacts_dir.mkdir(parents=True, exist_ok=True)
        artifact_path = artifacts_dir / f"{dispatch_id}.patch"
        artifact_path.write_bytes(artifact_text.encode("utf-8"))
        sha = dispatch_remote.sha256_text(artifact_text)
        dispatch_remote.complete_dispatch(
            self._fleet, dispatch_id, artifact_name=artifact_path.name, artifact_sha=sha, branch=branch,
        )
        return {"dispatch_id": dispatch_id, "state": "completed", "artifact": artifact_path.name,
                "sha": sha, "artifact_path": str(artifact_path)}

    def _dispatch_row_task(self, dispatch_id: str) -> dict[str, Any]:
        """Parse the dispatch row's `payload_json` to a dict; `{}` on missing/invalid JSON."""
        rows = self._fleet._read_all("SELECT payload_json FROM remote_dispatches WHERE id = ?", (dispatch_id,))
        if not rows or not rows[0][0]:
            return {}
        try:
            payload = json.loads(rows[0][0])
        except (ValueError, TypeError):
            return {}
        return payload if isinstance(payload, dict) else {}

    # --- session/capabilities (per-engine capability discovery) ---------------------------------

