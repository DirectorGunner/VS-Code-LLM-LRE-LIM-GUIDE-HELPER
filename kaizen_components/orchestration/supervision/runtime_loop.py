"""SupervisorRuntimeLoopPart implementation fragment."""

from __future__ import annotations

from ..supervisor_core import (
    Any,
    EngineExitPolicy,
    OWNER_EXTENSION_SILENT,
    OWNER_VISIBLE_TERMINAL,
    _BACKOFF_BASE,
    _BACKOFF_MAX,
    _CONTROL_IN_FLIGHT_INIT_LOCK,
    _HEARTBEAT_SECONDS,
    _SHUTDOWN_HARD_EXIT_SECONDS,
    _SHUTDOWN_LOCK_ACQUIRE_SECONDS,
    _registered_engines,
    children,
    os,
    recover_stranded_model_io,
    sys,
    threading,
    time,
)


class SupervisorRuntimeLoopPart:
    def _progress_since(self, since: int) -> tuple[list[dict[str, Any]], int]:
        """Return (ring entries with seq > since, current max seq) under the ring lock.

        The since cursor keeps status replies small: the extension diffs progress_seq and asks only for
        steps it has not seen. Copies are returned so a caller cannot mutate the live ring entries."""
        with self._progress_ring_lock:
            current = self._progress_seq
            fresh = [dict(entry) for entry in self._progress_ring if entry["seq"] > since]
        return fresh, current

    def status_payload(self, since: int = 0) -> dict[str, Any]:
        """Daemon status snapshot; -1 sentinels on DB read failure (fails closed).

        ``since`` (UIX-035) filters the returned status-feed ring to entries newer than the caller's
        last-seen seq so the pollSeconds status refresh forwards only new deterministic steps."""
        try:
            from ... import db

            def read_counts(connection: Any) -> tuple[int, int]:
                pending_row = connection.execute(
                    "SELECT COUNT(*) FROM approval_requests WHERE state = 'open' AND is_test = 0"
                ).fetchone()
                active_row = connection.execute(
                    "SELECT COUNT(*) FROM agent_runs AS run WHERE run.is_test = 0 AND NOT EXISTS ("
                    "SELECT 1 FROM agent_events AS event WHERE event.agent_run_id = run.id "
                    "AND event.event_kind = 'finalization' "
                    "AND event.marker IN ('close_ok','close_fail','close_canceled'))"
                ).fetchone()
                return (
                    int(pending_row[0] if pending_row else 0),
                    int(active_row[0] if active_row else 0),
                )

            pending_approvals, active_durable_runs = db.read_retry(read_counts)
        except Exception:  # noqa: BLE001 -- status stays available but fails closed on unknown cleanup state
            pending_approvals = -1
            active_durable_runs = -1
        with self._driven_lock:
            driven_sessions = len(self._driven)
        progress, progress_seq = self._progress_since(since)
        return {
            "status": "OK",
            "running": True,
            "pid": os.getpid(),
            "nonce": self.nonce,
            # UIX-035 status feed: sanitized deterministic steps newer than the caller's since cursor,
            # plus the current max seq so the extension can advance its cursor and diff future polls.
            "progress": progress,
            "progress_seq": progress_seq,
            # D21 provenance: "extension-silent" for a --parent-watch engine, else "visible-terminal".
            "owner": OWNER_EXTENSION_SILENT if self._parent_watch else OWNER_VISIBLE_TERMINAL,
            "keepalive_windows": self._keepalive.count(),
            "transport": self._loopback.transport if self._loopback else None,
            "owned_children": len(self._children),
            "driven_sessions": driven_sessions,
            "pending_approvals": pending_approvals,
            "active_durable_runs": active_durable_runs,
            "model_io": dict(self._model_io_status),
            # Bounded summary of the daemon's last integrity evaluation -- the startup-safe scan boot
            # ran for the model-I/O gate, or a later operator `integrity/recheck` that replaced it
            # (CODEX I-05): mode, timestamps, and per-domain readiness with named failing checks and
            # their counts, never scanner samples. `domains.derived_vectors` carries the vector-plane
            # state Fleet and the Bell render; it is projected from the report, never re-derived, so
            # no status read reaches the corpus funnel (ARC-063). Present on every path so a
            # projection consumer never branches on absence, and a failed evaluation is visible here
            # as a lost verdict rather than a retained green one.
            "integrity": self._integrity_recheck_snapshot(),
            "writer_claim_active": self._writer_lease.active,
            "provider_target_fingerprint": (
                self._claude_provider_target.fingerprint if self._claude_provider_target_frozen
                and self._claude_provider_target is not None else None
            ),
            "repo_root": str(self.repo_root),
            "workspace_root": str(self.workspace_root),
            # M8 (§D): the UI's dynamic engine selector enumerates lanes from ADAPTER REGISTRATION
            # (modules present in orchestration/adapters), never a hard-coded engine list -- an absent
            # lane (e.g. claude before M-CLAUDE) simply is not reported and the UI greys it out.
            "engines": _registered_engines(),
            # M8: the UI gates unowned sessions read-only against THIS daemon's fleet node id (None when
            # distribution is off -- ownership fences only exist on fleet-fenced sessions).
            "node_id": self._my_node_id(),
        }

    # --- run loop ---------------------------------------------------------

    def run_forever(self, exit_after_boot: bool = False, *, parent_watch: bool = False,
                    owner_pid: int | None = None) -> int:
        """CLI loop: boot, then heartbeat with parent-liveness + exponential backoff.

        ``exit_after_boot`` (undocumented test seam) returns straight after the sweep. ``parent_watch``
        (D21 silent extension-owned engine) additionally starts the stdin-EOF watch thread and evaluates
        the bounded keepalive-refcount exit rule inside this heartbeat loop; on either an EOF-driven or a
        rule-driven decision it sets ``_stop`` and breaks into the EXISTING shutdown/quiesce/proof path
        (no new teardown). ``owner_pid`` (fix daemon-lifecycle) is the OWNING extension-host pid the parent
        watch tracks; its death self-quiesces the engine even when the construction-time ppid outlives it.
        The getppid parent poll stays as the backstop when no owner pid is supplied.
        """
        if not self._booted:
            self.boot()
        if exit_after_boot:
            self.shutdown()
            return 0
        self._parent_watch = parent_watch
        if owner_pid is not None and owner_pid > 0:
            self._owner_pid = owner_pid
        if parent_watch:
            self._exit_policy = EngineExitPolicy(
                refcount=self._keepalive.count,
                has_active_driven=self._has_active_driven,
                has_owned_child=self._has_owned_child,
                control_in_flight=self._is_control_in_flight,
                clock=time.monotonic,
            )
            self._start_stdin_watch()
        backoff = _BACKOFF_BASE
        try:
            while not self._stop.is_set():
                if not self._parent_alive():
                    self.log("parent process gone; self-quiescing")
                    break
                if self._exit_policy is not None and self._exit_policy.should_exit():
                    self.log("engine idle past linger; self-quiescing (keepalive refcount 0)")
                    break
                # Steady heartbeat; on any transient hiccup the backoff prevents a hot
                # loop (never a fixed spin).
                healthy = self._heartbeat()
                if healthy:
                    backoff = _BACKOFF_BASE
                    # Poll the exit rule at least once per linger window without a hot spin.
                    self._stop.wait(_HEARTBEAT_SECONDS if not self._parent_watch else min(_HEARTBEAT_SECONDS, 1.0))
                else:
                    self._stop.wait(backoff)
                    backoff = min(backoff * 2, _BACKOFF_MAX)
        finally:
            # Graceful teardown, but bounded: a wedged keepalive serve thread or stuck refcount must never
            # keep this process alive past the quiesce budget (fix daemon-lifecycle).
            self._shutdown_with_hard_exit_fallback()
        return 0

    def _shutdown_with_hard_exit_fallback(self, timeout: float = _SHUTDOWN_HARD_EXIT_SECONDS) -> None:
        """Run graceful ``shutdown`` under a bounded hard-exit watchdog (fix daemon-lifecycle).

        A daemon watchdog thread waits ``timeout`` for graceful shutdown to finish; if it does not (e.g. a
        stuck keepalive refcount or a parked serve thread that never joins), it force-exits via
        ``os._exit(0)`` so the process cannot be left running. On a clean shutdown the watchdog is cancelled
        and never fires. ``timeout <= 0`` disables the watchdog (test seam / not applicable).
        """
        done = threading.Event()
        watchdog: threading.Thread | None = None
        if timeout > 0:
            def _hard_exit() -> None:
                if not done.wait(timeout):
                    # Bypass atexit/finalizers deliberately: the point is to escape a wedged teardown.
                    try:
                        self.log("shutdown exceeded hard-exit budget; forcing process exit")
                    except Exception:  # noqa: BLE001 -- never let logging block the escape hatch
                        pass
                    os._exit(0)
            watchdog = threading.Thread(target=_hard_exit, name="kaizen-shutdown-hard-exit", daemon=True)
            watchdog.start()
        try:
            self.shutdown()
        finally:
            done.set()

    def _has_active_driven(self) -> bool:
        """True while any driven conversation is registered (an active driven session blocks self-quiesce)."""
        with self._driven_lock:
            return bool(self._driven)

    def _has_owned_child(self) -> bool:
        """True while any owned child process is still live (an owned child blocks self-quiesce)."""
        return any(child.poll() is None for child in list(self._children.values()))

    def _control_in_flight_guard(self) -> threading.Lock:
        """Return the in-flight counter lock, materializing the counter/lock once so control routing does not
        require __init__-only state (production sets both in __init__; partially constructed instances that
        route control -- e.g. __new__-built fixtures -- get a lazily created 0-initialized counter)."""
        lock = getattr(self, "_control_in_flight_lock", None)
        if lock is None:
            lock = threading.Lock()
            # Late-bind under a module-level guard so two threads racing the first control request converge on
            # one lock; the counter defaults to 0 and is only touched under the returned lock.
            with _CONTROL_IN_FLIGHT_INIT_LOCK:
                existing = getattr(self, "_control_in_flight_lock", None)
                if existing is None:
                    if not hasattr(self, "_control_in_flight"):
                        self._control_in_flight = 0
                    self._control_in_flight_lock = lock
                else:
                    lock = existing
        return lock

    def _is_control_in_flight(self) -> bool:
        """True while a loopback control request is being served (defers teardown until it settles)."""
        with self._control_in_flight_guard():
            return self._control_in_flight > 0

    def _on_keepalive_change(self) -> None:
        """Nudge the run loop when the keepalive refcount changes so a rising count cancels the linger promptly."""
        self._stop.wait(0)  # no-op wait keeps the hook cheap; the heartbeat re-evaluates the rule.

    def _start_stdin_watch(self) -> None:
        """Start the parent-death watch: a daemon thread blocking on ``sys.stdin.buffer.read(1)`` (D21).

        On EOF it logs and requests an immediate exit-rule evaluation: when already idle (refcount 0, no
        active driven session, no owned child, no control in flight) it quiesces without waiting the full
        linger by setting ``_stop``; it NEVER force-exits while the refcount is above zero. Absent or
        unreadable stdin degrades to the getppid backstop.
        """
        stdin = getattr(sys, "stdin", None)
        buffer = getattr(stdin, "buffer", None)
        if buffer is None:
            return

        def watch() -> None:
            """Block on one stdin byte until EOF, then evaluate the immediate exit rule once."""
            try:
                while not self._stop.is_set():
                    if buffer.read(1) == b"":
                        break
            except (OSError, ValueError):
                pass
            if self._stop.is_set():
                return
            self.log("stdin EOF (parent gone); evaluating immediate exit rule")
            if self._exit_policy is not None and self._exit_policy.should_exit(ignore_linger=True):
                self._stop.set()

        thread = threading.Thread(target=watch, name="kaizen-engine-stdin-watch", daemon=True)
        self._stdin_watch = thread
        thread.start()

    def _parent_alive(self) -> bool:
        """Check the owning parent's liveness (fix daemon-lifecycle).

        When ``--parent-watch <owner_pid>`` supplied an explicit owning pid, watch THAT pid directly: its
        death self-quiesces the engine regardless of the construction-time ppid (the extension host is the
        owner, but the child may be reparented or the ppid recycled). Absent an owner pid, fall back to the
        original construction-time ppid poll (only POSIX permits a live reparent to keep the daemon running).
        """
        if self._owner_pid is not None:
            return children.pid_alive(self._owner_pid)
        current_ppid = os.getppid()
        if current_ppid == self._parent_ppid:
            return children.pid_alive(current_ppid)
        return os.name == "posix" and current_ppid > 1 and children.pid_alive(current_ppid)

    def _heartbeat(self) -> bool:
        # Reap any child that exited so its ownership can be cleared; keep the loop cheap.
        """REFINE: reaps exited children, returns True (healthy sentinel — always)."""
        for run_id, child in list(self._children.items()):
            if child.poll() is not None:
                self._children.pop(run_id, None)
        return True

    def _quiesce_for_shutdown(self) -> bool:
        """Stop owned work while loopback can still return proof; retain every unproved child for recovery reporting."""

        clean = True
        for run_id, child in list(self._children.items()):
            try:
                child.kill_tree()
            except Exception:  # noqa: BLE001 -- proof below reports every retained child
                clean = False
                continue
            if child.poll() is None:
                clean = False
                continue
            self._children.pop(run_id, None)
            self._clear_ownership(run_id)
        clean = self._shutdown_driven() and clean
        with self._workflow_probe_stop_lock:
            self._workflow_probe_stop_capabilities.clear()
        if not self._booted:
            return clean
        clean = self._reconcile_approval_orphans() and clean
        try:
            from ... import db

            run_ids = [
                str(row[0])
                for row in db.fetch_all(
                    "SELECT DISTINCT agent_run_id FROM model_io_entries "
                    "WHERE direction = 'outbound' AND delivery_state IN ('prepared','accepted') "
                    "AND agent_run_id IN (SELECT id FROM agent_runs WHERE is_test = 0) "
                    "ORDER BY agent_run_id"
                )
            ]
            recover_stranded_model_io(
                self._model_io_store,
                run_ids=run_ids,
                recovery_source_id=f"daemon-shutdown:{self.nonce}",
                logger=self.log,
            )
        except Exception as error:  # noqa: BLE001 -- unknown D15 settlement is explicit recovery state
            self.log(f"shutdown model-I/O settlement failed: {type(error).__name__}")
            clean = False
        return clean

    def _shutdown_proof(self, *, cleanup_proven: bool) -> dict[str, Any]:
        """Return bounded zero-count cleanup evidence; every unreadable or nonzero axis requires recovery."""

        try:
            from ... import db

            row = db.fetch_one(
                "SELECT "
                "(SELECT COUNT(*) FROM approval_requests WHERE state = 'open' AND is_test = 0), "
                "(SELECT COUNT(*) FROM model_io_entries WHERE direction = 'outbound' "
                "AND delivery_state = 'prepared' AND agent_run_id IN "
                "(SELECT id FROM agent_runs WHERE is_test = 0)), "
                "(SELECT COUNT(*) FROM model_io_entries WHERE direction = 'outbound' "
                "AND delivery_state = 'accepted' AND agent_run_id IN "
                "(SELECT id FROM agent_runs WHERE is_test = 0))"
            )
            approvals, prepared, accepted = (int(row[0]), int(row[1]), int(row[2])) if row is not None else (-1, -1, -1)
        except Exception:  # noqa: BLE001 -- unknown counts fail closed
            approvals, prepared, accepted = -1, -1, -1
        remaining_children = sum(1 for child in self._children.values() if child.poll() is None)
        with self._driven_lock:
            remaining_children += len(self._driven)
        leases = 1 if self._writer_lease.active else 0
        children_clean = cleanup_proven and remaining_children == approvals == leases == prepared == accepted == 0
        return {
            "owned_children": remaining_children,
            "approvals": approvals,
            "leases": leases,
            "prepared": prepared,
            "accepted": accepted,
            "pending_acks": prepared + accepted if prepared >= 0 and accepted >= 0 else -1,
            "children_clean": children_clean,
            "recovery_required": not children_clean,
            **({"code": "DENIED_DAEMON_SHUTDOWN_UNPROVEN"} if not children_clean else {}),
        }

    def shutdown(self) -> None:
        """Reap every owned child (Job Object close / process-group kill), stop loopback,
        release the pidfile. Idempotent."""
        with self._shutdown_lock:
            self._stop.set()
            # Release every parked keepalive connection so its serve thread can exit and the loopback
            # teardown below can join cleanly (the parked reads only wake via their per-connection closer).
            for closer in self._keepalive.clear():
                try:
                    closer()
                except Exception:  # noqa: BLE001 -- teardown must not raise past shutdown
                    pass
            with self._runtime_registrations_lock:
                self._pending_runtime_registrations.clear()
                self._runtime_registrations.clear()
            self._quiesce_for_shutdown()
            # fix glue-shutdown / PART B #4: wake any parked refresh follower via bounded acquires. A wedged
            # in-flight pass must never block teardown behind the refresh lock (defensive; the probe threads are
            # daemon so the process can exit regardless). On a failed acquire the daemon watchdog remains the backstop.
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
        with self._session_policy_gates_lock:
            self._session_policy_gates.clear()
            self._policy_gate_by_run.clear()
        # M11: stop the HTTP control service BEFORE loopback + fleet teardown (its worker threads reach
        # the fleet handle; close them first). Idempotent .stop().
        if self._control is not None:
            try:
                self._control.stop()
            except Exception:  # noqa: BLE001 -- teardown must not raise past shutdown
                pass
            self._control = None
        if self._loopback is not None:
            self._loopback.stop()
            self._loopback = None
        if self._fleet is not None:
            try:
                self._fleet.close()
            except Exception:  # noqa: BLE001 -- teardown must not raise past shutdown
                pass
            self._fleet = None
        self._release_single_instance()
        try:
            self._writer_lease.close()
        except Exception:  # noqa: BLE001 -- final handle release must not escape teardown
            pass
        try:
            self._ownership_registry.close()
        except Exception:  # noqa: BLE001 -- final handle release must not escape teardown
            pass
        self._booted = False
