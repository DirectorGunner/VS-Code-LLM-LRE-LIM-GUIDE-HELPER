"""SupervisorBootControlPart implementation fragment."""

from __future__ import annotations

from pathlib import Path
from typing import Any, TYPE_CHECKING

from kaizen_components.language_text import word
from ...paths import shown_error
from ..supervisor_core import (
    KaizenDenied,
    Mapping,
    _SHUTDOWN_LOCK_ACQUIRE_SECONDS,
    children,
    copy,
    dist_mode,
    hashlib,
    loopback,
    os,
    policy,
    session_receipts,
    subprocess,
    time,
)

if TYPE_CHECKING:
    from kaizen_components.orchestration.supervisor_shared import SupervisorShared
else:
    SupervisorShared = object


class SupervisorBootControlPart(SupervisorShared):
    def boot(self) -> dict[str, Any]:
        """Claim single-instance, run the orphan-sweep, start the loopback channel.
        Returns a summary (transport, swept runs) for status/tests."""
        try:
            self._claim_single_instance()
            return self._boot_claimed()
        except BaseException:
            self.shutdown()
            raise

    def _boot_claimed(self) -> dict[str, Any]:
        """Complete boot after the lifetime lock is held; every exception is cleaned by ``boot``."""

        core_started = self._stage_start("daemon-start", "core")
        try:
            swept = self.orphan_sweep()
            approvals_reconciled = self._reconcile_approval_orphans()
            writer_reconciled = self._writer_lease.reconcile_after_orphan_sweep(
                children.pid_alive,
                allow_clear=approvals_reconciled,
                blocked_reason="approval orphan reconciliation did not commit",
            )
            if not approvals_reconciled:
                self._writer_lease.require_recovery("approval orphan reconciliation did not commit")
                writer_reconciled = False
            # AFTER the writer reconcile, never before: a live orphaned child marks recovery, and
            # reconcile_after_orphan_sweep clears that mark on its own success.
            request_intents = self._reconcile_request_intents()
            if request_intents["live_children"]:
                writer_reconciled = False
            try:
                self._artifact_cache.cleanup(is_session_resumable=self._session_is_resumable)
            except Exception as error:  # noqa: BLE001 (retention cleanup never blocks daemon activation)
                self.log(f"artifact cleanup skipped at boot: {type(error).__name__}")
            # policy chokepoint: load protected paths + authority rules at daemon start (per contract).
            self.policy = policy.build_engine_from_db()
        except BaseException:
            self._stage_finish("daemon-start", "core", core_started, "ERROR_CORE_INITIALIZATION")
            raise
        core_code = "DENIED_WORKSPACE_RECOVERY_REQUIRED" if not writer_reconciled else "OK"
        self._stage_finish("daemon-start", "core", core_started, core_code)

        startup_catalog = self._hydrate_capabilities_from_snapshot()
        if startup_catalog is None:
            startup_catalog = self._build_startup_capabilities()
        with self._capabilities_lock:
            self._capabilities = startup_catalog
            self._capabilities_built_at = time.monotonic()
        loopback_started = self._stage_start("daemon-start", "loopback")
        try:
            self._start_loopback()
        except BaseException:
            self._stage_finish("daemon-start", "loopback", loopback_started, "ERROR_LOOPBACK_START")
            raise
        self._stage_finish("daemon-start", "loopback", loopback_started, "OK")
        # Cross-machine fleet/bootstrap work is intentionally AFTER local loopback acceptance. The fleet boot
        # holds the single fleet.db handle when distribution is on; the control service starts only with that handle.
        fleet_started = self._stage_start("daemon-start", "fleet")
        try:
            self._boot_fleet()
            control = self._start_control()
        except BaseException:
            self._stage_finish("daemon-start", "fleet", fleet_started, "ERROR_FLEET_START")
            raise
        fleet_code = control.get("refused") if isinstance(control, Mapping) else None
        if not fleet_code and self._dist_mode != "off" and self._fleet is None:
            fleet_code = "DENIED_FLEET_UNAVAILABLE"
        self._stage_finish("daemon-start", "fleet", fleet_started, fleet_code or "OK")
        completion_started = self._stage_start("daemon-start", "completion")
        self._booted = True
        self.log(f"booted nonce={self.nonce} transport={self._loopback.transport if self._loopback else None}")
        self._stage_finish("daemon-start", "completion", completion_started, "OK")
        return {
            "status": "OK",
            "booted": True,
            "nonce": self.nonce,
            "transport": self._loopback.transport if self._loopback else None,
            "swept": swept,
            "approvals_reconciled": approvals_reconciled,
            "writer_reconciled": writer_reconciled,
            "request_intents": request_intents,
            "policy_loaded": True,
            "policy": {
                "protected_paths": len(self.policy.protected_paths),
                "rules": len(self.policy.rules),
            },
            "dist_mode": self._dist_mode,
            "fleet": self._fleet is not None,
            "control": control,
        }

    @staticmethod
    def _session_is_resumable(session_id: str) -> bool:
        """A durable driven session remains resumable until that conversation record is removed."""

        from ... import db

        try:
            row = db.fetch_one(
                "SELECT 1 FROM kaizen_agent_sessions WHERE id = ? AND controller = 'kaizen_controlled'",
                (session_id,),
            )
        except Exception:  # noqa: BLE001 (cleanup treats an uncertain reference as resumable)
            return True
        return row is not None

    def _boot_fleet(self) -> None:
        """Construct the daemon-held fleet.db handle when distribution is on. Best-effort: a fleet
        open failure logs and degrades to no-fleet rather than blocking daemon boot (fleet.db is a
        disposable, re-bootstrappable cache)."""
        self._dist_mode = dist_mode()
        if self._dist_mode == "off":
            return
        try:
            from ...fleet import holder
            from ...fleet.store import FleetStore

            # fleet.db is machine-wide, so one daemon on the machine holds it: the claim is recorded beneath
            # the engine-wide runtime folder, and a second project's daemon finds it there and degrades.
            pid = os.getpid()
            holder.claim_holder(pid=pid, nonce=self.nonce, data_root=self.repo_root, runtime_dir=self.runtime_dir)
            try:
                self._fleet = FleetStore(
                    logger=self.log,
                    release_holder=lambda: holder.release_holder(pid=pid, nonce=self.nonce),
                )
            except BaseException:
                holder.release_holder(pid=pid, nonce=self.nonce)
                raise
            self.log(f"fleet.db opened (dist_mode={self._dist_mode} driver=sqlite3 hub={self._fleet.hub_attached})")
        except Exception as error:  # noqa: BLE001 (fleet is a disposable cache; never block boot)
            self._fleet = None
            self.log(f"fleet.db open failed (degrading to no-fleet): {shown_error(error)}")

    def _start_control(self) -> dict[str, Any]:
        """Start the HTTP control service, but ONLY when the fleet is up AND an operator set
        KAIZEN_CONTROL_BIND. A KaizenDenied from the bind guard (wildcard / off-tailnet) is LOUD but
        non-fatal: the daemon still boots with control degraded to off (the refusal is logged and
        carried in the boot payload). The relay is the in-process loopback HANDLER without a socket hop
        (the service lives IN this process). No signing identity; the tailnet is the boundary.

        Boot payload shape: {active: bool, address: "host:port"|None, refused: <code> (present only on a
        bind refusal)}."""
        from ...fleet import identity as fleet_identity
        from ...fleet import net as fleet_net
        from ...fleet.control_http import CONTROL_BIND_ENV, ControlService

        bind = os.environ.get(CONTROL_BIND_ENV)
        if self._fleet is None or not bind:
            return {"active": False, "address": None}
        try:
            identity = fleet_identity.load_or_mint_node_identity()
            service = ControlService(
                store=self._fleet,
                identity=identity,
                bind=bind,
                relay=self._control_relay,
                tailnet_probe=fleet_net.on_tailnet,
                logger=self.log,
            )
            started = service.start()
            self._control = service
            address = started.get("address")
            self.log(f"control http started at {address}")
            return {"active": True, "address": address}
        except KaizenDenied as denied:
            # A refused bind is loud (log + boot payload) but the daemon keeps booting with no control.
            self.log(f"control http refused ({denied.code}); degrading to no-control")
            self._control = None
            return {"active": False, "address": None, "refused": denied.code}
        except Exception as error:  # noqa: BLE001 (control is optional; never block daemon boot)
            self.log(f"control http failed to start (degrading to no-control): {shown_error(error)}")
            self._control = None
            return {"active": False, "address": None}

    def _control_relay(self, request: dict[str, Any]) -> dict[str, Any]:
        """The in-process relay the control service calls for live steer/cancel. It is the loopback
        HANDLER without a socket hop: the control service runs IN this daemon process, so a relayed op
        goes straight to :meth:`_handle_control`. The steer/cancel handlers are LIVE: a steer
        for a known session/run records it; an unknown target answers a truthful structured denial (e.g.
        DENIED_SESSION_NOT_FOUND / DENIED_AGENT_RUN_NOT_FOUND). The relay
        carries origin_node through in the args so a remote steer is attributable."""
        args = dict(request.get("args") or {})
        origin_node = request.get("origin_node")
        if origin_node and "origin_node" not in args:
            args["origin_node"] = origin_node
        return self._handle_control({"op": request["op"], "args": args})

    def orphan_sweep(self) -> dict[str, Any]:
        """Release the ownership claim of every run whose recorded pid+start-nonce is
        dead. pid+start-nonce (never pid alone): a reused pid on a different nonce is
        NOT the old owner (false-orphan guard). The sweep's truth is the ownership registry and
        live-process evidence alone; typed session state closes through
        `_close_session_record` on the adapter path."""
        registry = self._load_ownership()
        finalized: list[str] = []
        for agent_run_id, owner in list(registry.items()):
            owner_pid = int(owner.get("pid", 0))
            owner_nonce = str(owner.get("nonce", ""))
            # This process reclaiming its own prior registry (same nonce) never sweeps.
            owner_dead = owner_nonce != self.nonce and not children.pid_alive(owner_pid)
            if not owner_dead:
                continue
            finalized.append(agent_run_id)
            self._clear_ownership(agent_run_id)
            self.log(f"orphan-sweep released ownership of {agent_run_id}")
        return {"finalized": finalized, "scanned": len(registry)}

    def _reconcile_request_intents(self) -> dict[str, Any]:
        """Answer for every request intent a dead daemon left behind.

        An intent with no receipt means a provider child may have been opened for a request whose
        authoritative record never committed. Three things follow, in this order:

        * a child still alive under its recorded pid is NOT killed. A pid is not an identity across a
          restart, so terminating one would be a kill by coincidence, the fault this repository
          refuses everywhere it tracks a child (``orphan_reconcile.py:87-95`` takes the same line for
          the writer lease's own). It becomes a recovery requirement instead, which blocks every
          writer until an operator stops it, and the intent stays for the next boot to re-evaluate.
        * the orphaned vendor runtime directory is removed, which is the on-disk half of the reap the
          in-process teardown paths already perform through ``_cleanup_vendor_runtime``.
        * the replay is refused durably, by settling a terminal receipt that carries no identifiers.

        Reads before the table may exist. A warm database that predates this deploy has no intents to
        reconcile and no way to say so, and the honest answer is ``evaluated: False`` rather than a
        clean verdict over data that was never read. Nothing is denied either way.
        """

        try:
            orphans = session_receipts.orphaned_intents(self.nonce)
        except Exception as error:  # noqa: BLE001 (an unreadable intent plane never blocks boot)
            self.log(f"request intents not reconciled: {type(error).__name__}")
            return {"evaluated": False, "reconciled": [], "live_children": 0}
        reconciled: list[str] = []
        live_children = 0
        for intent in orphans:
            pid = intent.get("child_pid")
            if isinstance(pid, int) and not isinstance(pid, bool) and pid > 0 and children.pid_alive(pid):
                live_children += 1
                continue
            self._discard_vendor_runtime_key(intent.get("vendor_runtime_key"))
            try:
                session_receipts.reconcile_intent(intent)
            except Exception as error:  # noqa: BLE001 (an unreconciled intent retries next boot)
                self.log(f"request intent reconciliation failed: {type(error).__name__}")
                continue
            reconciled.append(str(intent["intent_id"]))
        if live_children:
            self._writer_lease.require_recovery(
                "a prior request intent's provider child is still alive; stop it before retrying"
            )
        if reconciled or live_children:
            self.log(
                f"request intents reconciled={len(reconciled)} live_children={live_children}"
            )
        return {"evaluated": True, "reconciled": reconciled, "live_children": live_children}

    # --- child spawning --------------------------------------------------

    def spawn_child(
        self,
        agent_run_id: str,
        cmd: list[str],
        *,
        cwd: str | None = None,
        env: dict[str, str] | None = None,
        stdout: Any = subprocess.PIPE,
        stderr: Any = subprocess.PIPE,
    ) -> children.OwnedChild:
        """Spawn an OWNED child bound to ``agent_run_id`` and record ownership so a crash
        makes the run sweepable. Env is composed unless a pre-composed env is given."""
        child = children.spawn_owned(cmd, cwd=cwd, env=env, stdout=stdout, stderr=stderr)
        self._children[agent_run_id] = child
        self._record_ownership(agent_run_id)
        return child

    # --- loopback control -------------------------------------------------

    @staticmethod
    def _named_integrity_failures(
        block: Mapping[str, Any], limit: int = 12,
    ) -> tuple[list[dict[str, Any]], int]:
        """Name each failing check in one domain block as ``{invariant, violations}``, worst first, bounded.

        Both families the block carries are named (declared invariants and orphaned references)
        because an orphan-only failure would otherwise close the scan without naming anything. Only the
        name and the count survive in the daemon status payload; the report's samples carry row content.
        Returns the bounded list plus the number of further failing checks it omits.
        """

        failures = [
            {"invariant": str(item.get("invariant")), "violations": int(item.get("violations") or 0)}
            for item in block.get("failures") or ()
        ]
        failures.sort(key=lambda item: (-item["violations"], item["invariant"]))
        return failures[:limit], max(len(failures) - limit, 0)

    @staticmethod
    def _unevaluated_integrity_recheck() -> dict[str, Any]:
        """Seed state of the integrity-recheck cache: nothing has been rechecked, and it says so.

        Every field an evaluated snapshot carries is present here too, so a status consumer never
        branches on absence. ``ok`` is None rather than False because no verdict was reached; a boolean
        here would be a claim about the data.
        """

        return {
            "mode": None,
            "checked_at": None,
            "evaluated": False,
            "evaluated_at": None,
            "ok": None,
            "code": "DENIED_INTEGRITY_NOT_RECHECKED",
            "domains": {},
            "funnel_lifecycle": None,
        }

    def _integrity_recheck_snapshot(self) -> dict[str, Any]:
        """A private copy of the cached recheck summary, taken under the cache lock.

        Copied because this is handed to a status caller: a consumer editing what it was given must
        not reach the cache. ``getattr`` because the status projection is reachable from partially
        constructed instances (``__new__``-built fixtures); production seeds both in ``__init__``.
        """

        lock = getattr(self, "_integrity_recheck_lock", None)
        if lock is None:
            return self._unevaluated_integrity_recheck()
        with lock:
            snapshot = getattr(self, "_integrity_recheck", None)
            if not isinstance(snapshot, Mapping):
                return self._unevaluated_integrity_recheck()
            # Copied inside the lock: the published snapshot is never edited, but holding the lock
            # keeps that a property of this method rather than of the writer's discipline alone.
            return copy.deepcopy(dict(snapshot))

    def _publish_integrity_evaluation(self, snapshot: dict[str, Any]) -> None:
        """Install one complete integrity evaluation as the snapshot every status read projects.

        ONE assignment of a snapshot that was already built, never a field-by-field edit of the live
        cache: a concurrent status reader observes the whole previous evaluation or the whole new one.
        ``getattr`` on the lock because boot is reachable from ``__new__``-built fixtures that seed no
        supervisor state; production seeds both in ``__init__``.
        """

        lock = getattr(self, "_integrity_recheck_lock", None)
        if lock is None:
            self._integrity_recheck = snapshot
            return
        with lock:
            self._integrity_recheck = snapshot

    def _integrity_recheck_summary(
        self, mode: str, report: Mapping[str, Any], checked_at: str,
    ) -> dict[str, Any]:
        """Project one scan result into the bounded snapshot every consumer surface reads.

        Names and counts only, through the fixed ``_named_integrity_failures`` bound: this reaches the
        daemon status payload, and a scanner ``sample`` carries row content. The full aggregate stays
        where it always was, in the integrity scan's own output.
        """

        domains: dict[str, Any] = {}
        for name, block in (report.get("domains") or {}).items():
            named, omitted = self._named_integrity_failures(block)
            summary = {
                "domain": str(block.get("domain") or name),
                # None, not False, for a domain nobody evaluated: no inferred verdict.
                "ready": block.get("ready"),
                "evaluated": bool(block.get("evaluated")),
                "evaluated_at": block.get("evaluated_at"),
                "checks": int(block.get("checks") or 0),
                "violations": int(block.get("violations") or 0),
                "retryable": bool(block.get("retryable")),
                "failures": named,
                "failures_truncated": bool(omitted),
            }
            # Only the derived-vector plane carries a state word, and it carries one in the report
            # too; mirroring the report's own shape adds no asymmetry a consumer does not already see.
            if "state" in block:
                summary["state"] = block["state"]
            domains[str(name)] = summary
        lifecycle = report.get("funnel_lifecycle")
        return {
            "mode": mode,
            "checked_at": checked_at,
            "evaluated": True,
            "evaluated_at": report.get("evaluated_at"),
            "ok": bool(report.get("ok")),
            "code": None,
            "domains": domains,
            "funnel_lifecycle": dict(lifecycle) if isinstance(lifecycle, Mapping) else None,
        }

    @staticmethod
    def _failed_integrity_recheck(
        mode: str, error: BaseException, checked_at: str,
    ) -> dict[str, Any]:
        """The snapshot a recheck that could not measure anything publishes.

        It carries NO domain block and no readiness: a failed recheck must replace
        stale readiness rather than retain a prior green state, so the honest replacement is an empty
        evaluation naming why, never the previous verdict left standing.
        """

        code = getattr(error, "code", None)
        return {
            "mode": mode,
            "checked_at": checked_at,
            "evaluated": False,
            "evaluated_at": None,
            "ok": None,
            "code": str(code) if isinstance(code, str) else "DENIED_INTEGRITY_RECHECK_FAILED",
            "domains": {},
            "funnel_lifecycle": None,
        }

    def _handle_integrity_recheck(self, args: Mapping[str, Any]) -> dict[str, Any]:
        """Rerun the read-only integrity scan in an explicitly named mode and replace the cache.

        The mode is never defaulted. ``integrity_scan`` itself defaults to ``operator-full``, which
        is allowed to reach the corpus shard; inheriting that default here would let a caller who
        named no mode start a funnel it never asked for. An absent or unrecognised mode is therefore
        refused BEFORE the scan runs, and a refusal leaves the cache untouched, nothing was
        measured, so there is nothing to replace.

        Every outcome that DID attempt a measurement replaces the cache, including a scan that
        raised (a failed recheck replaces stale readiness; it never retains a prior green
        state). Replacement is ONE assignment of a snapshot built complete, under the cache lock, so
        a concurrent status reader observes the whole previous recheck or the whole new one.

        Nothing is written. ``ensure_schema`` is a write GATE that raises rather than migrating
        (``schema_lifecycle.py:64``), and every leg of the scan runs through ``read_retry``.
        """

        from ... import db
        from ...database_lifecycle import integrity_report

        mode = args.get("mode")
        if not isinstance(mode, str) or mode not in integrity_report.SCAN_MODES:
            return {
                "status": "DENIED",
                "code": "DENIED_INTEGRITY_MODE_UNKNOWN",
                "op": "integrity/recheck",
                "supported_modes": list(integrity_report.SCAN_MODES),
                "required_action": (
                    word('runtime.orchestration.supervision.required_action.name_scan_mode_explicitly')
                ),
            }
        checked_at = db.now()
        try:
            report = db.integrity_scan(mode=mode)
        except Exception as error:  # noqa: BLE001 (an unreadable plane replaces readiness, never retains it)
            snapshot = self._failed_integrity_recheck(mode, error, checked_at)
            self.log(
                f"integrity recheck failed (mode={mode}): {type(error).__name__} "
                f"code={snapshot['code']}"
            )
        else:
            snapshot = self._integrity_recheck_summary(mode, report, checked_at)
        self._publish_integrity_evaluation(snapshot)
        return {"status": "OK", "op": "integrity/recheck", "integrity": copy.deepcopy(snapshot)}

    def _start_loopback(self) -> None:
        server = loopback.LoopbackServer(
            self.repo_root, self.runtime_dir, self.token, self._handle_control,
            keepalive_op=self._keepalive_op,
            keepalive_register=self._keepalive_register,
            keepalive_deregister=self._keepalive_deregister,
        )
        self._loopback = server
        try:
            server.start()
        except BaseException:
            self._loopback = None
            raise

    def _handle_control(self, request: dict[str, Any]) -> dict[str, Any]:
        # Count this request as in flight for the duration of the handler so the exit rule never tears the
        # engine down mid-op (CONTRACT: no exit while a control request is in flight). The keepalive op is
        # excluded: it deliberately parks and would otherwise pin the count open for the window's lifetime.
        if request.get("op") == self._keepalive_op:
            return self._handle_engine_keepalive(request.get("args") or {})
        lock = self._control_in_flight_guard()
        with lock:
            self._control_in_flight += 1
        try:
            from ..control_presentation import present_control

            return present_control(request, self._route_control)
        finally:
            with lock:
                self._control_in_flight -= 1

    _keepalive_op = "engine/keepalive"

    @staticmethod
    def _legacy_execution_stream_retired(op: str) -> dict[str, Any]:
        """Return one bounded denial for legacy generic events and raw payload I/O."""

        return KaizenDenied(
            "DENIED_LEGACY_EXECUTION_STREAM_RETIRED",
            {
                "operation": op,
                "message": (
                    word('runtime.orchestration.supervision.answer.legacy_generic_session_lifecycle')
                ),
                "required_action": (
                    word('runtime.orchestration.supervision.required_action.use_typed_session_turns')
                ),
            },
            exit_code=2,
        ).payload()

    def _route_control(self, request: dict[str, Any]) -> dict[str, Any]:
        op = request.get("op")
        if op == "status":
            args = request.get("args") or {}
            raw_since = args.get("since")
            since = raw_since if isinstance(raw_since, int) and not isinstance(raw_since, bool) and raw_since >= 0 else 0
            return self.status_payload(since)
        if op == "ping":
            return {"status": "OK", "pong": True, "nonce": self.nonce}
        if op == "shutdown":
            with self._shutdown_lock:
                self._stop.set()
                cleanup_proven = self._quiesce_for_shutdown()
                proof = self._shutdown_proof(cleanup_proven=cleanup_proven)
                if self._capabilities_refresh_lock.acquire(timeout=_SHUTDOWN_LOCK_ACQUIRE_SECONDS):
                    try:
                        if self._capabilities_refresh_event is not None:
                            self._capabilities_refresh_event.set()
                    finally:
                        self._capabilities_refresh_lock.release()
                if self._local_capabilities_refresh_lock.acquire(timeout=_SHUTDOWN_LOCK_ACQUIRE_SECONDS):
                    try:
                        if self._local_capabilities_refresh_event is not None:
                            self._local_capabilities_refresh_event.set()
                    finally:
                        self._local_capabilities_refresh_lock.release()
            return {"status": "OK", "shutting_down": True, **proof}
        if op in (
            "fleet/node-register", "fleet/heartbeat", "fleet/digest", "fleet/stats",
            "fleet/coordinator", "fleet/lease", "fleet/dispatch", "fleet/reconcile", "fleet/metrics",
            "fleet/hub",
        ):
            return self._handle_fleet(op, request.get("args") or {})
        # loopback control ops. Each is a thin
        # in-process handler; origin_node (when the control-http relay set it) is carried through.
        if op == "steer":
            return self._handle_steer(request.get("args") or {})
        if op == "cancel":
            return self._handle_cancel(request.get("args") or {})
        if op == "approve":
            return self._handle_approve(request.get("args") or {})
        if op == "attach":
            return self._handle_attach(request.get("args") or {})
        if op == "dispatch/poll":
            return self._handle_dispatch_poll(request.get("args") or {})
        if op == "orchestrate":
            return self._handle_orchestrate(request.get("args") or {})
        # Driven-session ops: the daemon DRIVES a local-LLM turn under the ledger and
        # streams events back. session/start gates the engine BEFORE any session/run write; the rest proxy
        # the live adapter / read the run's event stream.
        if op == "session/capabilities":
            return self._handle_session_capabilities(request.get("args") or {})
        if op == "session/start":
            return self._handle_session_start(request.get("args") or {})
        if op == "session/turn":
            return self._handle_session_turn(request.get("args") or {})
        if op == "session/close":
            # Verify gate: an EXTERNAL close of a governed, unverified conversation refuses;
            # internal continuation closes call _handle_session_close directly and stay ungated.
            from ..governed_mode import close_gate

            close_args = request.get("args") or {}
            session = self._get_driven(str(close_args.get("agent_run_id") or ""))
            gate = close_gate(str(session.session_id)) if session is not None else None
            if gate is not None:
                return {**gate, "agent_run_id": close_args.get("agent_run_id")}
            return self._handle_session_close(close_args)
        if op == "session/govern":
            return self._handle_session_govern(request.get("args") or {})
        if op == "session/rating":
            return self._handle_session_rating(request.get("args") or {})
        if op == "session/prune":
            return self._handle_session_prune(request.get("args") or {})
        if op == "session/list":
            return self._handle_session_list(request.get("args") or {})
        if op == "harness/status":
            return self._handle_harness_status(request.get("args") or {})
        if op == "session/timeline":
            return self._handle_session_timeline(request.get("args") or {})
        if op in (
            "session/events",
            "session/model-io",
            "session/provider-io",
        ):
            return self._legacy_execution_stream_retired(op)
        if op == "session/revise":
            return self._handle_session_revise(request.get("args") or {})
        if op == "session/audit-mode":
            return self._handle_session_audit_mode(request.get("args") or {})
        if op == "session/steer":
            return self._handle_session_steer(request.get("args") or {})
        if op == "session/interrupt":
            return self._handle_session_interrupt(request.get("args") or {})
        if op == "session/kill":
            return self._handle_session_kill(request.get("args") or {})
        if op == "workflow/list":
            return self._handle_workflow_list(request.get("args") or {})
        if op == "workflow/control":
            return self._handle_workflow_control(request.get("args") or {})
        if op == "workflow/revise":
            return self._handle_workflow_revise(request.get("args") or {})
        if op == "workflow/discover":
            return self._handle_workflow_discover(request.get("args") or {})
        # Read-only integrity recheck. The mode is explicit because it
        # decides whether the corpus shard is reached at all, and the bounded result atomically
        # replaces the cached summary the status payload projects.
        if op == "integrity/recheck":
            return self._handle_integrity_recheck(request.get("args") or {})
        return {"status": "DENIED", "code": "DENIED_UNKNOWN_OP",
                "op": op, "required_action": word('runtime.orchestration.supervision.required_action.use_status_ping_shutdown')}

    @staticmethod
    def _hash_file(path: Path) -> str:
        digest = hashlib.sha256()
        with path.open("rb") as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(chunk)
        return digest.hexdigest()

