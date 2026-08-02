"""SupervisorBootControlPart implementation fragment."""

from __future__ import annotations

from . import readiness
from ..supervisor_core import (
    KaizenDenied,
    Mapping,
    SNAPSHOT_EVERY,
    _Namespace,
    _SHUTDOWN_LOCK_ACQUIRE_SECONDS,
    agent_runs,
    children,
    copy,
    dist_mode,
    hashlib,
    json,
    loopback,
    os,
    policy,
    recover_stranded_model_io,
    session_receipts,
    subprocess,
    time,
)


class SupervisorBootControlPart:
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
            except Exception as error:  # noqa: BLE001 -- retention cleanup never blocks daemon activation
                self.log(f"artifact cleanup skipped at boot: {type(error).__name__}")
            # M3 policy chokepoint: load protected paths + authority rules at daemon start (per contract).
            self.policy = policy.build_engine_from_db()
            self._initialize_model_io()
        except BaseException:
            self._stage_finish("daemon-start", "core", core_started, "ERROR_CORE_INITIALIZATION")
            raise
        core_code = "DENIED_WORKSPACE_RECOVERY_REQUIRED" if not writer_reconciled else (
            "OK" if readiness.domain_ready(self, "model_provider_writes")
            else self._model_io_status.get("code")
        )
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
        # Cross-machine fleet/bootstrap work is intentionally AFTER local loopback acceptance. M9 holds
        # the single fleet.db handle when distribution is on; M11 control starts only with that handle.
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
            "model_io": dict(self._model_io_status),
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
        """A durable driven C1 remains resumable until that conversation record is removed."""

        from ... import db

        try:
            row = db.fetch_one(
                "SELECT 1 FROM agent_sessions WHERE id = ? AND controller = 'kaizen' AND is_test = 0",
                (session_id,),
            )
        except Exception:  # noqa: BLE001 -- cleanup treats an uncertain reference as resumable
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
            from ...fleet.store import FleetStore

            self._fleet = FleetStore(logger=self.log)
            self.log(f"fleet.db opened (dist_mode={self._dist_mode} driver=sqlite3 hub={self._fleet.hub_attached})")
        except Exception as error:  # noqa: BLE001 -- fleet is a disposable cache; never block boot
            self._fleet = None
            self.log(f"fleet.db open failed (degrading to no-fleet): {error}")

    def _start_control(self) -> dict[str, Any]:
        """Start the HTTP control service, but ONLY when the fleet is up AND an operator set
        KAIZEN_CONTROL_BIND. A KaizenDenied from the bind guard (wildcard / off-tailnet) is LOUD but
        non-fatal: the daemon still boots with control degraded to off (the refusal is logged and
        carried in the boot payload). The relay is the in-process loopback HANDLER without a socket hop
        (the service lives IN this process). CP-4: no signing identity — the tailnet is the boundary.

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
        except Exception as error:  # noqa: BLE001 -- control is optional; never block daemon boot
            self.log(f"control http failed to start (degrading to no-control): {error}")
            self._control = None
            return {"active": False, "address": None}

    def _control_relay(self, request: dict[str, Any]) -> dict[str, Any]:
        """The in-process relay the control service calls for live steer/cancel. It is the loopback
        HANDLER without a socket hop: the control service runs IN this daemon process, so a relayed op
        goes straight to :meth:`_handle_control`. As of M14 the steer/cancel handlers are LIVE: a steer
        for a known session/run records it; an unknown target answers a truthful structured denial (e.g.
        DENIED_SESSION_NOT_FOUND / DENIED_AGENT_RUN_NOT_FOUND), no longer DENIED_UNKNOWN_OP. The relay
        carries origin_node through in the args so a remote steer is attributable."""
        args = dict(request.get("args") or {})
        origin_node = request.get("origin_node")
        if origin_node and "origin_node" not in args:
            args["origin_node"] = origin_node
        return self._handle_control({"op": request["op"], "args": args})

    def orphan_sweep(self) -> dict[str, Any]:
        """Force-finalize every non-terminal run this workspace owns whose recorded
        pid+start-nonce is dead. pid+start-nonce (never pid alone): a reused pid on a
        different nonce is NOT the old owner (ledger #10, false-orphan guard)."""
        registry = self._load_ownership()
        finalized: list[str] = []
        for agent_run_id, owner in list(registry.items()):
            owner_pid = int(owner.get("pid", 0))
            owner_nonce = str(owner.get("nonce", ""))
            # This process reclaiming its own prior registry (same nonce) never sweeps.
            owner_dead = owner_nonce != self.nonce and not children.pid_alive(owner_pid)
            if not owner_dead:
                continue
            state = self._safe_reduce(agent_run_id)
            if state is None:
                # Run vanished (purged) -> drop the stale ownership entry.
                self._clear_ownership(agent_run_id)
                continue
            if state["terminal"]:
                self._clear_ownership(agent_run_id)
                continue
            self._force_finalize(agent_run_id, state)
            finalized.append(agent_run_id)
            self._clear_ownership(agent_run_id)
        return {"finalized": finalized, "scanned": len(registry)}

    def _reconcile_request_intents(self) -> dict[str, Any]:
        """Answer for every ARC-068 request intent a dead daemon left behind.

        An intent with no receipt means a provider child may have been opened for a request whose
        authoritative record never committed. Three things follow, in this order:

        * a child still alive under its recorded pid is NOT killed. A pid is not an identity across a
          restart, so terminating one would be a kill by coincidence -- the fault this repository
          refuses everywhere it tracks a child (``orphan_reconcile.py:87-95`` takes the same line for
          the writer lease's own). It becomes a recovery requirement instead, which blocks every
          writer until an operator stops it, and the intent stays for the next boot to re-evaluate.
        * the orphaned vendor runtime directory is removed, which is the on-disk half of the reap the
          in-process teardown paths already perform through ``_cleanup_vendor_runtime``.
        * the replay is refused durably, by settling a terminal receipt that carries no identifiers.

        Reads before the table may exist. A warm database that predates this deploy has no intents to
        reconcile and no way to say so, and the honest answer is ``evaluated: False`` rather than a
        clean verdict over data that was never read (ARC-063). Nothing is denied either way.
        """

        try:
            orphans = session_receipts.orphaned_intents(self.nonce)
        except Exception as error:  # noqa: BLE001 -- an unreadable intent plane never blocks boot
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
            except Exception as error:  # noqa: BLE001 -- an unreconciled intent retries next boot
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

    def _safe_reduce(self, agent_run_id: str) -> dict[str, Any] | None:
        try:
            ns = _Namespace(agent_run_id=agent_run_id)
            result = agent_runs.agent_run_inspect(ns)
            return result["state"]
        except Exception:  # noqa: BLE001 -- a missing/purged run reduces to None (drop it)
            return None

    def _force_finalize(self, agent_run_id: str, state: dict[str, Any]) -> None:
        """T8 canceled over the run's immutable history. The finalize escape hatch closes
        every dangling span (open children/approvals) as a recorded leak -- truthful, never
        a silent success."""
        dangling = len(state["open_children"]) + len(state["unresolved_approvals"])
        # This EXACT summary is the resume-eligibility marker (_resume_driven_conversation): only a
        # daemon-death orphan may continue as a new linked leg; other finalizations stay terminal.
        summary = self._ORPHAN_FINALIZE_SUMMARY
        body = f"closed {dangling} dangling span(s) over immutable history" if dangling else ""
        ns = _Namespace(
            agent_run_id=agent_run_id,
            conclusion="canceled",
            finalization_code="ORPHAN_SWEEP_FINALIZED",
            summary=summary,
            body=body,
        )
        agent_runs.agent_run_finalize(ns)
        self.log(f"orphan-sweep finalized {agent_run_id} (dangling={dangling})")

    # --- child spawning + event funnel ------------------------------------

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
        makes the run sweepable. Env is composed (§A.3) unless a pre-composed env is given."""
        child = children.spawn_owned(cmd, cwd=cwd, env=env, stdout=stdout, stderr=stderr)
        self._children[agent_run_id] = child
        self._record_ownership(agent_run_id)
        return child

    def funnel_event(
        self,
        agent_run_id: str,
        event_kind: str,
        marker: str,
        *,
        summary: str,
        correlation_id: str | None = None,
        code: str | None = None,
        source_event_id: str | None = None,
        body: str = "",
    ) -> dict[str, Any]:
        """Append one normalized lifecycle event via T6 CONNECT-PER-CALL. Never holds a
        kaizen.db handle. Emits a reducer snapshot to the log every SNAPSHOT_EVERY events."""
        payload = {"event_kind": event_kind, "marker": marker}
        if correlation_id:
            payload["correlation_id"] = correlation_id
        if code:
            payload["code"] = code
        if source_event_id:
            payload["source_event_id"] = source_event_id
        ns = _Namespace(
            agent_run_id=agent_run_id,
            payload_json=json.dumps(payload),
            summary=summary,
            body=body,
        )
        result = agent_runs.agent_event_add(ns)
        with self._event_counts_lock:
            count = self._event_counts.get(agent_run_id, 0) + 1
            self._event_counts[agent_run_id] = count
        if count % SNAPSHOT_EVERY == 0:
            self._snapshot(agent_run_id, count)
        return result

    def _snapshot(self, agent_run_id: str, count: int) -> None:
        state = self._safe_reduce(agent_run_id)
        if state is not None:
            self.log(
                f"snapshot {agent_run_id} @ {count} events: "
                f"open_children={len(state['open_children'])} "
                f"open_turns={len(state['open_turns'])} terminal={state['terminal']}"
            )

    # --- loopback control -------------------------------------------------

    @staticmethod
    def _named_integrity_failures(
        block: Mapping[str, Any], limit: int = 12,
    ) -> tuple[list[dict[str, Any]], int]:
        """Name each failing check in one domain block as ``{invariant, violations}``, worst first, bounded.

        Both families the block carries are named -- declared invariants and orphaned references --
        because an orphan-only failure would otherwise close the gate without naming anything. Only the
        name and the count survive: this reaches the boot report and the daemon status payload, and the
        report's samples carry row content. Returns the bounded list plus the number of further failing
        checks it omits.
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
        branches on absence -- the rule ``_model_io_status`` already follows. ``ok`` is None rather
        than False because no verdict was reached; a boolean here would be a claim about the data.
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

        Names and counts only, through the same ``_named_integrity_failures`` bound the boot gate
        uses: this reaches the daemon status payload, and a scanner ``sample`` carries row content.
        The full aggregate stays where it always was -- in K1's own output.
        """

        domains: dict[str, Any] = {}
        for name, block in (report.get("domains") or {}).items():
            named, omitted = self._named_integrity_failures(block)
            summary = {
                "domain": str(block.get("domain") or name),
                # None, not False, for a domain nobody evaluated (ARC-063): no inferred verdict.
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

        It carries NO domain block and no readiness: CODEX I-05 requires a failed recheck to replace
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
        refused BEFORE the scan runs, and a refusal leaves the cache untouched -- nothing was
        measured, so there is nothing to replace.

        Every outcome that DID attempt a measurement replaces the cache, including a scan that
        raised (CODEX I-05: a failed recheck replaces stale readiness; it never retains a prior green
        state). Replacement is ONE assignment of a snapshot built complete, under the cache lock, so
        a concurrent status reader observes the whole previous recheck or the whole new one.

        Nothing is written. ``ensure_schema`` is a write GATE that raises rather than migrating
        (``schema_lifecycle.py:418``), and every leg of the scan runs through ``read_retry``.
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
                    "name the scan mode explicitly: startup-safe leaves the corpus shard alone, "
                    "operator-full reaches it; the mode is never defaulted"
                ),
            }
        checked_at = db.now()
        try:
            report = db.integrity_scan(mode=mode)
        except Exception as error:  # noqa: BLE001 -- an unreadable plane replaces readiness, never retains it
            snapshot = self._failed_integrity_recheck(mode, error, checked_at)
            self.log(
                f"integrity recheck failed (mode={mode}): {type(error).__name__} "
                f"code={snapshot['code']}"
            )
        else:
            snapshot = self._integrity_recheck_summary(mode, report, checked_at)
        self._publish_integrity_evaluation(snapshot)
        return {"status": "OK", "op": "integrity/recheck", "integrity": copy.deepcopy(snapshot)}

    def _initialize_model_io(self) -> None:
        """Verify the exact D15 store and mark stranded outbound rows uncertain before provider use.

        Gates on the ``model_provider_writes`` domain alone, never the whole-database aggregate: a
        rebuildable vector-plane defect (ARC-051) or a stale child-leak in the run graph says nothing
        about whether an exchange row can be written, and darkening providers on either is a false
        denial. The scan is asked for in ``startup-safe`` mode so boot cannot start a corpus funnel.

        The whole report is then published as the daemon's cached integrity evaluation, because this
        is the only integrity scan a daemon performs unasked and every other domain it computed --
        record reads, inventory, and the derived vector plane it deliberately did NOT read -- is what
        the status surface, Fleet, and the Bell render (ARC-066). Publishing here rather than
        rescanning at read time is what keeps those surfaces on one source and keeps a status read
        clear of the corpus funnel (ARC-063).
        """

        from ... import db
        from ...database_lifecycle import integrity_report

        # The plane this gate speaks for, read from the report's own gate registry rather than restated as a
        # third copy of the domain name. Bound BEFORE the scan because both denial envelopes and the log name
        # it on the failure branch too, where the scan may have unwound before any block existed to read it
        # from (CLAUDE F-02: the gate says WHICH plane is dark, not only that something is).
        domain = integrity_report.GATED_OPERATIONS["supervisor.model_io_boot_gate"]
        # Named before the raise: the scan result is the only place the failing check names exist, and the
        # handler cannot re-read it once the exception has unwound past this assignment.
        named_failures: list[dict[str, Any]] = []
        omitted_failures = 0
        checked_at = db.now()
        published = False
        try:
            db.ensure_schema()
            integrity = db.integrity_scan(mode="startup-safe")
            self._publish_integrity_evaluation(
                self._integrity_recheck_summary("startup-safe", integrity, checked_at)
            )
            published = True
            # Raises when the report carries no such block: a gate that cannot find its evidence
            # darkens rather than reading absence as readiness.
            gate = db.integrity_domain(integrity, "supervisor.model_io_boot_gate")
            if not (gate.get("evaluated") and gate.get("ready")):
                named_failures, omitted_failures = self._named_integrity_failures(gate)
                raise RuntimeError("model/provider write integrity failed")
            run_ids = [
                str(row[0])
                for row in db.fetch_all(
                    "SELECT DISTINCT agent_run_id FROM model_io_entries "
                    "WHERE direction = 'outbound' AND delivery_state IN ('prepared','accepted') "
                    "AND EXISTS (SELECT 1 FROM agent_runs r "
                    "WHERE r.id = model_io_entries.agent_run_id AND r.is_test = 0) "
                    "ORDER BY agent_run_id"
                )
            ]
            recovered = recover_stranded_model_io(
                self._model_io_store,
                run_ids=run_ids,
                recovery_source_id=f"daemon-restart:{self.nonce}",
                logger=self.log,
            )
            # ONE assignment of the block the gate was decided on, AFTER the stranded-row recovery
            # that goes with opening it: every provider-write consumer reads this domain and nothing
            # else, so a gate opened before recovery would advertise a store still holding rows in
            # an uncertain delivery state.
            self._gate_domains = {domain: dict(gate)}
            self._model_io_status = {
                "ready": True, "domain": domain, "recovered": recovered, "invariants": [],
            }
        except Exception as error:  # noqa: BLE001 -- daemon remains available while providers fail closed
            # A scan that never produced a report leaves no verdict to publish, so the surfaces are
            # told the evaluation failed rather than left on a seed that reads as "not asked yet".
            # A gate failure AFTER a successful scan keeps that scan's verdicts: they were measured.
            if not published:
                self._publish_integrity_evaluation(
                    self._failed_integrity_recheck("startup-safe", error, checked_at)
                )
            # No gate is open, and no verdict is invented for one: the failure may have unwound
            # before any block existed, and a fabricated not-ready block would claim a measurement
            # nobody made (ARC-063). The measured evidence, where there was any, is in the published
            # evaluation above and in the named invariants below.
            self._gate_domains = {}
            code = getattr(error, "code", None)
            self._model_io_status = {
                "ready": False,
                "domain": domain,
                "code": str(code) if isinstance(code, str) else "DENIED_MODEL_IO_INTEGRITY",
                "invariants": named_failures,
            }
            if omitted_failures:
                self._model_io_status["invariants_truncated"] = True
            summary = "; ".join(
                f"{item['invariant']}={item['violations']}" for item in named_failures
            ) or "none"
            if omitted_failures:
                summary = f"{summary} (+{omitted_failures} more)"
            self.log(
                f"model-I/O provider gate unavailable: {type(error).__name__} "
                f"domain={domain} code={self._model_io_status['code']} invariants={summary}"
            )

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
            return self._route_control(request)
        finally:
            with lock:
                self._control_in_flight -= 1

    _keepalive_op = "engine/keepalive"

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
        # M14 loopback control ops (§B.5 / plan §D control verbs -- the F4 prerequisite). Each is a thin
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
        # H0 driven-session ops (§app-server): the daemon DRIVES a local-LLM turn under the ledger and
        # streams T6 events back. session/start gates the engine BEFORE any C1/T5 write; the rest proxy
        # the live adapter / read the run's event stream.
        if op == "session/capabilities":
            return self._handle_session_capabilities(request.get("args") or {})
        if op == "session/policy-check":
            return self._handle_session_policy_check(request.get("args") or {})
        if op == "session/policy-attest":
            return self._handle_session_policy_attest(request.get("args") or {})
        if op == "session/start":
            return self._handle_session_start(request.get("args") or {})
        if op == "session/turn":
            return self._handle_session_turn(request.get("args") or {})
        if op == "session/close":
            # D-v7-04 Verify gate: an EXTERNAL close of a governed, unverified conversation refuses;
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
        if op == "session/digest":
            return self._handle_session_digest(request.get("args") or {})
        if op == "session/timeline":
            return self._handle_session_timeline(request.get("args") or {})
        if op == "session/events":
            return self._handle_session_events(request.get("args") or {})
        if op == "session/model-io":
            return self._handle_session_model_io(request.get("args") or {})
        if op == "session/provider-io":
            return self._handle_session_provider_io(request.get("args") or {})
        if op == "capture/record":
            return self._handle_capture_record(request.get("args") or {})
        if op == "capture/record-pair":
            return self._handle_capture_record_pair(request.get("args") or {})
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
        # M-CLAUDE (M5b) hooked-governor ops. install/verify/remove manage the workspace-local
        # .claude/settings.local.json hooks block; decide routes a live hook payload through the policy
        # engine (the shim's loopback call). These are daemon control ops, excluded from op-coverage.
        if op in ("hooks/install", "hooks/verify", "hooks/remove", "hooks/decide", "hooks/record"):
            return self._handle_hooks(op, request.get("args") or {})
        # Read-only integrity recheck (CLAUDE F-08 tail, CODEX I-05). The mode is explicit because it
        # decides whether the corpus shard is reached at all, and the bounded result atomically
        # replaces the cached summary the status payload projects.
        if op == "integrity/recheck":
            return self._handle_integrity_recheck(request.get("args") or {})
        return {"status": "DENIED", "code": "DENIED_UNKNOWN_OP",
                "op": op, "required_action": "use status|ping|shutdown|engine/keepalive|fleet/*|steer|cancel|approve|attach|dispatch/poll|orchestrate|session/*|capture/record|capture/record-pair|workflow/*|hooks/*|integrity/recheck"}

    @staticmethod
    def _hash_file(path: Path) -> str:
        digest = hashlib.sha256()
        with path.open("rb") as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(chunk)
        return digest.hexdigest()

