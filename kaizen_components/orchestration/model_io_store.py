"""Atomic plaintext model-I/O occurrences and append-only delivery-state events."""

from __future__ import annotations

import uuid
from collections.abc import Callable
from typing import Any

from ..denials import KaizenDenied
from ..schemas.validator import validate_model_io_event_body
from .model_io_events import append_event, build_event_body, load_creation_body, validate_exact_replay
from .model_io_protocol import (
    CHUNK_BYTES,
    INBOUND_BOUNDARIES,
    MAX_CHUNKS,
    MODEL_IO_ENTRY_METADATA_COLUMNS,
    MODEL_IO_ENTRY_METADATA_SELECT,
    MODEL_IO_ENTRY_SELECT,
    OUTBOUND_BOUNDARIES,
    conditional_event_metadata,
    entry_from_row,
    event_source,
    make_ack,
    require_identifier,
    validate_occurrence_shape,
    validate_payload,
)


def _deny(code: str, field: str, reason: str) -> None:
    """Raise a model-I/O denial without including exact payload content."""
    raise KaizenDenied(
        code,
        {"field": field, "reason": reason, "required_action": "reject the boundary without provider delivery"},
        exit_code=2,
    )


class ModelIOStore:
    """Persist D15 occurrences and transitions through injectable atomic DB primitives.

    Defaults use :mod:`kaizen_components.db`; tests may inject compatible ``write_tx`` and
    ``read_retry`` callables. Every successful creation/transition returns an exact ACK only after the
    row and correlated event commit together. Failures return no ACK and never expose payload bytes.
    """

    def __init__(
        self,
        *,
        write_tx: Callable[[Callable[[Any, int], Any]], Any] | None = None,
        read_retry: Callable[[Callable[[Any], Any]], Any] | None = None,
        ensure_schema: Callable[[], None] | None = None,
        clock: Callable[[], str] | None = None,
        event_id_factory: Callable[[], str] | None = None,
    ) -> None:
        """Bind transaction/read/schema/time/event-ID providers; omitted providers use Kaizen DB defaults."""
        db_module = None
        if any(provider is None for provider in (write_tx, read_retry, ensure_schema, clock, event_id_factory)):
            from .. import db as db_module
        self._write_tx = write_tx if write_tx is not None else db_module.write_tx
        self._read_retry = read_retry if read_retry is not None else db_module.read_retry
        self._ensure_schema = ensure_schema if ensure_schema is not None else db_module.ensure_schema
        self._clock = clock if clock is not None else db_module.now
        self._event_id_factory = event_id_factory if event_id_factory is not None else (lambda: db_module.new_id("ae"))
    def prepare_outbound(
        self,
        *,
        session_id: str,
        agent_run_id: str,
        source_event_id: str,
        boundary_kind: str,
        payload: bytes | bytearray | memoryview,
        turn_id: str | None = None,
        context_sha256: str | None = None,
        source_revision_id: str | None = None,
        expected_payload_sha256: str | None = None,
        expected_payload_bytes: int | None = None,
    ) -> dict[str, Any]:
        """Atomically create or exactly replay one outbound ``prepared`` occurrence before delivery."""
        if boundary_kind not in OUTBOUND_BOUNDARIES:
            _deny("DENIED_MODEL_IO_BOUNDARY", "boundary_kind", "not an outbound D15 boundary")
        return self._create(
            session_id=session_id,
            agent_run_id=agent_run_id,
            source_event_id=source_event_id,
            direction="outbound",
            boundary_kind=boundary_kind,
            payload_format="sdk-json-v1",
            delivery_state="prepared",
            payload=payload,
            turn_id=turn_id,
            context_sha256=context_sha256,
            source_revision_id=source_revision_id,
            expected_payload_sha256=expected_payload_sha256,
            expected_payload_bytes=expected_payload_bytes,
        )
    def commit_inbound(
        self,
        *,
        session_id: str,
        agent_run_id: str,
        source_event_id: str,
        boundary_kind: str,
        payload: bytes | bytearray | memoryview,
        turn_id: str | None = None,
        expected_payload_sha256: str | None = None,
        expected_payload_bytes: int | None = None,
    ) -> dict[str, Any]:
        """Atomically create or exactly replay one terminal inbound occurrence before ACK/publication."""
        if boundary_kind not in INBOUND_BOUNDARIES:
            _deny("DENIED_MODEL_IO_BOUNDARY", "boundary_kind", "not an inbound D15 boundary")
        return self._create(
            session_id=session_id,
            agent_run_id=agent_run_id,
            source_event_id=source_event_id,
            direction="inbound",
            boundary_kind=boundary_kind,
            payload_format="sdk-json-v1",
            delivery_state="committed",
            payload=payload,
            turn_id=turn_id,
            expected_payload_sha256=expected_payload_sha256,
            expected_payload_bytes=expected_payload_bytes,
        )
    def record_revision(
        self,
        *,
        session_id: str,
        agent_run_id: str,
        source_event_id: str,
        payload: bytes | bytearray | memoryview,
        revises_model_io_id: str,
        turn_id: str | None = None,
        expected_payload_sha256: str | None = None,
        expected_payload_bytes: int | None = None,
    ) -> dict[str, Any]:
        """Atomically record one immutable user revision; its reason remains only inside the exact BLOB."""
        return self._create(
            session_id=session_id,
            agent_run_id=agent_run_id,
            source_event_id=source_event_id,
            direction="internal",
            boundary_kind="revision",
            payload_format="revision-json-v1",
            delivery_state="recorded",
            payload=payload,
            turn_id=turn_id,
            revises_model_io_id=revises_model_io_id,
            expected_payload_sha256=expected_payload_sha256,
            expected_payload_bytes=expected_payload_bytes,
        )
    def transition_outbound(
        self, *, model_io_id: str, delivery_state: str, transition_source_id: str,
    ) -> dict[str, Any]:
        """Atomically advance an outbound row and append its deterministic immutable transition event."""
        model_io_id = require_identifier(model_io_id, "model_io_id")
        transition_source_id = require_identifier(transition_source_id, "transition_source_id")
        return self._write(lambda conn, _attempt: self._transition_conn(
            conn, model_io_id, delivery_state, transition_source_id,
        ))
    def recover_stranded(self, *, agent_run_id: str, recovery_source_id: str) -> list[dict[str, Any]]:
        """Mark every stranded outbound ``prepared``/``accepted`` row uncertain without resending it."""
        agent_run_id = require_identifier(agent_run_id, "agent_run_id")
        recovery_source_id = require_identifier(recovery_source_id, "recovery_source_id")

        def op(conn: Any, _attempt: int) -> list[dict[str, Any]]:
            """Transition every currently stranded row on the shared recovery transaction."""
            rows = conn.execute(
                f"SELECT {MODEL_IO_ENTRY_SELECT} FROM model_io_entries WHERE agent_run_id = ? "
                "AND direction = 'outbound' AND delivery_state IN ('prepared', 'accepted') "
                "AND EXISTS (SELECT 1 FROM agent_runs WHERE id = model_io_entries.agent_run_id AND is_test = 0) "
                "ORDER BY created_at, id",
                (agent_run_id,),
            ).fetchall()
            return [
                self._transition_conn(conn, row[0], "uncertain", f"{recovery_source_id}:{row[0]}")
                for row in rows
            ]

        return self._write(op)
    def get(self, model_io_id: str) -> dict[str, Any] | None:
        """Read one exact occurrence, including plaintext payload bytes, after the schema write gate passes."""
        self._ensure_schema()
        model_io_id = require_identifier(model_io_id, "model_io_id")
        return self._read_retry(lambda conn: entry_from_row(conn.execute(
            f"SELECT {MODEL_IO_ENTRY_SELECT} FROM model_io_entries WHERE id = ? "
            "AND EXISTS (SELECT 1 FROM agent_runs WHERE id = model_io_entries.agent_run_id AND is_test = 0)",
            (model_io_id,),
        ).fetchone()))
    def list_entries(
        self, agent_run_id: str, *, after_id: str | None = None, limit: int = 500,
    ) -> list[dict[str, Any]]:
        """Read a bounded ``(created_at,id)`` page with exact payload bytes for authoritative history."""
        self._ensure_schema()
        agent_run_id = require_identifier(agent_run_id, "agent_run_id")
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 1000:
            _deny("DENIED_MODEL_IO_LIMIT", "limit", "must be an integer from 1 through 1000")

        def read(conn: Any) -> list[tuple[Any, ...]]:
            """Resolve and apply the stable cursor on one read connection."""
            if after_id is None:
                return conn.execute(
                    f"SELECT {MODEL_IO_ENTRY_SELECT} FROM model_io_entries WHERE agent_run_id = ? "
                    "AND EXISTS (SELECT 1 FROM agent_runs WHERE id = model_io_entries.agent_run_id AND is_test = 0) "
                    "ORDER BY created_at, id LIMIT ?",
                    (agent_run_id, limit),
                ).fetchall()
            cursor_id = require_identifier(after_id, "after_id")
            cursor = conn.execute(
                "SELECT created_at,id FROM model_io_entries WHERE id = ? AND agent_run_id = ? "
                "AND EXISTS (SELECT 1 FROM agent_runs WHERE id = model_io_entries.agent_run_id AND is_test = 0)",
                (cursor_id, agent_run_id),
            ).fetchone()
            if cursor is None:
                _deny("DENIED_MODEL_IO_CURSOR", "after_id", "cursor is absent from the requested run")
            return conn.execute(
                f"SELECT {MODEL_IO_ENTRY_SELECT} FROM model_io_entries WHERE agent_run_id = ? "
                "AND EXISTS (SELECT 1 FROM agent_runs WHERE id = model_io_entries.agent_run_id AND is_test = 0) "
                "AND (created_at > ? OR (created_at = ? AND id > ?)) ORDER BY created_at, id LIMIT ?",
                (agent_run_id, cursor[0], cursor[0], cursor[1], limit),
            ).fetchall()

        return [entry_from_row(row) for row in self._read_retry(read)]  # type: ignore[misc]
    def list_entry_metadata(
        self, agent_run_id: str, *, after_id: str | None = None, limit: int = 100,
    ) -> list[dict[str, Any]]:
        """Read a bounded occurrence page without loading exact payload BLOBs into the transport path."""
        self._ensure_schema()
        agent_run_id = require_identifier(agent_run_id, "agent_run_id")
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 100:
            _deny("DENIED_MODEL_IO_LIMIT", "limit", "must be an integer from 1 through 100")

        def read(conn: Any) -> list[tuple[Any, ...]]:
            """Resolve the stable occurrence cursor while projecting metadata only."""
            if after_id is None:
                return conn.execute(
                    f"SELECT {MODEL_IO_ENTRY_METADATA_SELECT} FROM model_io_entries WHERE agent_run_id = ? "
                    "AND EXISTS (SELECT 1 FROM agent_runs WHERE id = model_io_entries.agent_run_id AND is_test = 0) "
                    "ORDER BY created_at, id LIMIT ?",
                    (agent_run_id, limit),
                ).fetchall()
            cursor_id = require_identifier(after_id, "after_id")
            cursor = conn.execute(
                "SELECT created_at,id FROM model_io_entries WHERE id = ? AND agent_run_id = ? "
                "AND EXISTS (SELECT 1 FROM agent_runs WHERE id = model_io_entries.agent_run_id AND is_test = 0)",
                (cursor_id, agent_run_id),
            ).fetchone()
            if cursor is None:
                _deny("DENIED_MODEL_IO_CURSOR", "after_id", "cursor is absent from the requested run")
            return conn.execute(
                f"SELECT {MODEL_IO_ENTRY_METADATA_SELECT} FROM model_io_entries WHERE agent_run_id = ? "
                "AND EXISTS (SELECT 1 FROM agent_runs WHERE id = model_io_entries.agent_run_id AND is_test = 0) "
                "AND (created_at > ? OR (created_at = ? AND id > ?)) ORDER BY created_at, id LIMIT ?",
                (agent_run_id, cursor[0], cursor[0], cursor[1], limit),
            ).fetchall()

        return [dict(zip(MODEL_IO_ENTRY_METADATA_COLUMNS, row, strict=True)) for row in self._read_retry(read)]
    def read_payload_chunk(self, agent_run_id: str, model_io_id: str, index: int) -> dict[str, Any]:
        """Read one canonical 192 KiB payload slice without materializing the complete BLOB."""
        self._ensure_schema()
        run_id = require_identifier(agent_run_id, "agent_run_id")
        occurrence_id = require_identifier(model_io_id, "model_io_id")
        if isinstance(index, bool) or not isinstance(index, int) or not 0 <= index < MAX_CHUNKS:
            _deny("DENIED_MODEL_IO_CHUNK_ORDER", "index", "chunk index is outside the canonical range")

        def read(conn: Any) -> tuple[Any, ...] | None:
            """Use SQLite BLOB slicing so one history response remains below the loopback frame ceiling."""
            return conn.execute(
                f"SELECT {MODEL_IO_ENTRY_METADATA_SELECT}, substr(payload, ?, ?) "
                "FROM model_io_entries WHERE id = ? AND agent_run_id = ? "
                "AND EXISTS (SELECT 1 FROM agent_runs WHERE id = model_io_entries.agent_run_id AND is_test = 0)",
                (index * CHUNK_BYTES + 1, CHUNK_BYTES, occurrence_id, run_id),
            ).fetchone()

        row = self._read_retry(read)
        if row is None:
            _deny("DENIED_MODEL_IO_NOT_FOUND", "model_io_id", "occurrence is absent from the requested run")
        metadata = dict(zip(MODEL_IO_ENTRY_METADATA_COLUMNS, row[:-1], strict=True))
        payload_bytes = metadata["payload_bytes"]
        if isinstance(payload_bytes, bool) or not isinstance(payload_bytes, int) or not 0 <= payload_bytes <= 32 * 1024 * 1024:
            _deny("DENIED_MODEL_IO_PAYLOAD_SIZE", "payload_bytes", "stored payload metadata is invalid")
        count = max(1, (payload_bytes + CHUNK_BYTES - 1) // CHUNK_BYTES)
        if index >= count:
            _deny("DENIED_MODEL_IO_CHUNK_ORDER", "index", "chunk index exceeds the canonical count")
        part = row[-1]
        if not isinstance(part, (bytes, bytearray, memoryview)):
            _deny("DENIED_MODEL_IO_PAYLOAD_TYPE", "payload", "stored payload is not a BLOB")
        exact = bytes(part)
        expected = CHUNK_BYTES if index < count - 1 else payload_bytes - index * CHUNK_BYTES
        if len(exact) != expected:
            _deny("DENIED_MODEL_IO_CHUNK_SIZE", "payload", "stored payload slice length is inconsistent")
        return {"entry": metadata, "index": index, "count": count, "payload": exact}
    def _create(
        self,
        *,
        session_id: str,
        agent_run_id: str,
        source_event_id: str,
        direction: str,
        boundary_kind: str,
        payload_format: str,
        delivery_state: str,
        payload: bytes | bytearray | memoryview,
        turn_id: str | None = None,
        context_sha256: str | None = None,
        source_revision_id: str | None = None,
        revises_model_io_id: str | None = None,
        expected_payload_sha256: str | None = None,
        expected_payload_bytes: int | None = None,
    ) -> dict[str, Any]:
        """Validate one occurrence then insert its row and creation event in the same retried transaction."""
        session_id = require_identifier(session_id, "session_id")
        agent_run_id = require_identifier(agent_run_id, "agent_run_id")
        source_event_id = require_identifier(source_event_id, "source_event_id")
        if turn_id is not None:
            require_identifier(turn_id, "turn_id")
        exact, digest, size = validate_payload(
            payload,
            expected_payload_sha256=expected_payload_sha256,
            expected_payload_bytes=expected_payload_bytes,
        )
        validate_occurrence_shape(direction, boundary_kind, payload_format, delivery_state)
        conditional = conditional_event_metadata(
            direction=direction,
            boundary_kind=boundary_kind,
            context_sha256=context_sha256,
            source_revision_id=source_revision_id,
            revises_model_io_id=revises_model_io_id,
        )
        if boundary_kind == "query_configuration" and conditional["context_sha256"] != digest:
            _deny(
                "DENIED_MODEL_IO_CONTEXT_MANIFEST",
                "context_sha256",
                "must hash the exact canonical query_configuration payload bytes",
            )

        def op(conn: Any, _attempt: int) -> dict[str, Any]:
            """Create or exactly replay the occurrence on one atomic write connection."""
            self._validate_parents(conn, session_id, agent_run_id)
            self._validate_revision_reference(conn, session_id, conditional)
            existing = entry_from_row(conn.execute(
                f"SELECT {MODEL_IO_ENTRY_SELECT} FROM model_io_entries "
                "WHERE agent_run_id = ? AND source_event_id = ? "
                "AND EXISTS (SELECT 1 FROM agent_runs WHERE id = model_io_entries.agent_run_id AND is_test = 0)",
                (agent_run_id, source_event_id),
            ).fetchone())
            if existing is not None:
                validate_exact_replay(
                    conn,
                    existing,
                    session_id=session_id,
                    turn_id=turn_id,
                    direction=direction,
                    boundary_kind=boundary_kind,
                    payload_format=payload_format,
                    payload=exact,
                    payload_sha256=digest,
                    payload_bytes=size,
                    initial_state=delivery_state,
                    conditional=conditional,
                )
                return self._ack(existing)

            model_io_id = f"mio_{uuid.uuid4()}"
            event_id = self._event_id_factory()
            created_at = self._clock()
            body = build_event_body(
                model_io_id=model_io_id,
                direction=direction,
                boundary_kind=boundary_kind,
                payload_bytes=size,
                payload_sha256=digest,
                previous_delivery_state=None,
                delivery_state=delivery_state,
                conditional=conditional,
            )
            conn.execute(
                "INSERT INTO model_io_entries "
                "(id,created_at,session_id,agent_run_id,created_event_id,turn_id,source_event_id,direction,"
                "boundary_kind,payload_format,payload,payload_sha256,payload_bytes,delivery_state) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    model_io_id, created_at, session_id, agent_run_id, event_id, turn_id, source_event_id,
                    direction, boundary_kind, payload_format, exact, digest, size, delivery_state,
                ),
            )
            append_event(
                conn,
                event_id=event_id,
                created_at=created_at,
                agent_run_id=agent_run_id,
                source_event_id=event_source("create", agent_run_id, source_event_id),
                model_io_id=model_io_id,
                body=body,
            )
            return make_ack(model_io_id, digest, size, delivery_state)

        return self._write(op)
    def _transition_conn(
        self,
        conn: Any,
        model_io_id: str,
        delivery_state: str,
        transition_source_id: str,
    ) -> dict[str, Any]:
        """Apply one transition on an open write connection, enabling atomic batch recovery."""
        current = entry_from_row(conn.execute(
            f"SELECT {MODEL_IO_ENTRY_SELECT} FROM model_io_entries WHERE id = ? "
            "AND EXISTS (SELECT 1 FROM agent_runs WHERE id = model_io_entries.agent_run_id AND is_test = 0)",
            (model_io_id,),
        ).fetchone())
        if current is None:
            _deny("DENIED_MODEL_IO_NOT_FOUND", "model_io_id", "occurrence does not exist")
        assert current is not None
        if current["direction"] != "outbound":
            _deny("DENIED_MODEL_IO_TRANSITION", "direction", "only outbound occurrences can transition")
        creation_body = load_creation_body(conn, current)
        conditional = {key: value for key, value in creation_body.items() if key not in {
            "model_io_id", "direction", "boundary_kind", "payload_bytes", "payload_sha256",
            "previous_delivery_state", "delivery_state",
        }}
        event_source_id = event_source("transition", current["agent_run_id"], transition_source_id)
        existing_event = conn.execute(
            "SELECT correlation_id, body FROM agent_events "
            "WHERE agent_run_id = ? AND source_event_id = ? "
            "AND EXISTS (SELECT 1 FROM agent_runs r "
            "WHERE r.id = agent_events.agent_run_id AND r.is_test = 0)",
            (current["agent_run_id"], event_source_id),
        ).fetchone()
        if existing_event is not None:
            body = validate_model_io_event_body(existing_event[1])
            immutable = {
                "model_io_id": model_io_id,
                "direction": current["direction"],
                "boundary_kind": current["boundary_kind"],
                "payload_bytes": current["payload_bytes"],
                "payload_sha256": current["payload_sha256"],
                **conditional,
            }
            if (
                existing_event[0] != model_io_id
                or body["delivery_state"] != delivery_state
                or any(body.get(key) != value for key, value in immutable.items())
                or {key: value for key, value in body.items() if key not in {
                    "previous_delivery_state", "delivery_state",
                }} != immutable
            ):
                _deny("DENIED_MODEL_IO_REPLAY_MISMATCH", "transition_source_id", "transition retry metadata changed")
            return make_ack(
                model_io_id,
                current["payload_sha256"],
                current["payload_bytes"],
                delivery_state,
            )

        previous = current["delivery_state"]
        validate_occurrence_shape(
            current["direction"],
            current["boundary_kind"],
            current["payload_format"],
            delivery_state,
            previous_delivery_state=previous,
        )
        body = build_event_body(
            model_io_id=model_io_id,
            direction=current["direction"],
            boundary_kind=current["boundary_kind"],
            payload_bytes=current["payload_bytes"],
            payload_sha256=current["payload_sha256"],
            previous_delivery_state=previous,
            delivery_state=delivery_state,
            conditional=conditional,
        )
        conn.execute(
            "UPDATE model_io_entries SET delivery_state = ? WHERE id = ? "
            "AND EXISTS (SELECT 1 FROM agent_runs WHERE id = model_io_entries.agent_run_id AND is_test = 0)",
            (delivery_state, model_io_id),
        )
        append_event(
            conn,
            event_id=self._event_id_factory(),
            created_at=self._clock(),
            agent_run_id=current["agent_run_id"],
            source_event_id=event_source_id,
            model_io_id=model_io_id,
            body=body,
        )
        return make_ack(model_io_id, current["payload_sha256"], current["payload_bytes"], delivery_state)
    def _validate_parents(self, conn: Any, session_id: str, agent_run_id: str) -> None:
        """Require both logical parents and a matching run-to-session correlation before insertion."""
        if conn.execute(
            "SELECT 1 FROM agent_sessions WHERE id = ? AND is_test = 0",
            (session_id,),
        ).fetchone() is None:
            _deny("DENIED_MODEL_IO_REFERENCE", "session_id", "session does not exist")
        run = conn.execute(
            "SELECT session_id FROM agent_runs WHERE id = ? AND is_test = 0",
            (agent_run_id,),
        ).fetchone()
        if run is None:
            _deny("DENIED_MODEL_IO_REFERENCE", "agent_run_id", "run does not exist")
        if run[0] != session_id:
            _deny("DENIED_MODEL_IO_REFERENCE", "agent_run_id", "run is not bound to the exact session")
    def _validate_revision_reference(self, conn: Any, session_id: str, conditional: dict[str, Any]) -> None:
        """Require revision links to resolve within the same session and selection links to terminal revisions."""
        reference = conditional.get("revises_model_io_id")
        if reference is not None:
            row = conn.execute(
                "SELECT session_id FROM model_io_entries WHERE id = ? "
                "AND EXISTS (SELECT 1 FROM agent_runs WHERE id = model_io_entries.agent_run_id AND is_test = 0)",
                (reference,),
            ).fetchone()
            if row is None or row[0] != session_id:
                _deny("DENIED_MODEL_IO_REVISION_REFERENCE", "revises_model_io_id", "must reference the same session")
        source = conditional.get("source_revision_id")
        if source is not None:
            row = conn.execute(
                "SELECT session_id,direction,boundary_kind,delivery_state FROM model_io_entries WHERE id = ? "
                "AND EXISTS (SELECT 1 FROM agent_runs WHERE id = model_io_entries.agent_run_id AND is_test = 0)",
                (source,),
            ).fetchone()
            if row != (session_id, "internal", "revision", "recorded"):
                _deny("DENIED_MODEL_IO_REVISION_REFERENCE", "source_revision_id", "must select a same-session recorded revision")
    def _ack(self, entry: dict[str, Any]) -> dict[str, Any]:
        """Project one stored row onto the exact ACK contract without payload bytes."""
        return make_ack(entry["id"], entry["payload_sha256"], entry["payload_bytes"], entry["delivery_state"])
    def _write(self, operation: Callable[[Any, int], Any]) -> Any:
        """Run one atomic store operation and normalize non-model DB faults to the persistence denial."""
        try:
            return self._write_tx(operation)
        except KaizenDenied as error:
            if error.code.startswith("DENIED_MODEL_IO_"):
                raise
            raise KaizenDenied(
                "DENIED_MODEL_IO_PERSISTENCE",
                {"cause_code": error.code, "required_action": "persist successfully before provider delivery"},
                exit_code=1,
            ) from error
        except Exception as error:
            raise KaizenDenied(
                "DENIED_MODEL_IO_PERSISTENCE",
                {"error_type": type(error).__name__, "required_action": "persist successfully before provider delivery"},
                exit_code=1,
            ) from error
