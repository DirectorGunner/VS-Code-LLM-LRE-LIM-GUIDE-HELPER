"""Vector-funnel connection ownership, dispatch, and typed read operations."""

from __future__ import annotations

import os
import secrets
import threading
import time
from pathlib import Path
from typing import Any

from .code_vectors.shard_schema import decode_blob, encode_blob, ensure_shard_schema
from .denials import KaizenDenied
from .vector_funnel_contract import _precondition, _require_mutation_schema
from .vector_funnel_contract import (
    BUILD_CONTROL_COLUMNS, BUILD_STATUS_COLUMNS, CALIBRATION_COLUMNS, CHUNK_COLUMNS,
    CHUNK_ID_REQUEST_ROWS, CHUNK_ROWS, CHUNK_VECTOR_ROWS, FACT_COLUMNS, FACT_ROWS,
    FILE_STATUS_COLUMNS, FILE_STATUS_ROWS, FILE_STATUS_STATES, FUNNEL_PROTOCOL,
    INTEGRITY_FACTS, PROFILE_COLUMNS, PROFILE_ROWS, PROFILE_STATES, STATUS_WARNING_ROWS,
    STORAGE_SUFFIX, STORAGE_WIDTH, UNVERSIONED_OPS, VECTOR_SCOPES, VECTOR_TABLES,
    WARNING_COLUMNS, _BUILD_CONTROL_SQL, _BUILD_STATUS_SQL, _CALIBRATION_SQL, _CHUNK_ALL_ORDER,
    _CHUNK_MODEL_ORDER, _CHUNK_PAGE_SQL, _FACT_CAPACITY_CURSOR, _FACT_CAPACITY_ORDER,
    _FACT_CAPACITY_SQL, _FACT_FILE_STATUS_CURSOR, _FACT_FILE_STATUS_ORDER,
    _FACT_FILE_STATUS_SQL, _FACT_PAYLOAD_WITHOUT_STATUS_CURSOR,
    _FACT_PAYLOAD_WITHOUT_STATUS_ORDER, _FACT_PAYLOAD_WITHOUT_STATUS_SQL,
    _FACT_TYPED_PAYLOAD_CURSOR, _FACT_TYPED_PAYLOAD_ORDER, _FACT_TYPED_PAYLOAD_SQL,
    _FILE_STATUS_CURSOR_SQL, _FILE_STATUS_ORDER_SQL, _FILE_STATUS_PAGE_SQL,
    _NEXT_PROFILE_KEY_SQL, _PROFILE_FILTER_SQL, _PROFILE_PAGE_SQL, _SELF_SMOKE_SQL,
    _WARNING_PAGE_SQL, _WATERMARK_SQL, _configure_connection_temp, _deny, _read_cursor,
    _read_field, _read_flag, _read_id_set, _read_int, _read_limit, _read_text, _read_text_set,
    _require_read_schema, _wire,
)


class FunnelDispatchMixin:
    """Shard connection, serialized dispatch, and typed read operations."""

    def __init__(self, corpus_id: str, corpus_type: str, shard_path: Path) -> None:
        import turso

        self.corpus_id = corpus_id
        self.corpus_type = corpus_type
        self.shard_path = shard_path
        shard_path.parent.mkdir(parents=True, exist_ok=True)
        # Autocommit: pyturso's default DEFERRED isolation leaves an implicit transaction open after
        # any bare DML (the schema seed, every single-statement typed op), which both breaks the next
        # BEGIN IMMEDIATE block and defers durability to close. Single statements must commit at
        # once; multi-statement groups bracket themselves with explicit BEGIN IMMEDIATE...COMMIT.
        self.conn = turso.connect(str(shard_path), isolation_level=None)
        _configure_connection_temp(self.conn)
        ensure_shard_schema(self.conn, corpus_type)
        self.lock = threading.Lock()
        # Per-run identity: minted here so the value a client reads from the identity file and the
        # value it gets back from ``ping`` come from one object with one lifetime. A successor on
        # the same pid mints a different one, which is what makes pid reuse detectable.
        self.nonce = secrets.token_hex(16)
        self.last_op = time.monotonic()
        self.stop_event = threading.Event()
        # Set once, by ``_reopen_shard``, when this funnel no longer holds an open shard. Every
        # later operation answers with THIS denial instead of running against a closed connection.
        self.unusable: dict[str, Any] | None = None

    def close(self) -> None:
        try:
            self.conn.close()
        except Exception:
            pass

    # --- op handlers -------------------------------------------------------

    def ping_payload(self) -> dict[str, Any]:
        """Answer with the identity this funnel published, so a client can prove they are the same.

        Every field here has a counterpart in the identity file; ``identity_agrees`` is the single
        place that compares them.
        """
        return {"status": "OK", "protocol": FUNNEL_PROTOCOL, "corpus_id": self.corpus_id,
                "corpus_type": self.corpus_type, "pid": os.getpid(), "nonce": self.nonce,
                "idle_seconds": round(time.monotonic() - self.last_op, 3)}

    def dispatch(self) -> dict[str, Any]:
        """Every versioned operation this funnel serves, mapped to its handler.

        Named rather than inlined into ``handle`` so the wire surface is one readable object that a
        test can enumerate: the zero-call-site proof asserts a removed operation is absent from THIS
        mapping rather than from a source reading of it, and the protocol fuzz discovers what to fuzz
        from it rather than from a list somebody has to remember to extend.
        """
        return {
            "vector/status": self._status,
            "vector/search": self._search,
            "vector/upsert": self._upsert,
            "vector/id-page": self._id_page,
            "vector/status-projection": self._status_projection,
            "vector/build-state": self._build_state,
            "vector/profile-read": self._profile_read,
            "vector/file-status-page": self._file_status_page,
            "vector/integrity-facts": self._integrity_facts,
            "vector/self-smoke": self._self_smoke,
            "vector/evidence-chunk-page": self._evidence_chunk_page,
            "vector/evidence-chunk-read": self._evidence_chunk_read,
            "vector/build-commit": self._build_commit,
            "vector/build-rollback": self._build_rollback,
            "vector/build-prepare": self._build_prepare,
            "vector/build-transition": self._build_transition,
            "vector/build-expectations": self._build_expectations,
            "vector/file-status-write": self._file_status_write,
            "vector/calibration-sample": self._calibration_sample,
            "vector/profile-validate": self._profile_validate,
            "vector/profile-counts": self._profile_counts,
            "vector/promote": self._promote,
            "vector/maintenance-apply": self._maintenance_apply,
            "vector/converge": self._converge,
            "vector/evidence-prune": self._evidence_prune,
            "vector/pragma": self._pragma,
            "vector/swap": self._swap,
            "vector/snapshot": self._snapshot,
            "vector/test-run-read": self._test_run_read,
            "vector/test-append": self._test_append,
        }

    def _protocol_denial(self, request: dict[str, Any]) -> dict[str, Any] | None:
        """Refuse a request whose wire version is not exactly this funnel's (ARC-064, P-01).

        Checked BEFORE the operation is looked up, which is the whole point: a client built against
        the SQL-bearing surface asks for ``vector/exec``, and answering ``DENIED_VECTOR_OP_UNKNOWN``
        would describe a typo when its real problem is its version. It also means no stale request
        can reach a handler even if a later edit reintroduces one.

        ``True`` equals ``1`` in Python, so the version is type-checked as well as compared. The
        denial is deliberately NOT retryable: an out-of-date client retrying cannot become current.
        """
        version = request.get("protocol")
        if isinstance(version, bool) or not isinstance(version, int) or version != FUNNEL_PROTOCOL:
            return _deny(
                "DENIED_VECTOR_PROTOCOL_VERSION",
                op=str(request.get("op") or ""),
                expected_protocol=FUNNEL_PROTOCOL,
                received_protocol=version,
                required_action="rebuild the client against this engine's vector funnel protocol",
            )
        return None

    def handle(self, request: dict[str, Any]) -> dict[str, Any]:
        op = str(request.get("op") or "")
        args = request.get("args") or {}
        if op not in UNVERSIONED_OPS:
            stale = self._protocol_denial(request)
            if stale is not None:
                return stale
        if op == "ping":
            return self.ping_payload()
        if op == "shutdown":
            # A caller that names a run is asking to stop THAT run, and gets refused by any other:
            # the per-run nonce is the only field that separates "stop the funnel I started" from
            # "stop whatever holds this corpus now", because a successor on a recycled pid mints a
            # fresh one. Checking it here rather than in the client is what closes the gap between
            # deciding to stop a funnel and the request arriving at its successor.
            # An UNNAMED shutdown keeps its original meaning -- the operator's deliberate "stop
            # whatever holds this corpus" (``code_vectors/legacy_reset.reset_legacy_corpus``).
            named = args.get("nonce")
            if named is not None and str(named) != self.nonce:
                return _deny("DENIED_VECTOR_SHUTDOWN_IDENTITY", corpus_id=self.corpus_id)
            self.stop_event.set()
            return {"status": "OK", "stopping": True}
        if self.unusable is not None:
            # Answered before the operation is looked up and before the lock is taken: a funnel that
            # could not reopen its shard has nothing to serialize, and the one thing it must not do
            # is report a generic ERROR per request while the daemon keeps answering. ``ping`` and
            # ``shutdown`` are already handled above, so an operator can still see it and stop it.
            return dict(self.unusable, op=op)
        handler = self.dispatch().get(op)
        if handler is None:
            return _deny("DENIED_VECTOR_OP_UNKNOWN", op=op)
        acquired = self.lock.acquire(timeout=30.0)
        if not acquired:
            return _deny("DENIED_VECTOR_FUNNEL_BUSY", retryable=True)
        try:
            self.last_op = time.monotonic()
            return handler(args)
        except KaizenDenied as denied:
            # ``payload()`` is the denial's own shape; the attribute is ``fields``, and spelling it
            # ``details`` here used to raise AttributeError instead of answering. Every typed field
            # and precondition refusal reaches this branch (``_read_field``, ``_precondition``,
            # ``_Fields.deny``), so a misspelling here would swallow the whole denial vocabulary.
            return denied.payload()
        except Exception as error:  # surface, never crash the daemon on one bad op
            return {"status": "ERROR", "code": "ERROR_VECTOR_OP", "op": op, "error": str(error)[:500]}
        finally:
            self.last_op = time.monotonic()
            self.lock.release()

    def _status(self, _args: dict[str, Any]) -> dict[str, Any]:
        out: dict[str, Any] = {"status": "OK", "corpus_id": self.corpus_id, "corpus_type": self.corpus_type,
                               "shard_bytes": self.shard_path.stat().st_size if self.shard_path.exists() else 0}
        if self.corpus_type == "evidence":
            rows = self.conn.execute(
                "SELECT embedding_model, COUNT(*) FROM chunk_embeddings WHERE is_test = 0 "
                "GROUP BY embedding_model"
            ).fetchall()
            out["models"] = [{"embedding_model": r[0], "rows": r[1]} for r in rows]
        else:
            build = self.conn.execute("SELECT * FROM code_vector_build_status_view").fetchall()
            warn = self.conn.execute("SELECT * FROM code_vector_warning_view").fetchall()
            out["build_status_rows"] = [list(r) for r in build]
            out["warning_rows"] = [list(r) for r in warn]
        return out

    def _search(self, args: dict[str, Any]) -> dict[str, Any]:
        probe = decode_blob(str(args["vector_b64"]))
        limit = max(1, min(int(args.get("limit") or 20), 256))
        if self.corpus_type == "evidence":
            model = str(args["embedding_model"])
            if "is_test" in args:
                return _deny("DENIED_VECTOR_LEGACY_TEST_FILTER", field="is_test")
            rows = self.conn.execute(
                f"SELECT chunk_id, vector_distance_cos(embedding, ?) AS dist FROM chunk_embeddings"
                " WHERE embedding_model = ? AND is_test = 0 ORDER BY dist ASC LIMIT ?",
                (probe, model, limit),
            ).fetchall()
            return {"status": "OK", "results": [{"chunk_id": r[0], "distance": r[1]} for r in rows]}
        table = VECTOR_TABLES.get((str(args.get("scope")), str(args.get("storage") or "float32")))
        if table is None:
            return _deny("DENIED_VECTOR_SCOPE_UNKNOWN", scope=args.get("scope"), storage=args.get("storage"))
        key = "file_id" if "file" in table else "line_id"
        rows = self.conn.execute(
            f"SELECT {key}, vector_distance_cos(vector, ?) AS dist FROM {table}"
            f" WHERE profile_key = ? ORDER BY dist ASC LIMIT ?",
            (probe, int(args["profile_key"]), limit),
        ).fetchall()
        return {"status": "OK", "results": [{"id": r[0], "distance": r[1]} for r in rows]}

    def _upsert(self, args: dict[str, Any]) -> dict[str, Any]:
        mode = str(args.get("mode") or "replace")
        if mode not in ("replace", "ignore"):
            return _deny("DENIED_VECTOR_UPSERT_MODE", mode=mode)
        verb = "INSERT OR REPLACE" if mode == "replace" else "INSERT OR IGNORE"
        rows = list(args.get("rows") or [])
        if self.corpus_type == "evidence" and any(int(row.get("is_test") or 0) for row in rows):
            return _deny("DENIED_VECTOR_LEGACY_TEST_WRITE")
        self.conn.execute("BEGIN IMMEDIATE")
        try:
            if self.corpus_type == "evidence":
                for row in rows:
                    self.conn.execute(
                        f"{verb} INTO chunk_embeddings (chunk_id, embedding_model, dim, embedding, created_at, is_test)"
                        " VALUES (?, ?, ?, ?, ?, ?)",
                        (str(row["chunk_id"]), str(row["embedding_model"]), int(row["dim"]),
                         decode_blob(str(row["embedding_b64"])), str(row["created_at"]), int(row.get("is_test") or 0)),
                    )
            else:
                table = VECTOR_TABLES.get((str(args.get("scope")), str(args.get("storage") or "float32")))
                if table is None:
                    self.conn.execute("ROLLBACK")
                    return _deny("DENIED_VECTOR_SCOPE_UNKNOWN", scope=args.get("scope"), storage=args.get("storage"))
                key = "file_id" if "file" in table else "line_id"
                profile_key = int(args["profile_key"])
                for row in rows:
                    self.conn.execute(
                        f"{verb} INTO {table} (profile_key, {key}, vector) VALUES (?, ?, ?)",
                        (profile_key, int(row["id"]), decode_blob(str(row["vector_b64"]))),
                    )
            self.conn.execute("COMMIT")
        except Exception:
            try:
                self.conn.execute("ROLLBACK")
            except Exception:
                pass
            raise
        return {"status": "OK", "rows": len(rows)}

    def _id_page(self, args: dict[str, Any]) -> dict[str, Any]:
        """One keyset-ordered page of DISTINCT owner ids from a typed vector payload table.

        The typed replacement for an unbounded ``SELECT line_id FROM code_vector_line_f32``. That
        statement serialises the whole corpus into one response, and the transport REFUSES an
        oversized frame rather than truncating it, so the caller is denied with PAYLOAD_TOO_LARGE
        and the scan fails outright. No table name and no SQL crosses the wire here â€” scope and
        storage select the table on this side, from this module's own closed mapping, which is what
        kept the op usable after the SQL-bearing endpoints were removed.

        DISTINCT is load-bearing twice. The primary key is ``(profile_key, owner_id)``, so one id
        can carry a vector per profile: the callers this replaces collapsed that with a Python set
        and counted each id once, and row-wise paging would both over-count and break the keyset,
        because a page boundary landing between two rows for the same id drops the second one.
        """
        table = VECTOR_TABLES.get((str(args.get("scope")), str(args.get("storage") or "float32")))
        if table is None or self.corpus_type == "evidence":
            return _deny("DENIED_VECTOR_SCOPE_UNKNOWN", scope=args.get("scope"),
                         storage=args.get("storage"), corpus_type=self.corpus_type)
        column = "file_id" if "file" in table else "line_id"
        clauses: list[str] = []
        params: list[Any] = []
        if args.get("after") is not None:
            clauses.append(f"{column} > ?")
            params.append(int(args["after"]))
        if args.get("profile_key") is not None:
            clauses.append("profile_key = ?")
            params.append(int(args["profile_key"]))
        where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
        limit = max(1, min(int(args.get("limit") or self.id_page_rows_limit()),
                           self.id_page_rows_limit()))
        rows = self.conn.execute(
            f"SELECT DISTINCT {column} FROM {table}{where} ORDER BY {column} LIMIT ?",
            (*params, limit),
        ).fetchall()
        return {"status": "OK", "column": column, "ids": [int(row[0]) for row in rows]}

    # --- typed read operations (ARC-064) ------------------------------------

    def _require_corpus(self, expected: str, op: str) -> None:
        """A lane read on the wrong corpus is a denial, never an empty answer.

        An empty answer here would read as "this corpus holds no such facts", which is a claim about
        data that was never opened â€” the shape ARC-063 refuses for the status surface and the same
        mistake anywhere else.
        """
        if self.corpus_type != expected:
            raise KaizenDenied(
                "DENIED_VECTOR_READ_CORPUS",
                {"op": op, "corpus_type": self.corpus_type, "expected_corpus_type": expected},
                exit_code=2,
            )

    def _status_projection(self, args: dict[str, Any]) -> dict[str, Any]:
        """Bell warnings, the build row, and the maintenance watermark in ONE round trip.

        ARC-063 bars a status read from starting or prolonging a funnel, so the three facts a Q12
        status needs may not cost three requests. The watermark rides the build statement through
        the same LEFT JOIN the caller used to write by hand: ``ensure_shard_schema`` seeds the
        build-control and watermark singletons together on every open, so the two rows are present
        or absent as a pair.
        """
        _require_read_schema(args)
        self._require_corpus("code", "vector/status-projection")
        limit = _read_limit(args, STATUS_WARNING_ROWS)
        warnings = self.conn.execute(_WARNING_PAGE_SQL, (limit,)).fetchall()
        build = self.conn.execute(_BUILD_STATUS_SQL).fetchone()
        applied = None if build is None or build[10] is None else int(build[10])
        return {"status": "OK", "warning_columns": list(WARNING_COLUMNS),
                "build_columns": list(BUILD_STATUS_COLUMNS),
                "warnings": [[_wire(value) for value in row] for row in warnings],
                "build": None if build is None else [_wire(value) for value in build[:10]],
                "applied_revision": applied}

    def _build_state(self, args: dict[str, Any]) -> dict[str, Any]:
        """The build-control singleton, the maintenance watermark, and one calibration row.

        Three singletons rather than three ops because every caller that wants one of them is
        deciding about a build, and a second round trip inside that decision is a second chance for
        the state to move underneath it.
        """
        _require_read_schema(args)
        self._require_corpus("code", "vector/build-state")
        layout = _read_text(args, "storage_layout_id")
        control = self.conn.execute(_BUILD_CONTROL_SQL).fetchone()
        watermark = self.conn.execute(_WATERMARK_SQL).fetchone()
        calibration = (
            self.conn.execute(_CALIBRATION_SQL, (layout,)).fetchone() if layout is not None else None
        )
        return {
            "status": "OK",
            "control_columns": list(BUILD_CONTROL_COLUMNS),
            "calibration_columns": list(CALIBRATION_COLUMNS),
            "control": None if control is None else [_wire(value) for value in control],
            "calibration": None if calibration is None else [_wire(v) for v in calibration],
            "applied_revision": None if watermark is None else int(watermark[0]),
        }

    def _profile_read(self, args: dict[str, Any]) -> dict[str, Any]:
        """One scope's profile rows, each carrying its own payload row count, plus the next free key.

        The filters are the three exact equalities the call sites need, ANDed. The caller names a
        FIELD; this module owns the identifier and the operator, which is what separates a typed
        filter from the free-form ``where`` ARC-064 forbids.

        ``payload_rows`` is a correlated subquery on the profile's own ``storage_type`` rather than a
        COUNT per profile: the sites this replaces paid one extra round trip per profile inside a
        loop, and that N+1 disappears here rather than moving into the funnel.
        """
        _require_read_schema(args)
        self._require_corpus("code", "vector/profile-read")
        scope = _read_text(args, "scope", allowed=VECTOR_SCOPES, required=True)
        clauses: list[str] = []
        params: list[Any] = []
        for field, value in (
            ("profile_key", _read_int(args, "profile_key")),
            ("profile_id", _read_text(args, "profile_id")),
            ("state", _read_text(args, "state", allowed=PROFILE_STATES)),
        ):
            if value is not None:
                clauses.append(_PROFILE_FILTER_SQL[field])
                params.append(value)
        limit = _read_limit(args, PROFILE_ROWS)
        where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
        rows = self.conn.execute(
            f"{_PROFILE_PAGE_SQL[scope]}{where} ORDER BY p.profile_key LIMIT ?",
            (*params, limit),
        ).fetchall()
        # Over the WHOLE table, never the filtered set: this is the key a new profile claims, and a
        # filtered maximum would hand out one that already exists.
        next_key = int(self.conn.execute(_NEXT_PROFILE_KEY_SQL[scope]).fetchone()[0])
        return {"status": "OK", "columns": list(PROFILE_COLUMNS),
                "profiles": [[_wire(value) for value in row] for row in rows],
                "next_profile_key": next_key}

    def _file_status_page(self, args: dict[str, Any]) -> dict[str, Any]:
        """One keyset page of ``code_vector_file_status``, ordered on its own PRIMARY KEY.

        ``vector/id-page`` cannot serve this: it maps only the four vector payload tables, and a
        single-column cursor would drop rows at a page boundary whenever one file carries a status
        row per profile. The cursor is therefore the full ``(profile_key, file_id)`` pair.
        """
        _require_read_schema(args)
        self._require_corpus("code", "vector/file-status-page")
        profile_key = _read_int(args, "profile_key")
        states = _read_text_set(args, "states", FILE_STATUS_STATES, cap=len(FILE_STATUS_STATES))
        cursor = _read_cursor(args, ("int", "int"))
        limit = _read_limit(args, FILE_STATUS_ROWS)
        clauses: list[str] = []
        params: list[Any] = []
        if cursor is not None:
            clauses.append(_FILE_STATUS_CURSOR_SQL)
            params.extend((cursor[0], cursor[0], cursor[1]))
        if profile_key is not None:
            clauses.append("profile_key=?")
            params.append(profile_key)
        if states is not None:
            # The placeholder run comes from the validated list's LENGTH, never from its data.
            clauses.append(f"state IN ({','.join('?' for _ in states)})")
            params.extend(states)
        where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
        rows = self.conn.execute(
            f"{_FILE_STATUS_PAGE_SQL}{where}{_FILE_STATUS_ORDER_SQL}", (*params, limit),
        ).fetchall()
        return {"status": "OK", "columns": list(FILE_STATUS_COLUMNS),
                "rows": [[_wire(value) for value in row] for row in rows]}

    def _integrity_facts(self, args: dict[str, Any]) -> dict[str, Any]:
        """One paged page of a named K1 vector-plane fact.

        The caller names a FACT from a closed vocabulary; the statement, its ordering, and its
        keyset live here. Paging is what makes these usable at corpus scale â€” the legs they replace
        materialised every violating row into one response, which the transport refuses rather than
        truncates once a build covers the repository.
        """
        _require_read_schema(args)
        self._require_corpus("code", "vector/integrity-facts")
        fact = _read_text(args, "fact", allowed=INTEGRITY_FACTS, required=True)
        limit = _read_limit(args, FACT_ROWS)
        if fact == "capacity_projection":
            cursor = _read_cursor(args, ("text",))
            where = f" WHERE {_FACT_CAPACITY_CURSOR}" if cursor else ""
            params: tuple[Any, ...] = (*(cursor or ()), limit)
            sql = f"{_FACT_CAPACITY_SQL}{where}{_FACT_CAPACITY_ORDER}"
        elif fact == "file_status_shape":
            cursor = _read_cursor(args, ("int", "int"))
            where = f" AND {_FACT_FILE_STATUS_CURSOR}" if cursor else ""
            params = (*((cursor[0], cursor[0], cursor[1]) if cursor else ()), limit)
            sql = f"{_FACT_FILE_STATUS_SQL}{where}{_FACT_FILE_STATUS_ORDER}"
        elif fact == "payload_without_status":
            storage = _read_text(args, "storage", allowed=frozenset(STORAGE_SUFFIX), required=True)
            cursor = _read_cursor(args, ("int", "int"))
            where = f" AND {_FACT_PAYLOAD_WITHOUT_STATUS_CURSOR}" if cursor else ""
            params = (*((cursor[0], cursor[0], cursor[1]) if cursor else ()), limit)
            sql = (f"{_FACT_PAYLOAD_WITHOUT_STATUS_SQL[storage]}{where}"
                   f"{_FACT_PAYLOAD_WITHOUT_STATUS_ORDER}")
        else:
            scope = _read_text(args, "scope", allowed=VECTOR_SCOPES, required=True)
            storage = _read_text(args, "storage", allowed=frozenset(STORAGE_SUFFIX), required=True)
            cursor = _read_cursor(args, ("int", "int"))
            where = f" AND {_FACT_TYPED_PAYLOAD_CURSOR[scope]}" if cursor else ""
            params = (storage, STORAGE_WIDTH[storage],
                      *((cursor[0], cursor[0], cursor[1]) if cursor else ()), limit)
            sql = (f"{_FACT_TYPED_PAYLOAD_SQL[(scope, storage)]}{where}"
                   f"{_FACT_TYPED_PAYLOAD_ORDER[scope]}")
        rows = self.conn.execute(sql, params).fetchall()
        return {"status": "OK", "fact": fact, "columns": list(FACT_COLUMNS[fact]),
                "rows": [[_wire(value) for value in row] for row in rows]}

    def _self_smoke(self, args: dict[str, Any]) -> dict[str, Any]:
        """One native cosine self-distance sample from a profile's payload.

        ``vector_distance_cos(vector, vector)`` is the promotion smoke test: a stored vector must be
        at zero distance from itself, or the payload the funnel is about to serve is not what the
        builder wrote. The op returns the NUMBER, never a verdict â€” the tolerance belongs to the
        caller that is deciding whether to promote, and burying it here would hide it.

        ``None`` when the profile holds no payload, which is not a failure: a profile with nothing
        to sample has nothing to contradict.
        """
        _require_read_schema(args)
        self._require_corpus("code", "vector/self-smoke")
        scope = _read_text(args, "scope", allowed=VECTOR_SCOPES, required=True)
        storage = _read_text(args, "storage", allowed=frozenset(STORAGE_SUFFIX), required=True)
        profile_key = _read_int(args, "profile_key", required=True)
        row = self.conn.execute(_SELF_SMOKE_SQL[(scope, storage)], (profile_key,)).fetchone()
        return {"status": "OK",
                "storage": storage,
                "owner_id": None if row is None else int(row[0]),
                "self_distance": None if row is None else float(row[1])}

    def _evidence_chunk_page(self, args: dict[str, Any]) -> dict[str, Any]:
        """One keyset page of ``chunk_embeddings``, optionally narrowed to one embedding model.

        Two orderings, because the two callers need different cursors and a single-column cursor
        over the whole table would stop at the first model boundary. With a model the keyset is
        ``chunk_id`` alone, riding the covering ``(embedding_model, chunk_id)`` index; without one
        it is the pair, so an unfiltered walk crosses every model exactly once.

        Embeddings are omitted unless asked for, and the row cap drops by two orders of magnitude
        when they are: one 4096-dimension float32 vector is about 21.9 KB of base64, so the same
        page size would exceed the frame the transport refuses.
        """
        _require_read_schema(args)
        self._require_corpus("evidence", "vector/evidence-chunk-page")
        model = _read_text(args, "embedding_model")
        vectors = _read_flag(args, "include_embedding")
        limit = _read_limit(args, CHUNK_VECTOR_ROWS if vectors else CHUNK_ROWS)
        clauses: list[str] = ["is_test=0"]
        params: list[Any] = []
        if model is not None:
            clauses.append("embedding_model=?")
            params.append(model)
            cursor = _read_cursor(args, ("text",))
            if cursor is not None:
                clauses.append("chunk_id>?")
                params.append(cursor[0])
            order = _CHUNK_MODEL_ORDER
        else:
            cursor = _read_cursor(args, ("text", "text"))
            if cursor is not None:
                clauses.append("(embedding_model>? OR (embedding_model=? AND chunk_id>?))")
                params.extend((cursor[0], cursor[0], cursor[1]))
            order = _CHUNK_ALL_ORDER
        where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
        rows = self.conn.execute(
            f"{_CHUNK_PAGE_SQL[vectors]}{where}{order}", (*params, limit),
        ).fetchall()
        columns = (*CHUNK_COLUMNS, "embedding") if vectors else CHUNK_COLUMNS
        return {"status": "OK", "columns": list(columns),
                "chunks": [[_wire(value) for value in row] for row in rows]}

    def _evidence_chunk_read(self, args: dict[str, Any]) -> dict[str, Any]:
        """Every indexed row for a bounded set of chunk ids, across models.

        The id set bounds the REQUEST, which ARC-064 caps alongside the response; a larger set is
        refused here and batched by the client rather than encoded into a frame the transport would
        replace with PAYLOAD_TOO_LARGE.
        """
        _require_read_schema(args)
        self._require_corpus("evidence", "vector/evidence-chunk-read")
        chunk_ids = _read_id_set(args, "chunk_ids", cap=CHUNK_ID_REQUEST_ROWS)
        vectors = _read_flag(args, "include_embedding")
        # The placeholder run comes from the validated set's LENGTH, never from its data.
        placeholders = ",".join("?" for _ in chunk_ids)
        rows = self.conn.execute(
            f"{_CHUNK_PAGE_SQL[vectors]} WHERE is_test=0 AND chunk_id IN ({placeholders}) "
            "ORDER BY chunk_id,embedding_model",
            chunk_ids,
        ).fetchall()
        columns = (*CHUNK_COLUMNS, "embedding") if vectors else CHUNK_COLUMNS
        return {"status": "OK", "columns": list(columns),
                "chunks": [[_wire(value) for value in row] for row in rows]}

    def _test_run_read(self, args: dict[str, Any]) -> dict[str, Any]:
        """Read one retained run without accepting a table name, projection, filter, or SQL."""

        from .test_data_store import TestDataError, read_test_run, validate_run_id

        _require_read_schema(args)
        extras = set(args) - {"schema", "run_id"}
        if extras:
            return _deny("DENIED_VECTOR_TEST_FIELD", fields=sorted(extras))
        run_id = _read_text(args, "run_id", required=True, max_length=22)
        try:
            validate_run_id(run_id)
        except TestDataError:
            raise _read_field("run_id", "Gregorian UTC yyyyMMddTHHmmssffffffZ", run_id)
        rows = []
        for source in read_test_run(self.conn, run_id=run_id):
            row = dict(source)
            blob = row.pop("payload_blob")
            row["payload_blob_b64"] = None if blob is None else encode_blob(bytes(blob))
            rows.append(row)
        return {"status": "OK", "rows": rows}

    def _transaction(self, apply: Any) -> dict[str, Any]:
        """One BEGIN IMMEDIATE...COMMIT around ``apply``, with one shared rollback path."""
        self.conn.execute("BEGIN IMMEDIATE")
        try:
            result = apply() or {}
            self.conn.execute("COMMIT")
        except Exception:
            try:
                self.conn.execute("ROLLBACK")
            except Exception:
                pass
            raise
        return {"status": "OK", **result}

    def _expect(self, sql: str, params: tuple[Any, ...], name: str, *, rows: int = 1,
                **facts: Any) -> None:
        """Test one typed precondition inside the open transaction."""
        observed = len(self.conn.execute(sql, params).fetchall())
        if observed != rows:
            raise _precondition(name, expected_rows=rows, observed_rows=observed, **facts)

    def _test_append(self, args: dict[str, Any]) -> dict[str, Any]:
        """Append one retained test row through an exact, identifier-free field set."""
        from .test_data_store import _build_test_row, append_vector_test_row

        _require_mutation_schema(args)
        allowed = {
            "schema",
            "run_id",
            "sequence_no",
            "record_kind",
            "datum_kind",
            "datum_key",
            "producer",
            "payload_json",
            "payload_blob_b64",
            "created_at",
        }
        extras = set(args) - allowed
        if extras:
            return _deny("DENIED_VECTOR_TEST_FIELD", fields=sorted(extras))
        encoded_blob = args.get("payload_blob_b64")
        blob = None if encoded_blob is None else decode_blob(str(encoded_blob))
        prepared = _build_test_row(
            run_id=str(args.get("run_id") or ""),
            sequence_no=args.get("sequence_no"),
            record_kind=str(args.get("record_kind") or ""),
            store_kind="vector",
            corpus_id=self.corpus_id,
            datum_kind=str(args.get("datum_kind") or ""),
            datum_key=str(args.get("datum_key") or ""),
            producer=str(args.get("producer") or ""),
            payload_json=args.get("payload_json"),
            payload_blob=blob,
            created_at=args.get("created_at"),
        )
        stamped_at = str(prepared[13])

        def apply() -> dict[str, Any]:
            row = append_vector_test_row(
                self.conn,
                corpus_id=self.corpus_id,
                run_id=str(args.get("run_id") or ""),
                sequence_no=args.get("sequence_no"),
                record_kind=str(args.get("record_kind") or ""),
                datum_kind=str(args.get("datum_kind") or ""),
                datum_key=str(args.get("datum_key") or ""),
                producer=str(args.get("producer") or ""),
                payload_json=args.get("payload_json"),
                payload_blob=blob,
                created_at=stamped_at,
            )
            row.pop("payload_blob", None)
            return {"row": row}

        return self._transaction(apply)
