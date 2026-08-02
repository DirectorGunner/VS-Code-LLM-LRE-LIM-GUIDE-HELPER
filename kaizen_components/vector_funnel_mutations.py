"""Vector-funnel typed mutation handlers and transaction boundaries."""

from __future__ import annotations

import json
from typing import Any

from .vector_funnel_contract import (
    BUILD_CONTROL_STATES, BUILD_TRANSITIONS, COMMIT_ROW_LIMIT, CONVERGE_DELETES,
    EVIDENCE_NAME_LIMIT, FILE_STATUS_STATES, MAX_VECTOR_DIMENSIONS, PROFILE_STATES,
    PROFILE_UPDATE_LIMIT, PROFILE_VALIDATE_MODES, PROMOTE_MODES, STORAGE_SUFFIX, VECTOR_SCOPES,
    _CALIBRATION_FIELDS, _Fields, _MUT_ACTIVATE_SQL, _MUT_AWAITING_SQL,
    _MUT_BUILD_CONTROL_CLAIM_SQL, _MUT_BUILD_FENCE_SQL, _MUT_CALIBRATION_SAMPLE_SQL,
    _MUT_CALIBRATION_SQL, _MUT_CLEANING_SQL, _MUT_COMMITTED_BARE_SQL,
    _MUT_COMMITTED_RESYNC_SQL, _MUT_COMMITTED_SQL, _MUT_CONTROL_PRESENT_SQL,
    _MUT_CONTROL_STATE_SQL, _MUT_DELETE_BY_OWNER_SQL, _MUT_DELETE_STATUS_BY_FILE_SQL,
    _MUT_DEMOTE_SQL, _MUT_EVIDENCE_CHUNK_DELETE_SQL, _MUT_EVIDENCE_MODEL_DELETE_SQL,
    _MUT_FAILED_SQL, _MUT_FAIL_CANDIDATE_SQL, _MUT_FENCED_INTERRUPT_SQL,
    _MUT_FILE_EXPECTED_FROM_STATUS_SQL, _MUT_FILE_STATUS_SQL, _MUT_HEARTBEAT_SQL,
    _MUT_IDLE_SQL, _MUT_INTERRUPT_SQL, _MUT_MAINTENANCE_INTERRUPT_SQL, _MUT_PAYLOAD_UPSERT_SQL,
    _MUT_PROFILE_BOTH_COUNTS_SQL, _MUT_PROFILE_CANDIDATE_SQL, _MUT_PROFILE_COUNTS_SQL,
    _MUT_PROFILE_COVERAGE_SQL, _MUT_PROFILE_EXPECTED_SQL, _MUT_PROFILE_HASH_SQL,
    _MUT_PROFILE_INSERT_SQL, _MUT_PROFILE_KEY_FREE_SQL, _MUT_PROFILE_READY_SQL,
    _MUT_PROFILE_STATE_ABSENT_SQL, _MUT_PROFILE_STATE_SQL, _MUT_PROFILE_STORAGE_SQL,
    _MUT_PROFILE_UNFAIL_SQL, _MUT_PROFILE_VALIDATED_SQL, _MUT_PROJECTION_SQL,
    _MUT_PRUNE_PAYLOAD_SQL, _MUT_PRUNE_STATUS_SQL, _MUT_RESTORE_ACTIVE_SQL, _MUT_RETIRE_SQL,
    _MUT_SMOKE_FAILED_SQL, _MUT_SMOKE_SQL, _MUT_STRAY_PAYLOAD_SQL, _MUT_SWEEP_DELETE_SQL,
    _MUT_WATERMARK_ADVANCE_SQL, _MUT_WATERMARK_UNMOVED_SQL, _NEW_PROFILE_FIELDS,
    _PROJECTION_FIELDS, _deny, _placeholders, _precondition, _require_mutation_schema,
)


class FunnelMutationMixin:
    """Typed, bounded vector mutations owned by one funnel transaction."""

    def _build_commit(self, args: dict[str, Any]) -> dict[str, Any]:
        """Commit one file vector, or one bounded batch of line vectors, behind the build fence.

        The fence is a typed FIELD â€” the revision and lease token the caller believes it holds â€” and
        the funnel tests it as the leading statement of the same transaction that writes, so the
        build-control state cannot move between the check and the writes it authorizes. The committed
        count is re-derived by the same statement that stores it, so it can never disagree with the
        payload it describes (``code_vectors/integrity.py``'s ``committed_count`` leg).
        """
        _require_mutation_schema(args)
        self._require_corpus("code", "vector/build-commit")
        fields = _Fields(args)
        scope = fields.text("scope", allowed=VECTOR_SCOPES)
        profile_key = fields.integer("profile_key", minimum=1)
        revision = fields.integer("revision", minimum=0)
        lease_token = fields.text("lease_token")
        checked_at = fields.text("checked_at")
        lease_expires_at = fields.text("lease_expires_at")
        payload: list[tuple[int, str]] = []
        for index, row in enumerate(fields.entries("rows", cap=COMMIT_ROW_LIMIT)):
            reader = _Fields(row, f"rows[{index}].")
            payload.append((
                reader.integer("id", minimum=1),
                json.dumps(reader.numbers("vector", cap=MAX_VECTOR_DIMENSIONS),
                           separators=(",", ":")),
            ))
        status: tuple[str, int, int] | None = None
        if args.get("file_status") is not None:
            if scope != "file":
                raise fields.deny("file_status", "absent on a line-scope commit", "present")
            reader = _Fields(args["file_status"], "file_status.")
            status = (reader.text("source_sha256", max_length=64),
                      reader.integer("token_count", minimum=0),
                      reader.integer("context_limit", minimum=1))
            if len(payload) != 1:
                raise fields.deny("rows", "exactly one row when file_status is present",
                                  len(payload))

        def apply() -> dict[str, Any]:
            self._expect(_MUT_BUILD_FENCE_SQL, (revision, lease_token), "build_fence",
                         expected_revision=revision)
            for owner_id, vector_json in payload:
                self.conn.execute(_MUT_PAYLOAD_UPSERT_SQL[scope],
                                  (profile_key, owner_id, vector_json))
            if status is not None:
                source_sha256, token_count, context_limit = status
                self.conn.execute(_MUT_FILE_STATUS_SQL, (
                    profile_key, payload[0][0], source_sha256, token_count, context_limit,
                    "ready", None, checked_at))
            self.conn.execute(_MUT_COMMITTED_SQL[scope], (profile_key, checked_at, profile_key))
            self.conn.execute(_MUT_HEARTBEAT_SQL, (checked_at, lease_expires_at, checked_at))
            return {"committed": len(payload)}

        return self._transaction(apply)

    def _build_rollback(self, args: dict[str, Any]) -> dict[str, Any]:
        """Undo a fenced commit whose inventory moved underneath it, and interrupt the build.

        The id set is a bounded typed field and the placeholder run comes from its validated LENGTH,
        which is what lets one statement replace the per-id DELETE loop the caller used to emit to
        stay inside D-02's constant-template rule.
        """
        _require_mutation_schema(args)
        self._require_corpus("code", "vector/build-rollback")
        fields = _Fields(args)
        scope = fields.text("scope", allowed=VECTOR_SCOPES)
        profile_key = fields.integer("profile_key", minimum=1)
        checked_at = fields.text("checked_at")
        error_code = fields.text("error_code", max_length=128)
        ids = fields.id_list("ids")
        drop_status = fields.flag("drop_file_status")
        if drop_status and scope != "file":
            raise fields.deny("drop_file_status", "false on a line-scope rollback", True)
        run = _placeholders(ids)

        def apply() -> dict[str, Any]:
            self.conn.execute(_MUT_DELETE_BY_OWNER_SQL[scope].format(run=run),
                              (profile_key, *ids))
            if drop_status:
                self.conn.execute(_MUT_DELETE_STATUS_BY_FILE_SQL.format(run=run),
                                  (profile_key, *ids))
            self.conn.execute(_MUT_COMMITTED_BARE_SQL[scope], (profile_key, profile_key))
            self.conn.execute(_MUT_INTERRUPT_SQL, (error_code, checked_at))
            return {"removed": len(ids)}

        return self._transaction(apply)

    def _file_status_write(self, args: dict[str, Any]) -> dict[str, Any]:
        """Record one file's vector eligibility: ineligible, blocked, or failed with its reason."""
        _require_mutation_schema(args)
        self._require_corpus("code", "vector/file-status-write")
        fields = _Fields(args)
        row = (
            fields.integer("profile_key", minimum=1),
            fields.integer("file_id", minimum=1),
            fields.text("source_sha256", max_length=64),
            fields.integer("token_count", minimum=0),
            fields.integer("context_limit", minimum=1),
            fields.text("state", allowed=FILE_STATUS_STATES),
            fields.optional_text("reason_code", max_length=128),
            fields.text("checked_at"),
        )

        def apply() -> None:
            self.conn.execute(_MUT_FILE_STATUS_SQL, row)

        return self._transaction(apply)

    def _build_expectations(self, args: dict[str, Any]) -> dict[str, Any]:
        """Restamp both profiles' whole-corpus expectations after an unbounded generation pass."""
        _require_mutation_schema(args)
        self._require_corpus("code", "vector/build-expectations")
        fields = _Fields(args)
        file_key = fields.integer("file_profile_key", minimum=1)
        line_key = fields.integer("line_profile_key", minimum=1)
        line_expected = fields.integer("line_expected_vector_count", minimum=0)
        checked_at = fields.text("checked_at")

        def apply() -> None:
            self.conn.execute(_MUT_FILE_EXPECTED_FROM_STATUS_SQL,
                              (file_key, checked_at, file_key))
            self.conn.execute(_MUT_PROFILE_EXPECTED_SQL["line"],
                              (line_expected, checked_at, line_key))

        return self._transaction(apply)

    def _calibration_sample(self, args: dict[str, Any]) -> dict[str, Any]:
        """Fold one run's observed vector count and page growth into the local calibration row."""
        _require_mutation_schema(args)
        self._require_corpus("code", "vector/calibration-sample")
        fields = _Fields(args)
        row = (
            fields.integer("vector_count", minimum=0),
            fields.integer("allocated_growth", minimum=0),
            fields.text("checked_at"),
            fields.text("storage_layout_id"),
        )

        def apply() -> None:
            self.conn.execute(_MUT_CALIBRATION_SAMPLE_SQL, row)

        return self._transaction(apply)

    def _build_prepare(self, args: dict[str, Any]) -> dict[str, Any]:
        """Claim the build: profiles, calibration, capacity projection, expectations, and the lease.

        Every precondition the caller read outside this transaction is restated here as a typed
        field and tested inside it â€” the control state it saw, and for each profile either the exact
        identity it found or the fact that the key and id it is about to claim are still free. A lost
        race therefore fails the whole batch closed rather than overwriting another build's profile.
        """
        _require_mutation_schema(args)
        self._require_corpus("code", "vector/build-prepare")
        fields = _Fields(args)
        checked_at = fields.text("checked_at")
        inventory_revision = fields.integer("inventory_revision", minimum=0)
        lease_token = fields.text("lease_token")
        lease_expires_at = fields.text("lease_expires_at")
        expect_state = fields.optional_text("expect_control_state", allowed=BUILD_CONTROL_STATES)
        calibration = fields.row("calibration", _CALIBRATION_FIELDS)
        projection = fields.row("projection", _PROJECTION_FIELDS)
        plans: list[dict[str, Any]] = []
        keys: dict[str, int] = {}
        for index, entry in enumerate(fields.entries("profiles", cap=2)):
            reader = _Fields(entry, f"profiles[{index}].")
            plan = {
                "scope": reader.text("scope", allowed=VECTOR_SCOPES),
                "profile_key": reader.integer("profile_key", minimum=1),
                "profile_id": reader.text("profile_id"),
                "profile_sha256": reader.text("profile_sha256", max_length=64),
                "mode": reader.text("mode", allowed=frozenset({"existing", "new"})),
                "expected_vector_count": reader.integer("expected_vector_count", minimum=0),
                "reset_failed": reader.flag("reset_failed"),
                "expect_state": reader.optional_text("expect_state", allowed=PROFILE_STATES),
            }
            if plan["mode"] == "existing" and plan["expect_state"] is None:
                raise reader.deny("expect_state", "the state the profile row was read at", None)
            if plan["mode"] == "new":
                plan["columns"] = [reader.text(name) if kind == "text" else reader.integer(name)
                                   for name, kind in _NEW_PROFILE_FIELDS]
            plans.append(plan)
            keys[plan["scope"]] = plan["profile_key"]
        if sorted(keys) != ["file", "line"]:
            raise fields.deny("profiles", "one entry for each of file and line", sorted(keys))

        def apply() -> None:
            if expect_state is None:
                self._expect(_MUT_CONTROL_PRESENT_SQL, (), "build_control_absent", rows=0)
            else:
                self._expect(_MUT_CONTROL_STATE_SQL, (expect_state,), "build_control_state",
                             expected_state=expect_state)
            for plan in plans:
                scope, key = plan["scope"], plan["profile_key"]
                if plan["mode"] == "existing":
                    self._expect(
                        _MUT_PROFILE_HASH_SQL[scope],
                        (key, plan["profile_id"], plan["profile_sha256"], plan["expect_state"]),
                        "profile_identity", scope=scope, profile_key=key)
                    if plan["reset_failed"]:
                        self.conn.execute(_MUT_PROFILE_UNFAIL_SQL[scope], (checked_at, key))
                else:
                    self._expect(_MUT_PROFILE_KEY_FREE_SQL[scope], (key, plan["profile_id"]),
                                 "profile_key_free", rows=0, scope=scope, profile_key=key)
                    self.conn.execute(_MUT_PROFILE_INSERT_SQL[scope], (
                        key, plan["profile_id"], *plan["columns"], plan["profile_sha256"],
                        checked_at, checked_at))
            layout = calibration[0]
            self.conn.execute(_MUT_CALIBRATION_SQL, (
                *calibration[:7], layout, layout, layout, *calibration[7:]))
            self.conn.execute(_MUT_PROJECTION_SQL, tuple(projection))
            for plan in plans:
                self.conn.execute(_MUT_PROFILE_EXPECTED_SQL[plan["scope"]], (
                    plan["expected_vector_count"], checked_at, plan["profile_key"]))
            self.conn.execute(_MUT_BUILD_CONTROL_CLAIM_SQL, (
                keys["file"], keys["line"], inventory_revision, lease_token, checked_at,
                checked_at, lease_expires_at, checked_at))

        return self._transaction(apply)

    def _build_transition(self, args: dict[str, Any]) -> dict[str, Any]:
        """Move the build-control singleton to interrupted, failed, or cleaning.

        ``cleaning`` carries its precondition in the statement's own WHERE rather than as a denial,
        exactly as the write it replaces did: a promotion that already moved on is not an error to
        report, it is a transition that no longer applies.
        """
        _require_mutation_schema(args)
        self._require_corpus("code", "vector/build-transition")
        fields = _Fields(args)
        target = fields.text("to", allowed=BUILD_TRANSITIONS)
        checked_at = fields.text("checked_at")
        error_code = fields.optional_text("error_code", max_length=128)
        fail_candidates = fields.flag("fail_candidate_profiles")
        if target in ("interrupted", "failed") and error_code is None:
            raise fields.deny("error_code", f"the code recorded with the {target} state", None)

        def apply() -> dict[str, Any]:
            if target == "cleaning":
                cursor = self.conn.execute(_MUT_CLEANING_SQL, (checked_at, checked_at))
                return {"rows": getattr(cursor, "rowcount", 0)}
            if fail_candidates:
                for scope in ("file", "line"):
                    self.conn.execute(_MUT_FAIL_CANDIDATE_SQL[scope], (error_code, checked_at))
            statement = _MUT_INTERRUPT_SQL if target == "interrupted" else _MUT_FAILED_SQL
            cursor = self.conn.execute(statement, (error_code, checked_at))
            return {"rows": getattr(cursor, "rowcount", 0)}

        return self._transaction(apply)

    def _profile_validate(self, args: dict[str, Any]) -> dict[str, Any]:
        """Prove BOTH scopes' payload coverage, then stamp validation and move the build control.

        Every scope is proven before any scope is written, and the proof rides inside the transaction
        that writes: validating and writing per scope in one pass left a file profile marked ready
        while the line scope failed, and that half-validated profile fails the whole-database
        integrity scan.
        """
        _require_mutation_schema(args)
        self._require_corpus("code", "vector/profile-validate")
        fields = _Fields(args)
        mode = fields.text("mode", allowed=PROFILE_VALIDATE_MODES)
        revision = fields.integer("revision", minimum=0)
        checked_at = fields.text("checked_at")
        lease_expires_at = fields.optional_text("lease_expires_at")
        scopes: list[tuple[str, int, str | None]] = []
        for index, entry in enumerate(fields.entries("scopes", cap=2)):
            reader = _Fields(entry, f"scopes[{index}].")
            scope = reader.text("scope", allowed=VECTOR_SCOPES)
            key = reader.integer("profile_key", minimum=1)
            digest = reader.optional_text("profile_sha256", max_length=64)
            if mode == "candidate" and digest is None:
                raise reader.deny("profile_sha256", "the hash the coverage read was taken at", None)
            scopes.append((scope, key, digest))
        if sorted(scope for scope, _key, _digest in scopes) != ["file", "line"]:
            raise fields.deny("scopes", "one entry for each of file and line", len(scopes))
        if mode == "candidate" and lease_expires_at is None:
            raise fields.deny("lease_expires_at", "the renewed lease expiry", None)

        def apply() -> None:
            for scope, key, digest in scopes:
                if mode == "active":
                    self._expect(_MUT_PROFILE_COVERAGE_SQL[scope], (key, key), "profile_coverage",
                                 scope=scope, profile_key=key)
                else:
                    self._expect(_MUT_PROFILE_CANDIDATE_SQL[scope], (key, digest, key),
                                 "profile_coverage", scope=scope, profile_key=key)
            for scope, key, _digest in scopes:
                statement = (_MUT_PROFILE_VALIDATED_SQL if mode == "active"
                             else _MUT_PROFILE_READY_SQL)[scope]
                self.conn.execute(statement, (key, revision, checked_at, checked_at, key))
            if mode == "active":
                self.conn.execute(_MUT_IDLE_SQL, (checked_at,))
            else:
                self.conn.execute(_MUT_AWAITING_SQL,
                                  (checked_at, lease_expires_at, checked_at))

        return self._transaction(apply)

    def _promote(self, args: dict[str, Any]) -> dict[str, Any]:
        """The three legs of an owner-gated promotion: activate, restore after a failed smoke, clean.

        Both scopes flip in ONE transaction. Activating them as separate autocommitting statements
        left an interrupted promotion with one scope active and the other not, which is the
        ``active_scope_pair`` violation of the K1 profile-payload invariant.
        """
        _require_mutation_schema(args)
        self._require_corpus("code", "vector/promote")
        fields = _Fields(args)
        mode = fields.text("mode", allowed=PROMOTE_MODES)
        checked_at = fields.text("checked_at")
        recovering = fields.flag("recovering")
        expect_state = fields.optional_text("expect_control_state", allowed=BUILD_CONTROL_STATES)
        candidate_state = fields.optional_text("candidate_state", allowed=PROFILE_STATES)
        previous_state = fields.optional_text("previous_state", allowed=PROFILE_STATES)
        failure_code = fields.optional_text("failure_code", max_length=128)
        scopes: list[tuple[str, int | None, int | None]] = []
        for index, entry in enumerate(fields.entries("scopes", cap=2)):
            reader = _Fields(entry, f"scopes[{index}].")
            scopes.append((
                reader.text("scope", allowed=VECTOR_SCOPES),
                reader.optional_integer("candidate_key", minimum=1),
                reader.optional_integer("previous_key", minimum=1),
            ))
        if sorted(scope for scope, _c, _p in scopes) != ["file", "line"]:
            raise fields.deny("scopes", "one entry for each of file and line", len(scopes))
        if mode == "activate" and (expect_state is None or candidate_state is None
                                   or previous_state is None):
            raise fields.deny("expect_control_state", "the promotion states read before the batch",
                              expect_state)
        if mode == "restore" and failure_code is None:
            raise fields.deny("failure_code", "the code recorded on the failed candidate", None)

        def activate() -> None:
            self._expect(_MUT_CONTROL_STATE_SQL, (expect_state,), "build_control_state",
                         expected_state=expect_state)
            for scope, candidate_key, previous_key in scopes:
                self._expect(_MUT_PROFILE_STATE_SQL[scope], (candidate_key, candidate_state),
                             "candidate_profile_state", scope=scope, profile_key=candidate_key)
                if previous_key is None:
                    self._expect(_MUT_PROFILE_STATE_ABSENT_SQL[scope], (previous_state,),
                                 "previous_profile_absent", rows=0, scope=scope)
                else:
                    self._expect(_MUT_PROFILE_STATE_SQL[scope], (previous_key, previous_state),
                                 "previous_profile_state", scope=scope, profile_key=previous_key)
            if not recovering:
                for scope, candidate_key, previous_key in scopes:
                    # Demote before promote, in this order: a UNIQUE partial index admits one
                    # active profile per scope (``code_vectors/shard_schema.py``).
                    if previous_key is not None:
                        self.conn.execute(_MUT_DEMOTE_SQL[scope], (checked_at, previous_key))
                    self.conn.execute(_MUT_ACTIVATE_SQL[scope],
                                      (checked_at, checked_at, candidate_key))
            self.conn.execute(_MUT_SMOKE_SQL, (checked_at, checked_at))

        def restore() -> None:
            for scope, candidate_key, previous_key in scopes:
                self.conn.execute(_MUT_SMOKE_FAILED_SQL[scope],
                                  (failure_code, checked_at, candidate_key))
                if previous_key is not None:
                    self.conn.execute(_MUT_RESTORE_ACTIVE_SQL[scope], (checked_at, previous_key))
            self.conn.execute(_MUT_FAILED_SQL, (failure_code, checked_at))

        def cleanup() -> None:
            for scope, _candidate_key, previous_key in scopes:
                if previous_key is None:
                    continue
                storage_row = self.conn.execute(
                    _MUT_PROFILE_STORAGE_SQL[scope],
                    (previous_key,),
                ).fetchone()
                if storage_row is None or storage_row[0] not in STORAGE_SUFFIX:
                    raise _precondition(
                        "previous_profile_storage",
                        scope=scope,
                        profile_key=previous_key,
                    )
                self.conn.execute(
                    _MUT_PRUNE_PAYLOAD_SQL[(scope, str(storage_row[0]))],
                    (previous_key,),
                )
                if scope == "file":
                    self.conn.execute(_MUT_PRUNE_STATUS_SQL, (previous_key,))
                self.conn.execute(_MUT_RETIRE_SQL[scope],
                                  (checked_at, checked_at, checked_at, previous_key))
            self.conn.execute(_MUT_IDLE_SQL, (checked_at,))

        return self._transaction({"activate": activate, "restore": restore,
                                  "cleanup": cleanup}[mode])

    def _maintenance_apply(self, args: dict[str, Any]) -> dict[str, Any]:
        """One bounded chunk of the audit's opportunistic invalidation, as one transaction."""
        _require_mutation_schema(args)
        self._require_corpus("code", "vector/maintenance-apply")
        fields = _Fields(args)
        checked_at = fields.text("checked_at")
        line_ids = fields.id_list("removed_line_ids", allow_empty=True)
        file_ids = fields.id_list("invalidated_file_ids", allow_empty=True)
        interrupt = fields.flag("interrupt")

        def apply() -> dict[str, Any]:
            statements = 0
            if line_ids:
                run = _placeholders(line_ids)
                for storage in ("float32", "float64"):
                    self.conn.execute(
                        _MUT_SWEEP_DELETE_SQL[("line_payload", storage)].format(run=run), line_ids)
                    statements += 1
            if file_ids:
                run = _placeholders(file_ids)
                for storage in ("float32", "float64"):
                    self.conn.execute(
                        _MUT_SWEEP_DELETE_SQL[("file_payload", storage)].format(run=run), file_ids)
                    statements += 1
                self.conn.execute(
                    _MUT_SWEEP_DELETE_SQL[("file_status", None)].format(run=run), file_ids)
                statements += 1
            if interrupt:
                self.conn.execute(_MUT_MAINTENANCE_INTERRUPT_SQL, (checked_at,))
                statements += 1
            return {"statements": statements}

        return self._transaction(apply)

    def _profile_counts(self, args: dict[str, Any]) -> dict[str, Any]:
        """Restamp profile counts from control-derived expectations, as ONE transaction.

        The last unbatched compound shard write in the repository was this one: two UPDATE shapes
        issued statement by statement on an autocommit connection, so a crash part-way left some
        profiles restamped and the rest not.
        """
        _require_mutation_schema(args)
        self._require_corpus("code", "vector/profile-counts")
        fields = _Fields(args)
        checked_at = fields.text("checked_at")
        updates: list[tuple[str, int, int, int | None]] = []
        for index, entry in enumerate(fields.entries("updates", cap=PROFILE_UPDATE_LIMIT,
                                                     allow_empty=True)):
            reader = _Fields(entry, f"updates[{index}].")
            updates.append((
                reader.text("scope", allowed=VECTOR_SCOPES),
                reader.integer("profile_key", minimum=1),
                reader.integer("committed_vector_count", minimum=0),
                reader.optional_integer("expected_vector_count", minimum=0),
            ))

        def apply() -> dict[str, Any]:
            for scope, key, committed, expected in updates:
                if expected is None:
                    self.conn.execute(_MUT_PROFILE_COUNTS_SQL[scope],
                                      (committed, checked_at, key))
                else:
                    self.conn.execute(_MUT_PROFILE_BOTH_COUNTS_SQL[scope],
                                      (expected, committed, checked_at, key))
            return {"updated": len(updates)}

        return self._transaction(apply)

    def _converge(self, args: dict[str, Any]) -> dict[str, Any]:
        """One bounded batch of the convergence sweep, optionally carrying its guarded watermark.

        The watermark advance rides the FINAL batch behind an equality precondition on the value the
        sweep started from, so a crash between batches costs a re-sweep and never a lost
        invalidation or a duplicated effect.
        """
        _require_mutation_schema(args)
        self._require_corpus("code", "vector/converge")
        fields = _Fields(args)
        checked_at = fields.text("checked_at")
        interrupt_revision = fields.optional_integer("interrupt_revision", minimum=0)
        resync = fields.flag("resync_committed")
        expect_applied = fields.optional_integer("expect_applied_revision", minimum=0)
        advance_to = fields.optional_integer("advance_to", minimum=0)
        if (expect_applied is None) != (advance_to is None):
            raise fields.deny("advance_to", "paired with expect_applied_revision", advance_to)
        deletes: list[tuple[str, str | None, list[int]]] = []
        for index, entry in enumerate(fields.entries("deletes", cap=PROFILE_UPDATE_LIMIT,
                                                     allow_empty=True)):
            reader = _Fields(entry, f"deletes[{index}].")
            kind = reader.text("kind", allowed=CONVERGE_DELETES)
            storage = reader.optional_text("storage", allowed=frozenset(STORAGE_SUFFIX))
            if kind != "file_status" and storage is None:
                raise reader.deny("storage", "the payload storage type", None)
            deletes.append((kind, storage, reader.id_list("ids")))

        def apply() -> dict[str, Any]:
            for kind, storage, ids in deletes:
                run = _placeholders(ids)
                template = (_MUT_STRAY_PAYLOAD_SQL[storage] if kind == "stray_file_payload"
                            else _MUT_SWEEP_DELETE_SQL[(kind, storage)])
                self.conn.execute(template.format(run=run), ids)
            if interrupt_revision is not None:
                self.conn.execute(_MUT_FENCED_INTERRUPT_SQL, (checked_at, interrupt_revision))
            if resync:
                for statement, storage in _MUT_COMMITTED_RESYNC_SQL:
                    self.conn.execute(statement, (checked_at, storage))
            if advance_to is not None:
                self._expect(_MUT_WATERMARK_UNMOVED_SQL, (expect_applied,), "watermark_unmoved",
                             expected_revision=expect_applied)
                self.conn.execute(_MUT_WATERMARK_ADVANCE_SQL, (advance_to, checked_at))
            return {"deletes": len(deletes)}

        return self._transaction(apply)

    def _evidence_prune(self, args: dict[str, Any]) -> dict[str, Any]:
        """Drop evidence index rows for whole embedding models, or for a bounded chunk-id set."""
        _require_mutation_schema(args)
        self._require_corpus("evidence", "vector/evidence-prune")
        fields = _Fields(args)
        models = (None if args.get("embedding_models") is None
                  else fields.text_list("embedding_models", cap=EVIDENCE_NAME_LIMIT))
        chunk_ids = (None if args.get("chunk_ids") is None
                     else fields.text_list("chunk_ids", cap=EVIDENCE_NAME_LIMIT))
        if (models is None) == (chunk_ids is None):
            raise fields.deny("embedding_models",
                              "exactly one of embedding_models or chunk_ids", "both or neither")

        def apply() -> dict[str, Any]:
            removed = 0
            if models is not None:
                for model in models:
                    cursor = self.conn.execute(_MUT_EVIDENCE_MODEL_DELETE_SQL, (model,))
                    removed += int(getattr(cursor, "rowcount", 0) or 0)
            else:
                cursor = self.conn.execute(
                    _MUT_EVIDENCE_CHUNK_DELETE_SQL.format(run=_placeholders(chunk_ids or [])),
                    chunk_ids)
                removed += int(getattr(cursor, "rowcount", 0) or 0)
            return {"deleted": removed}

        return self._transaction(apply)
