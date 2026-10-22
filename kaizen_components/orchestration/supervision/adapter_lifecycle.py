"""SupervisorAdapterLifecyclePart implementation fragment."""

from __future__ import annotations

from typing import Any, Callable, TYPE_CHECKING
from pathlib import Path

from ..supervisor_core import (
    DRIVEN_APPROVAL_TIMEOUT_DEFAULT,
    KaizenDenied,
    _Namespace,
    children,
    normalize_engine,
    policy,
    secrets,
    shutil,
)

if TYPE_CHECKING:
    from kaizen_components.orchestration.session_drive_support import WriterClaimBinding
    from kaizen_components.orchestration.supervisor_shared import SupervisorShared
else:
    SupervisorShared = object


class SupervisorAdapterLifecyclePart(SupervisorShared):
    def _build_driven_adapter(self, agent_run_id: str, adapter_kwargs: dict[str, Any],
                              snapshot: Any = None,
                              recorder_override: Callable[[dict[str, Any]], None] | None = None,
                              writer_claim_binding: WriterClaimBinding | None = None) -> Any:
        """Build the driven adapter with the recorder bridged to the event funnel. DEFAULT (no factory): a
        real LocalLLMAdapter over default_chat_provider() (lazy real Ollama) carrying the exact five-tool
        provider-neutral ToolGateway. The gateway decides from the PER-SESSION ``snapshot``, uses
        the daemon approval broker and mutation guard bound before ``open``, and owns process descendants
        through the current writer-aware spawner. Explicit test factories keep their injected ToolSpec
        registries unchanged.

        A test seam factory (_adapter_factory, mirroring _dispatch_runner) receives (agent_run_id, recorder,
        kwargs) and returns an adapter over a scripted provider, the recorder MUST be the passed bridge so
        events still funnel to the recorder. The factory seam builds its OWN engine (snapshot is NOT threaded into
        it), so existing offline flows are unchanged."""
        from ..adapters import create_adapter

        engine_name = normalize_engine(str(adapter_kwargs.get("engine_name") or "local_llm"))
        recorder = recorder_override or self._make_recorder(agent_run_id)
        writer_lease = getattr(self, "_writer_lease", None)
        workspace_path_authority = getattr(writer_lease, "workspace_authority", None)
        vendor_runtime: Path | None = None
        if engine_name == "local_llm":
            constructor_kwargs = dict(adapter_kwargs)
            constructor_kwargs["workspace_root"] = self.workspace_root
            constructor_kwargs["data_root"] = self.repo_root
            constructor_kwargs["workspace_path_authority"] = workspace_path_authority
        else:
            # model/max_turns/tools are LocalLLM constructor concepts. Vendor model/effort belong to
            # open(profile, snapshot), never constructor kwargs where they can silently diverge.
            constructor_kwargs = {
                "engine_name": engine_name,
                "approval_timeout": adapter_kwargs.get("approval_timeout", DRIVEN_APPROVAL_TIMEOUT_DEFAULT),
            }
            transport_id = adapter_kwargs.get("transport_id")
            command = (
                self._codex_target_command(transport_id)
                if transport_id in ("codex-vscode", "codex-cli") else
                self._claude_target_command(transport_id)
                if transport_id in ("claude-vscode", "claude-cli") else None
            )
            if transport_id in ("codex-vscode", "codex-cli", "claude-vscode", "claude-cli"):
                expected_command_sha256 = adapter_kwargs.get("_command_sha256")
                if command is None:
                    raise RuntimeError("Selected provider transport is no longer available")
                if not isinstance(expected_command_sha256, str) or not secrets.compare_digest(
                    expected_command_sha256,
                    self._provider_target_command_sha256(command),
                ):
                    raise RuntimeError("Selected provider command changed after target validation")
                constructor_kwargs["cmd"] = command
            if engine_name == "claude":
                constructor_kwargs["transport_id"] = transport_id
            if writer_claim_binding is not None:
                constructor_kwargs["spawner"] = self._writer_spawner(writer_claim_binding)
            vendor_runtime, vendor_env = self._new_vendor_runtime(engine_name)
            constructor_kwargs["env"] = vendor_env
            constructor_kwargs["workspace_root"] = self.workspace_root
            constructor_kwargs["data_root"] = self.repo_root
            if engine_name == "codex":
                constructor_kwargs["codex_home"] = vendor_env["CODEX_HOME"]
        if self._adapter_factory is not None:
            try:
                adapter = self._adapter_factory(agent_run_id, recorder, constructor_kwargs)
            except Exception:
                if vendor_runtime is not None:
                    shutil.rmtree(vendor_runtime)
                raise
            if vendor_runtime is not None:
                setattr(adapter, "_kaizen_vendor_runtime", str(vendor_runtime))
            return adapter
        recovery_callback_factory = self._writer_apply_recovery_factory(writer_claim_binding) \
        if writer_claim_binding is not None else None
        if engine_name in ("codex", "claude"):
            try:
                if engine_name == "codex":
                    if not isinstance(snapshot, policy.PolicySnapshot):
                        raise ValueError("Codex adapter construction requires an immutable PolicySnapshot")
                    adapter = create_adapter(
                        "codex",
                        snapshot.build_engine(),
                        recorder=recorder,
                        logger=self.log,
                        **constructor_kwargs,
                    )
                else:
                    adapter = create_adapter(
                        "claude",
                        recorder=recorder,
                        logger=self.log,
                        **constructor_kwargs,
                    )
            except Exception:
                if vendor_runtime is not None:
                    shutil.rmtree(vendor_runtime)
                raise
            setattr(adapter, "_kaizen_vendor_runtime", str(vendor_runtime))
            return adapter
        if snapshot is not None:
            engine = policy.PolicyEngine.from_snapshot(snapshot)
        else:
            engine = self.policy or policy.build_engine_from_db()
        tool_spawner = self._writer_spawner(writer_claim_binding) \
            if writer_claim_binding is not None else children.spawn_owned
        from ...doctrine.machine_rule_runtime import machine_context_for_session

        constructor_kwargs["machine_rules_context"] = machine_context_for_session()
        return create_adapter(
            "local_llm",
            engine,
            recorder=recorder,
            logger=self.log,
            tool_spawner=tool_spawner,
            apply_recovery_callback_factory=recovery_callback_factory,
            **constructor_kwargs,
        )

    def _make_recorder(self, agent_run_id: str) -> Callable[[dict[str, Any]], None]:
        """The generic event funnel and raw provider capture are retired. The
        adapter's normalized events feed operator logging only; the durable record is
        the typed conversation plane written by the turn path itself."""

        def sink(event: dict[str, Any]) -> None:
            summary = str(event.get("summary", ""))
            kind = str(event.get("event_kind", ""))
            marker = str(event.get("marker", ""))
            if event.get("persistence_required") is True:
                # Critical apply evidence rides the typed plane; an adapter that still
                # marks funnel persistence gets a truthful operator log line.
                self.log(
                    f"adapter event ({agent_run_id}) {kind}/{marker}: {summary[:200]}"
                )
                return
            if summary:
                self.log(f"adapter event ({agent_run_id}) {kind}/{marker}: {summary[:200]}")

        return sink

    def _finalize_driven(self, agent_run_id: str, conclusion: str, result: dict[str, Any], *,
                         termination_proven: bool = False) -> None:
        """Write the conversation's sole finalization and clean up its live ownership.

        Normal turn completion never calls this method. It is reserved for explicit close, fatal adapter
        failure, kill, or shutdown and is idempotent-tolerant against races.
        """

        if not termination_proven:
            self._writer_lease.require_recovery("driven adapter termination could not be proven")
        session = self._get_driven(agent_run_id)
        self._diff_snapshots.discard_run(agent_run_id)
        with self._approved_broker_payloads_lock:
            self._approved_broker_payloads = {
                key: value for key, value in self._approved_broker_payloads.items()
                if key[0] != agent_run_id
            }
        if session is not None:
            session.mark_terminal()
        # The terminal turn step. This is reached on fatal/close/kill/shutdown finalization;
        # the conclusion (a bounded enum: success/failed/canceled) is the sanitized step code.
        # The durable terminal record is the typed session state written below.
        del result
        finalize_started = self._stage_start(f"turn:{agent_run_id}", "finalization")
        self._stage_finish(
            f"turn:{agent_run_id}", "finalization", finalize_started, str(conclusion).upper(),
        )
        session_id = session.session_id if session is not None else None
        self._close_session_record(session_id, conclusion)
        deregistered = self._deregister_driven(agent_run_id)
        if deregistered is not None:
            deregistered.deny_all_waiters()  # any still-parked ask fails closed on terminal
            approvals_reconciled = self._reconcile_approval_orphans()
            self._cleanup_vendor_runtime(deregistered.adapter)
            token = deregistered.writer_claim_token
            if token is not None and self._release_claim(
                token, termination_proven=termination_proven and approvals_reconciled,
            ):
                deregistered.clear_writer_claim(token)
        self._clear_ownership(agent_run_id)

    def _close_session_record(self, session_id: str | None, conclusion: str) -> None:
        """Close the session envelope through trusted daemon bookkeeping (no public schema mutation)."""

        if not session_id:
            return
        from ... import db

        state = {"success": "closed", "canceled": "canceled"}.get(conclusion, "failed")

        def op(conn: Any, _attempt: int) -> None:
            conn.execute(
                "UPDATE kaizen_agent_sessions SET state = ? WHERE id = ?",
                (state, session_id),
            )

        try:
            db.write_tx(op)
        except Exception as error:  # noqa: BLE001 (the finalization remains authoritative if the session cache update fails)
            self.log(f"driven session row close failed ({session_id}): {type(error).__name__}")

    def _deregister_driven(self, agent_run_id: str) -> Any:
        with self._driven_lock:
            return self._driven.pop(agent_run_id, None)
