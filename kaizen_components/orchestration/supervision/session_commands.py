"""SupervisorSessionCommandsPart implementation fragment."""

from __future__ import annotations

from .turn_launch import RECEIPT_CONFLICT_CODES

from ..supervisor_core import (
    KaizenDenied,
    Mapping,
    Path,
    TURN_TERMINAL,
    _LOOPBACK_RESPONSE_BUDGET,
    _SESSION_ID_MAX_BYTES,
    agent_runs,
    build_session_list,
    json,
    normalize_engine,
    secrets,
    session_receipts,
    shutil,
    threading,
)


class SupervisorSessionCommandsPart:
    def _not_live_session_denial(self, agent_run_id: str) -> dict[str, Any]:
        if self._conversation_run_controller(agent_run_id) == "observed":
            return {"status": "DENIED", "code": "DENIED_OBSERVED_SESSION_READ_ONLY",
                    "agent_run_id": agent_run_id,
                    "required_action": "observed provider runs support session/list and session/events only"}
        state = self._safe_reduce(agent_run_id)
        if state is not None and state.get("terminal"):
            return {"status": "DENIED", "code": "DENIED_SESSION_TERMINAL",
                    "agent_run_id": agent_run_id, "turn_state": TURN_TERMINAL,
                    "required_action": "start a new conversation"}
        return {"status": "DENIED", "code": "DENIED_AGENT_RUN_NOT_DRIVEN",
                "agent_run_id": agent_run_id,
                "required_action": "start the conversation with session/start on this daemon"}

    def _handle_session_turn(self, args: dict[str, Any]) -> dict[str, Any]:
        # UIX-035: bracket the deterministic driven-turn steps under scope turn:<agent_run_id> so the
        # composer status strip shows every backend action for the selected model as it happens. The
        # scope carries the caller-supplied run id (bounded/sanitized upstream by loopback framing);
        # an invalid id is denied below but its envelope-validation step still records truthfully.
        run_scope = f"turn:{args.get('agent_run_id')}"
        envelope_started = self._stage_start(run_scope, "envelope")
        denial = self.validate_turn_request(args)
        if denial is not None:
            self._stage_finish(run_scope, "envelope", envelope_started, denial.get("code"))
            return denial
        self._stage_finish(run_scope, "envelope", envelope_started, "OK")
        agent_run_id = str(args["agent_run_id"])
        run_scope = f"turn:{agent_run_id}"
        # ARC-068 replay pre-check: a settled receipt short-circuits before anything is reserved,
        # materialized, or staged. This is an optimisation for the observable case (a client that lost
        # the response and resubmitted), never the guarantee -- exactly-once is enforced inside the
        # claim transaction that commits with the user chat_message.
        client_request_id = args.get("client_request_id")
        if client_request_id:
            replay = session_receipts.replay_outcome(
                str(client_request_id),
                session_receipts.turn_request_sha256(agent_run_id, str(args["prompt"])),
            )
            if replay is not None:
                if replay.get("status") == "DENIED":
                    return replay
                return {"status": "OK", "replayed": True, "agent_run_id": replay["agent_run_id"],
                        "session_id": replay["session_id"],
                        "client_request_id": client_request_id,
                        "receipt_state": replay["state"],
                        **({"code": replay["response_code"]} if replay.get("response_code") else {})}
        session = self._get_driven(agent_run_id)
        if session is None:
            # Conversation continuation: a run this daemon does not hold live may be the latest leg of
            # a restart-orphaned conversation -- rehydrate it as a NEW linked T5 under the same C1.
            resume_lock = self._resume_lock_for_run(agent_run_id)
            if resume_lock is None:
                return self._not_live_session_denial(agent_run_id)
            # The second caller waits through the first caller's latest-check, new T5 creation, and live
            # registration. Its own re-check then sees an older leg and cannot fork the conversation.
            with resume_lock:
                resumed = self._resume_driven_conversation(
                    agent_run_id, str(args["prompt"]), request_args=args,
                )
            if resumed is not None:
                return resumed
            return self._not_live_session_denial(agent_run_id)
        if (args.get("attachments") or args.get("context_refs")) and session.policy_snapshot is None:
            return {"status": "DENIED", "code": "DENIED_CONTEXT_POLICY",
                    "required_action": "restart the conversation with a valid frozen policy snapshot"}
        reservation, request_claim, reservation_denial = self._reserve_driven_turn(session)
        if reservation_denial is not None:
            return reservation_denial
        assert reservation is not None
        context_started = self._stage_start(run_scope, "context")
        try:
            materialized, artifact_denial = self._materialize_request_artifacts(
                engine=session.engine, snapshot=session.policy_snapshot,
                scope_id=session.session_id, args=args,
                image_enabled=session.image_attachments, context_enabled=session.governed_context,
            )
        except Exception:  # noqa: BLE001 -- pre-launch artifact faults restore the reserved turn
            self._stage_finish(run_scope, "context", context_started, "DENIED_CONTEXT_INVALID")
            return self._cancel_reserved_turn(session, reservation, request_claim, {
                "status": "DENIED", "code": "DENIED_CONTEXT_INVALID",
                "required_action": "retry without invalid attachment or context references",
            })
        if artifact_denial is not None:
            self._stage_finish(run_scope, "context", context_started, artifact_denial.get("code"))
            return self._cancel_reserved_turn(session, reservation, request_claim, artifact_denial)
        if materialized is None:
            self._stage_finish(run_scope, "context", context_started, "DENIED_CONTEXT_INVALID")
            return self._cancel_reserved_turn(session, reservation, request_claim, {
                "status": "DENIED", "code": "DENIED_CONTEXT_INVALID",
                "required_action": "retry without invalid attachment or context references",
            })
        self._stage_finish(run_scope, "context", context_started, "OK")
        try:
            launched = self._launch_driven_turn(
                session, str(args["prompt"]), materialized=materialized,
                turn_reserved=True, reservation=reservation, request_claim=request_claim,
                client_request_id=client_request_id,
            )
            launched_code = str(launched.get("code") or "")
            if launched_code in RECEIPT_CONFLICT_CODES:
                # A racer owns this receipt. Settling it here would terminalize THEIR claim, which is
                # the one live effect -- settle only a receipt this request actually claimed.
                return launched
            session_receipts.settle(
                client_request_id,
                state="accepted" if launched.get("status") == "OK" else "terminal",
                session_id=session.session_id, agent_run_id=agent_run_id,
                response_code="OK" if launched.get("status") == "OK" else (launched_code or "DENIED_TURN"),
            )
            return launched
        except Exception as error:  # noqa: BLE001 -- an accepted turn cannot leave a dangling run
            session_receipts.settle(
                client_request_id, state="terminal", session_id=session.session_id,
                agent_run_id=agent_run_id, response_code="ERROR_SESSION_TURN",
            )
            self.log(f"driven turn launch failed ({agent_run_id}): {type(error).__name__}")
            session.mark_terminal()
            self._clear_adapter_attachments(session.adapter)
            termination_proven = self._kill_adapter_proven(session.adapter)
            if session.thread is not None and session.thread is not threading.current_thread():
                session.thread.join(timeout=2.0)
                termination_proven = termination_proven and not session.thread.is_alive()
            recovery_required = self._writer_lease.recovery_required
            terminal_code = "DENIED_WORKSPACE_RECOVERY_REQUIRED" if recovery_required \
                else "ERROR_SESSION_TURN"
            self._finalize_driven(agent_run_id, "failed", {
                "status": "FAILED", "error_code": terminal_code, "fatal": True,
            }, termination_proven=termination_proven)
            if not termination_proven or recovery_required or self._writer_lease.recovery_required:
                return {
                    **self._writer_lease.recovery_denial(), "agent_run_id": agent_run_id,
                    "killed": termination_proven, "turn_state": TURN_TERMINAL,
                }
            return {"status": "ERROR", "code": "ERROR_SESSION_TURN", "agent_run_id": agent_run_id,
                    "turn_state": TURN_TERMINAL,
                    "required_action": "the accepted turn failed to launch; start a new conversation"}

    def _handle_session_close(self, args: dict[str, Any]) -> dict[str, Any]:
        denial = self.validate_close_request(args)
        if denial is not None:
            return denial
        agent_run_id = str(args["agent_run_id"])
        session = self._get_driven(agent_run_id)
        if session is None:
            return self._not_live_session_denial(agent_run_id)
        refusal = session.begin_close()
        if refusal is not None:
            return {"status": "DENIED", "code": refusal, "agent_run_id": agent_run_id,
                    "turn_state": session.turn_state,
                    "required_action": "interrupt or kill the active turn before closing"}
        closed: Any = None
        try:
            closed = session.adapter.close()
        except Exception as error:  # noqa: BLE001 -- kill below is the final proof attempt
            self.log(f"driven close failed ({agent_run_id}): {type(error).__name__}")
        close_acknowledged = (
            isinstance(closed, Mapping) and closed.get("status") == "OK" and closed.get("closed") is True
        )
        termination_proven = self._close_adapter_proven(session, closed)
        killed = False
        if not termination_proven:
            killed = self._kill_adapter_proven(session.adapter)
            termination_proven = killed
        if session.thread is not None and session.thread is not threading.current_thread():
            session.thread.join(timeout=2.0)
            termination_proven = termination_proven and not session.thread.is_alive()
        if not termination_proven:
            self._writer_lease.require_recovery("session close could not prove adapter termination")
            self._finalize_driven(agent_run_id, "failed", {
                "status": "FAILED", "error_code": "DENIED_WORKSPACE_RECOVERY_REQUIRED", "fatal": True,
            }, termination_proven=False)
            return {
                **self._writer_lease.recovery_denial(), "agent_run_id": agent_run_id,
                "closed": False, "killed": False, "terminal": True, "turn_state": TURN_TERMINAL,
            }
        if not close_acknowledged:
            self._finalize_driven(agent_run_id, "failed", {
                "status": "FAILED", "error_code": "ERROR_SESSION_CLOSE", "fatal": True,
            }, termination_proven=True)
            return {"status": "ERROR", "code": "ERROR_SESSION_CLOSE", "agent_run_id": agent_run_id,
                    "closed": False, "killed": killed, "terminal": True, "turn_state": TURN_TERMINAL,
                    "required_action": "adapter close failed; start a new conversation"}
        with session.lock:
            result = session.result.as_dict() if session.result is not None else {"status": "OK"}
        self._finalize_driven(agent_run_id, "success", result, termination_proven=True)
        return {"status": "OK", "agent_run_id": agent_run_id, "closed": True, "killed": killed,
                "terminal": True, "turn_state": TURN_TERMINAL}

    def _handle_session_govern(self, args: dict[str, Any]) -> dict[str, Any]:
        """Route one governed SAVMI action (start|status|close) to the deterministic record layer.

        The engine, not the model, writes the W1 scope record, the per-turn W2 ledger rows, and the
        Q2 go/no-go (D-v7-04). Free chat carries no binding and is untouched by every branch here.
        """
        from ..governed_mode import govern_close, govern_start, govern_status

        action = args.get("action") if isinstance(args, Mapping) else None
        if action == "start":
            return govern_start(args, get_driven=self._get_driven)
        if action == "status":
            return govern_status(args, get_driven=self._get_driven)
        if action == "close":
            return govern_close(args, get_driven=self._get_driven)
        return {"status": "DENIED", "code": "DENIED_GOVERNED_FIELDS",
                "required_action": "provide action start|status|close"}

    def _handle_session_rating(self, args: dict[str, Any]) -> dict[str, Any]:
        """Atomically set or clear one durable thread's owner review."""

        if not isinstance(args, Mapping) or set(args) != {"session_id", "rating"}:
            return {
                "status": "DENIED", "code": "DENIED_SESSION_RATING_FIELDS_REQUIRED",
                "required_action": "provide exactly session_id and rating",
            }
        session_id = args.get("session_id")
        try:
            session_id_bytes = len(session_id.encode("utf-8")) if isinstance(session_id, str) else 0
        except UnicodeEncodeError:
            session_id_bytes = _SESSION_ID_MAX_BYTES + 1
        if not isinstance(session_id, str) or not session_id.strip() \
                or session_id_bytes > _SESSION_ID_MAX_BYTES:
            return {
                "status": "DENIED", "code": "DENIED_SESSION_RATING_SESSION_INVALID",
                "required_action": f"session_id must be a non-empty string at most {_SESSION_ID_MAX_BYTES} UTF-8 bytes",
            }
        rating = args.get("rating")
        if rating is not None and rating not in ("poor", "acceptable", "excellent"):
            return {
                "status": "DENIED", "code": "DENIED_SESSION_RATING_INVALID",
                "required_action": "rating must be poor|acceptable|excellent|null",
            }

        from ... import db

        def mutate(conn: Any, _attempt: int) -> dict[str, Any]:
            if conn.execute("SELECT 1 FROM agent_sessions WHERE id = ?", (session_id,)).fetchone() is None:
                raise KaizenDenied(
                    "DENIED_SESSION_NOT_FOUND",
                    {"session_id": session_id, "required_action": "select an existing durable thread"},
                    exit_code=1,
                )
            rating_updated_at = db.now() if rating is not None else None
            conn.execute(
                "UPDATE agent_sessions SET user_rating = ?, user_rating_updated_at = ? WHERE id = ?",
                (rating, rating_updated_at, session_id),
            )
            return {
                "status": "OK", "session_id": session_id, "rating": rating,
                "rating_updated_at": rating_updated_at,
            }

        try:
            return db.write_tx(mutate)
        except KaizenDenied as denied:
            return denied.payload()
        except Exception as error:  # noqa: BLE001 -- database uncertainty must fail closed
            self.log(f"session rating persistence failed: {type(error).__name__}")
            return {
                "status": "ERROR", "code": "ERROR_SESSION_RATING_PERSISTENCE",
                "required_action": "restore database health before retrying the rating change",
            }

    def _handle_session_prune(self, args: dict[str, Any]) -> dict[str, Any]:
        """Delete one terminal conversation's proven durable ownership closure in one transaction."""

        if not isinstance(args, Mapping) or set(args) != {"session_id"}:
            return {
                "status": "DENIED", "code": "DENIED_SESSION_PRUNE_FIELDS_REQUIRED",
                "required_action": "provide exactly session_id",
            }
        session_id = args.get("session_id")
        try:
            session_id_bytes = len(session_id.encode("utf-8")) if isinstance(session_id, str) else 0
        except UnicodeEncodeError:
            session_id_bytes = _SESSION_ID_MAX_BYTES + 1
        if not isinstance(session_id, str) or not session_id or session_id != session_id.strip() \
                or session_id_bytes > _SESSION_ID_MAX_BYTES:
            return {
                "status": "DENIED", "code": "DENIED_SESSION_PRUNE_SESSION_INVALID",
                "required_action": f"session_id must be a trimmed non-empty string at most {_SESSION_ID_MAX_BYTES} UTF-8 bytes",
            }

        with self._resume_locks_guard:
            resume_lock = self._resume_locks.setdefault(session_id, threading.RLock())
        remove_lock = False
        try:
            with resume_lock:
                result = self._handle_session_prune_admitted(session_id)
                remove_lock = result.get("status") == "OK"
                return result
        finally:
            if remove_lock:
                with self._resume_locks_guard:
                    if self._resume_locks.get(session_id) is resume_lock:
                        self._resume_locks.pop(session_id, None)

    def _handle_session_prune_admitted(self, session_id: str) -> dict[str, Any]:
        """Prune after serializing against continuation admission for the exact conversation."""

        with self._driven_lock:
            live_run_ids = sorted(
                run_id for run_id, session in self._driven.items()
                if session.session_id == session_id
            )
        if live_run_ids:
            return {
                "status": "DENIED", "code": "DENIED_SESSION_PRUNE_ACTIVE",
                "session_id": session_id, "agent_run_ids": live_run_ids,
                "required_action": "close the live conversation before pruning it",
            }

        from ... import db

        delete_steps: tuple[tuple[str, str, tuple[Any, ...]], ...] = (
            (
                "eval_scores",
                "trace_event_id IN (SELECT id FROM trace_events WHERE session_id = ?)",
                (session_id,),
            ),
            ("trace_events", "session_id = ?", (session_id,)),
            (
                "provider_io_entries",
                "session_id = ? OR agent_run_id IN (SELECT id FROM agent_runs WHERE session_id = ?) "
                "OR created_event_id IN (SELECT e.id FROM agent_events e JOIN agent_runs r "
                "ON r.id = e.agent_run_id WHERE r.session_id = ?) "
                "OR projected_event_id IN (SELECT e.id FROM agent_events e JOIN agent_runs r "
                "ON r.id = e.agent_run_id WHERE r.session_id = ?)",
                (session_id, session_id, session_id, session_id),
            ),
            (
                "model_io_entries",
                "session_id = ? OR agent_run_id IN (SELECT id FROM agent_runs WHERE session_id = ?) "
                "OR created_event_id IN (SELECT e.id FROM agent_events e JOIN agent_runs r "
                "ON r.id = e.agent_run_id WHERE r.session_id = ?)",
                (session_id, session_id, session_id),
            ),
            (
                "agent_events",
                "agent_run_id IN (SELECT id FROM agent_runs WHERE session_id = ?)",
                (session_id,),
            ),
            ("agent_runs", "session_id = ?", (session_id,)),
            ("user_instructions", "session_id = ?", (session_id,)),
            ("goals", "session_id = ?", (session_id,)),
            ("approval_requests", "session_id = ?", (session_id,)),
            # ARC-068 receipts are part of the conversation's ownership closure: a receipt outliving
            # its pruned session would replay durable identifiers that no longer resolve.
            ("session_request_receipts", "session_id = ?", (session_id,)),
            ("agent_sessions", "id = ?", (session_id,)),
        )

        def mutate(conn: Any, _attempt: int) -> dict[str, Any]:
            session = conn.execute(
                "SELECT 1 FROM agent_sessions WHERE id = ?", (session_id,),
            ).fetchone()
            if session is None:
                raise KaizenDenied(
                    "DENIED_SESSION_NOT_FOUND",
                    {"session_id": session_id, "required_action": "select an existing durable thread"},
                    exit_code=1,
                )
            run_ids = [
                str(row[0]) for row in conn.execute(
                    "SELECT id FROM agent_runs WHERE session_id = ? ORDER BY created_at, id",
                    (session_id,),
                ).fetchall()
            ]
            nonterminal = [
                run_id for run_id in run_ids
                if not agent_runs.reduce_run_conn(conn, run_id).get("terminal")
            ]
            if nonterminal:
                raise KaizenDenied(
                    "DENIED_SESSION_PRUNE_ACTIVE",
                    {
                        "session_id": session_id, "agent_run_ids": nonterminal,
                        "required_action": "finish or close every conversation run before pruning",
                    },
                    exit_code=2,
                )

            deleted: dict[str, int] = {}
            for table, predicate, params in delete_steps:
                row = conn.execute(f"SELECT COUNT(*) FROM {table} WHERE {predicate}", params).fetchone()
                deleted[table] = int(row[0] if row else 0)
            if deleted["agent_sessions"] != 1:
                raise RuntimeError("session prune ownership changed during transaction")
            for table, predicate, params in delete_steps:
                conn.execute(f"DELETE FROM {table} WHERE {predicate}", params)
                remaining = conn.execute(
                    f"SELECT COUNT(*) FROM {table} WHERE {predicate}", params,
                ).fetchone()
                if remaining is None or int(remaining[0]) != 0:
                    raise RuntimeError("session prune left owned rows")
            return {"status": "OK", "session_id": session_id, "deleted": deleted}

        try:
            result = db.write_tx(mutate)
        except KaizenDenied as denied:
            return denied.payload()
        except Exception as error:  # noqa: BLE001 -- any uncertainty rolls back the complete closure
            self.log(f"session prune persistence failed: {type(error).__name__}")
            return {
                "status": "ERROR", "code": "ERROR_SESSION_PRUNE_PERSISTENCE",
                "required_action": "restore database health before retrying conversation pruning",
            }
        return result

    def _handle_session_list(self, args: dict[str, Any]) -> dict[str, Any]:
        """List conversations with batched runs/events/snippets and bounded incremental encoding.

        Delegates the row-shape projection to :func:`history_service.build_session_list` (the single source
        the C7 zero-process CLI read also uses) so the loopback and CLI JSON row shapes stay byte-identical;
        this method only supplies live driven state and the supervisor-owned helpers/constants.
        """
        from ... import db

        with self._driven_lock:
            live_turn_states = {run_id: session.turn_state for run_id, session in self._driven.items()}
            live_session_ids = {session.session_id for session in self._driven.values()}
        return build_session_list(
            db,
            args,
            live_turn_states=live_turn_states,
            live_session_ids=live_session_ids,
            validate_list_request=self.validate_list_request,
            profile_event_max_turns=self._profile_event_max_turns,
            normalize_engine=normalize_engine,
            response_budget=_LOOPBACK_RESPONSE_BUDGET,
        )

    def _handle_session_digest(self, args: dict[str, Any]) -> dict[str, Any]:
        """R0 session digest reused verbatim over loopback (ARC-012 reuse-only: a pure read that
        never ensures or spawns anything; the CLI R0 read stays the byte-identical fallback)."""
        from types import SimpleNamespace

        from kaizen_components.denials import KaizenDenied
        from kaizen_components.reports import session_digest

        try:
            return session_digest(SimpleNamespace(limit=args.get("limit")))
        except KaizenDenied as denied:
            return denied.payload()

    def _handle_session_timeline(self, args: dict[str, Any]) -> dict[str, Any]:
        """C5 session timeline reused verbatim over loopback (ARC-012 reuse-only read; the CLI C5
        read stays the byte-identical fallback)."""
        from types import SimpleNamespace

        from kaizen_components.denials import KaizenDenied
        from kaizen_components.session_records import session_timeline

        try:
            return session_timeline(SimpleNamespace(session_id=args.get("session_id")))
        except KaizenDenied as denied:
            return denied.payload()

    @staticmethod
    def _response_bytes(payload: Mapping[str, Any]) -> int:
        """Match loopback's ensure-ASCII JSON-Lines encoding, including its trailing newline."""

        return len((json.dumps(payload, ensure_ascii=True) + "\n").encode("utf-8"))

    def _session_has_live_leg(self, session_id: str) -> bool:
        with self._driven_lock:
            return any(live.session_id == session_id for live in self._driven.values())

    def _vendor_runtime_base(self) -> Path:
        """The one directory every vendor runtime root lives directly inside."""

        return (self.repo_root / "AI" / "work" / "orchestration" / "runtime" / "vendor-driving").resolve()

    def _new_vendor_runtime(self, engine: str) -> tuple[Path, dict[str, str]]:
        """Create one D-workspace-only vendor home/temp root for preflight and real children."""

        base = self._vendor_runtime_base()
        root = (base / f"{engine}-{secrets.token_hex(12)}").resolve()
        if base not in root.parents:
            raise ValueError("vendor runtime escaped the workspace runtime root")
        home = root / "home"
        temp = root / "tmp"
        appdata = home / "appdata"
        localappdata = home / "localappdata"
        config = home / "config"
        for path in (temp, appdata, localappdata, config):
            path.mkdir(parents=True, exist_ok=True)
        env = {
            "TEMP": str(temp),
            "TMP": str(temp),
            "TMPDIR": str(temp),
        }
        if engine == "codex":
            env.update({
                "HOME": str(home), "USERPROFILE": str(home), "APPDATA": str(appdata),
                "LOCALAPPDATA": str(localappdata), "XDG_CONFIG_HOME": str(config),
            })
            env["CODEX_HOME"] = str(home / "codex")
        return root, env

    def _cleanup_vendor_runtime(self, adapter: Any) -> None:
        root_value = getattr(adapter, "_kaizen_vendor_runtime", None)
        if not root_value:
            return
        base = self._vendor_runtime_base()
        try:
            root = Path(root_value).resolve()
            if root != base and base in root.parents:
                shutil.rmtree(root, ignore_errors=True)
        except OSError:
            pass
        try:
            setattr(adapter, "_kaizen_vendor_runtime", None)
        except Exception:  # noqa: BLE001 -- cleanup metadata is best-effort
            pass

    def _vendor_runtime_key(self, adapter: Any) -> str | None:
        """The BOUNDED leaf name of one adapter's vendor runtime, never its absolute path.

        ARC-068 bars an absolute path from a request record and ``assert_redacted`` would not catch a
        ``D:\\dev`` one, so the intent stores this leaf and reconstructs the base at recovery time.
        A root that is not a direct child of the base is reported as no key at all rather than as a
        name that would later resolve somewhere else.
        """

        root_value = getattr(adapter, "_kaizen_vendor_runtime", None)
        if not root_value:
            return None
        try:
            root = Path(root_value).resolve()
        except OSError:
            return None
        return root.name if root.parent == self._vendor_runtime_base() else None

    def _discard_vendor_runtime_key(self, key: Any) -> bool:
        """Remove one vendor runtime directory named by its leaf key, containment re-proven here.

        The key crossed a process boundary in a database row, so nothing about it is trusted: it must
        be a bounded token with no separator, and the directory it resolves to must still sit directly
        under this workspace's vendor-driving base before anything is removed.
        """

        if not isinstance(key, str) or not (1 <= len(key) <= 64) or not all(
            char.isascii() and (char.isalnum() or char in "-_") for char in key
        ):
            return False
        base = self._vendor_runtime_base()
        try:
            root = (base / key).resolve()
            if root == base or root.parent != base:
                return False
            shutil.rmtree(root, ignore_errors=True)
        except OSError:
            return False
        return True

