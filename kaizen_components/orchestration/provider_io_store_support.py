"""Atomic exact-byte storage and replay projection for provider-visible capture."""

from __future__ import annotations

import base64
import hashlib
import json
from typing import Any, Mapping, NoReturn

from .. import db
from ..denials import KaizenDenied
from ..hashing import utc_text_hash
from ..redaction import assert_redacted
from .provider_io_protocol import PROVIDER_CHUNK_BYTES

_SELECT = (
    "id,created_at,session_id,agent_run_id,created_event_id,projected_event_id,"
    "ingress_event_id,transport_id,provider,vendor_session_root_id,vendor_thread_id,"
    "vendor_turn_id,source_event_id,source_sequence,source_timestamp,capture_kind,"
    "visibility,display_text,supersedes_provider_io_id,payload_format,payload,payload_sha256,payload_bytes"
)
_QUALIFIED_SELECT = ",".join(f"p.{column}" for column in _SELECT.split(","))
_TEXT_KINDS = frozenset({"user_prompt", "assistant_message", "assistant_final"})
_PROJECTION_PLACEHOLDER = "[provider-visible content retained in exact capture]"

_AGENT_EVENT_SELECT = (
    "id,created_at,agent_run_id,sequence_no,source_event_id,correlation_id,event_kind,"
    "marker,code,name,status_message,summary,body,content_hash"
)


def _capture_implementation():
    from .provider_io_persistence import record_capture

    return record_capture


def _deny(code: str, action: str, **details: Any) -> NoReturn:
    return _capture_implementation()._deny(code, action, **details)


def _row_dict(row: tuple[Any, ...]) -> dict[str, Any]:
    return _capture_implementation()._row_dict(row)


def _ack(entry: Mapping[str, Any], *, deduplicated: bool) -> dict[str, Any]:
    return _capture_implementation()._ack(entry, deduplicated=deduplicated)


def _pair_ack(*args: Any, **kwargs: Any) -> dict[str, Any]:
    return _capture_implementation()._pair_ack(*args, **kwargs)


def _existing_rows(conn: Any, event: Mapping[str, Any]) -> list[dict[str, Any]]:
    return _capture_implementation()._existing_rows(conn, event)


def _replay_matches(*args: Any, **kwargs: Any) -> bool:
    return _capture_implementation()._replay_matches(*args, **kwargs)


def _record_in_tx(*args: Any, **kwargs: Any) -> dict[str, Any]:
    return _capture_implementation()._record_in_tx(*args, **kwargs)


class ProviderIOStore:
    """Persist one provider occurrence and its two event projections in one write transaction."""

    @staticmethod
    def _existing_pair(
        conn: Any,
        pair: Mapping[str, Any],
        *,
        occurrence_payload: bytes | None,
        gap_payload: bytes | None,
    ) -> tuple[dict[str, Any], dict[str, Any]] | None:
        occurrence_rows = _existing_rows(conn, pair["occurrence_event"])
        gap_rows = _existing_rows(conn, pair["gap_event"])
        if not occurrence_rows and not gap_rows:
            return None
        if len(occurrence_rows) != 1 or len(gap_rows) != 1:
            _deny(
                "DENIED_PROVIDER_IO_PAIR_REPLAY_MISMATCH",
                "retry an atomic hook pair only with both exact original members",
            )
        occurrence, gap = occurrence_rows[0], gap_rows[0]
        if not _replay_matches(
            conn,
            occurrence,
            pair["occurrence_event"],
            payload_sha256=str(pair["occurrence_payload_sha256"]),
            payload_bytes=int(pair["occurrence_payload_bytes"]),
            payload=occurrence_payload,
        ) or not _replay_matches(
            conn,
            gap,
            pair["gap_event"],
            payload_sha256=str(pair["gap_payload_sha256"]),
            payload_bytes=int(pair["gap_payload_bytes"]),
            payload=gap_payload,
        ) or occurrence["session_id"] != gap["session_id"] \
                or occurrence["agent_run_id"] != gap["agent_run_id"]:
            _deny(
                "DENIED_PROVIDER_IO_PAIR_REPLAY_MISMATCH",
                "retry an atomic hook pair only with both exact original members",
            )
        return occurrence, gap

    def replay_pair_ack(self, pair: Mapping[str, Any]) -> dict[str, Any] | None:
        """Return one exact committed pair ACK before chunk assembly."""

        def read(conn: Any) -> dict[str, Any] | None:
            existing = self._existing_pair(
                conn,
                pair,
                occurrence_payload=None,
                gap_payload=None,
            )
            if existing is None:
                return None
            return _pair_ack(
                existing[0],
                existing[1],
                pair_id=str(pair["pair_id"]),
                deduplicated=True,
            )

        return db.read_retry(read)

    def replay_ack(
        self,
        event: Mapping[str, Any],
        *,
        payload_sha256: str,
        payload_bytes: int,
    ) -> dict[str, Any] | None:
        """Return an exact committed replay ACK before chunk assembly, or deny a mismatched replay."""

        def read(conn: Any) -> dict[str, Any] | None:
            rows = _existing_rows(conn, event)
            if not rows:
                return None
            if len(rows) != 1 or not _replay_matches(
                conn, rows[0], event,
                payload_sha256=payload_sha256, payload_bytes=payload_bytes, payload=None,
            ):
                _deny(
                    "DENIED_PROVIDER_IO_REPLAY_MISMATCH",
                    "reuse an ingress/source event id only for the exact original provider occurrence",
                )
            return _ack(rows[0], deduplicated=True)

        return db.read_retry(read)

    def record(
        self,
        event: Mapping[str, Any],
        payload: bytes,
        *,
        session_id: str,
        agent_run_id: str,
    ) -> dict[str, Any]:
        """Commit exact bytes, safe metadata, and semantic projection; return only after COMMIT."""

        payload = bytes(payload)
        provider_io_id = db.new_id("pio")
        created_event_id = db.new_id("ae")
        projected_event_id = db.new_id("ae")
        created_at = db.now()

        def op(conn: Any, _attempt: int) -> dict[str, Any]:
            return _record_in_tx(
                conn, event, payload,
                session_id=session_id,
                agent_run_id=agent_run_id,
                provider_io_id=provider_io_id,
                created_event_id=created_event_id,
                projected_event_id=projected_event_id,
                created_at=created_at,
            )

        return db.write_tx(op)

    def record_pair(
        self,
        pair: Mapping[str, Any],
        occurrence_payload: bytes,
        gap_payload: bytes,
        *,
        session_id: str,
        agent_run_id: str,
    ) -> dict[str, Any]:
        """Commit one hook occurrence and its mandatory gap with one Turso COMMIT."""

        occurrence_raw, gap_raw = bytes(occurrence_payload), bytes(gap_payload)
        if len(occurrence_raw) != pair["occurrence_payload_bytes"] \
                or hashlib.sha256(occurrence_raw).hexdigest() != pair["occurrence_payload_sha256"] \
                or len(gap_raw) != pair["gap_payload_bytes"] \
                or hashlib.sha256(gap_raw).hexdigest() != pair["gap_payload_sha256"]:
            _deny(
                "DENIED_PROVIDER_EVENT_HASH_MISMATCH",
                "both assembled pair members must match their declared byte identities",
            )
        occurrence_ids = (db.new_id("pio"), db.new_id("ae"), db.new_id("ae"))
        gap_ids = (db.new_id("pio"), db.new_id("ae"), db.new_id("ae"))
        created_at = db.now()

        def op(conn: Any, _attempt: int) -> dict[str, Any]:
            existing = self._existing_pair(
                conn,
                pair,
                occurrence_payload=occurrence_raw,
                gap_payload=gap_raw,
            )
            if existing is not None:
                return _pair_ack(
                    existing[0],
                    existing[1],
                    pair_id=str(pair["pair_id"]),
                    deduplicated=True,
                )
            occurrence_ack = _record_in_tx(
                conn,
                pair["occurrence_event"],
                occurrence_raw,
                session_id=session_id,
                agent_run_id=agent_run_id,
                provider_io_id=occurrence_ids[0],
                created_event_id=occurrence_ids[1],
                projected_event_id=occurrence_ids[2],
                created_at=created_at,
            )
            gap_ack = _record_in_tx(
                conn,
                pair["gap_event"],
                gap_raw,
                session_id=session_id,
                agent_run_id=agent_run_id,
                provider_io_id=gap_ids[0],
                created_event_id=gap_ids[1],
                projected_event_id=gap_ids[2],
                created_at=created_at,
            )
            occurrence_row = conn.execute(
                f"SELECT {_SELECT} FROM provider_io_entries WHERE id = ? "
                "AND EXISTS (SELECT 1 FROM agent_runs r "
                "WHERE r.id = provider_io_entries.agent_run_id AND r.is_test = 0)",
                (occurrence_ack["provider_io_id"],),
            ).fetchone()
            gap_row = conn.execute(
                f"SELECT {_SELECT} FROM provider_io_entries WHERE id = ? "
                "AND EXISTS (SELECT 1 FROM agent_runs r "
                "WHERE r.id = provider_io_entries.agent_run_id AND r.is_test = 0)",
                (gap_ack["provider_io_id"],),
            ).fetchone()
            if occurrence_row is None or gap_row is None:
                raise RuntimeError("atomic provider pair rows are unreadable before COMMIT")
            return _pair_ack(
                _row_dict(occurrence_row),
                _row_dict(gap_row),
                pair_id=str(pair["pair_id"]),
                deduplicated=False,
            )

        return db.write_tx(op)

    def list_entries(self, args: Mapping[str, Any]) -> dict[str, Any]:
        """Return chronological safe metadata/projection rows or one exact payload chunk."""

        allowed = {"session_id", "agent_run_id", "after_id", "limit", "provider_io_id", "index"}
        if not isinstance(args, Mapping) or not set(args).issubset(allowed):
            _deny(
                "DENIED_PROVIDER_IO_READ_FIELDS",
                "use session_id or agent_run_id with optional after_id/limit, or provider_io_id/index",
            )
        if "provider_io_id" in args or "index" in args:
            if set(args) != {"provider_io_id", "index"}:
                _deny(
                    "DENIED_PROVIDER_IO_READ_FIELDS",
                    "payload reads require exactly provider_io_id and index",
                )
            index = args.get("index")
            if isinstance(index, bool) or not isinstance(index, int) or index < 0:
                _deny("DENIED_PROVIDER_IO_CHUNK_ORDER", "index must be a nonnegative integer")
            row = db.fetch_one(
                f"SELECT {_SELECT} FROM provider_io_entries WHERE id = ? "
                "AND EXISTS (SELECT 1 FROM agent_runs r "
                "WHERE r.id = provider_io_entries.agent_run_id AND r.is_test = 0)",
                (args.get("provider_io_id"),),
            )
            if row is None:
                _deny("DENIED_PROVIDER_IO_NOT_FOUND", "select an existing provider_io_id")
            entry = _row_dict(row)
            count = max(1, (entry["payload_bytes"] + PROVIDER_CHUNK_BYTES - 1) // PROVIDER_CHUNK_BYTES)
            if index >= count:
                _deny("DENIED_PROVIDER_IO_CHUNK_ORDER", "index exceeds the canonical chunk count")
            start = index * PROVIDER_CHUNK_BYTES
            payload = bytes(entry.pop("payload"))
            chunk = payload[start:start + PROVIDER_CHUNK_BYTES]
            return {
                "status": "OK",
                "entry": self._public_entry(entry),
                "chunk": {
                    "type": "provider_io_chunk", "index": index, "count": count,
                    "payload_bytes": entry["payload_bytes"],
                    "payload_sha256": entry["payload_sha256"],
                    "data_b64": base64.b64encode(chunk).decode("ascii"),
                },
            }
        session_id, agent_run_id = args.get("session_id"), args.get("agent_run_id")
        if (isinstance(session_id, str) and bool(session_id)) == (
            isinstance(agent_run_id, str) and bool(agent_run_id)
        ):
            _deny(
                "DENIED_PROVIDER_IO_READ_SCOPE",
                "provide exactly one nonempty session_id or agent_run_id",
            )
        limit = args.get("limit", 200)
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 1000:
            _deny("DENIED_PROVIDER_IO_READ_LIMIT", "limit must be an integer from 1 through 1000")
        scope_column, scope_value = (
            ("session_id", session_id) if session_id else ("agent_run_id", agent_run_id)
        )
        params: list[Any] = [scope_value]
        cursor_sql = ""
        if args.get("after_id") is not None:
            if not isinstance(args["after_id"], str) or not args["after_id"]:
                _deny("DENIED_PROVIDER_IO_READ_CURSOR", "after_id must be a nonempty provider_io_id")
            cursor = db.fetch_one(
                "SELECT e.rowid FROM provider_io_entries p "
                "JOIN agent_events e ON e.id = p.created_event_id "
                "JOIN agent_runs r ON r.id = p.agent_run_id "
                f"WHERE p.id = ? AND p.{scope_column} = ? AND r.is_test = 0",
                (args["after_id"], scope_value),
            )
            if cursor is None:
                _deny("DENIED_PROVIDER_IO_READ_CURSOR", "after_id must exist in the requested scope")
            cursor_sql = " AND e.rowid > ?"
            params.append(cursor[0])
        params.append(limit + 1)
        rows = db.fetch_all(
            f"SELECT {_QUALIFIED_SELECT} FROM provider_io_entries p "
            "JOIN agent_events e ON e.id = p.created_event_id "
            "JOIN agent_runs r ON r.id = p.agent_run_id "
            f"WHERE p.{scope_column} = ? AND r.is_test = 0{cursor_sql} ORDER BY e.rowid LIMIT ?",
            tuple(params),
        )
        entries = [self._public_entry(_row_dict(row)) for row in rows[:limit]]
        return {
            "status": "OK", scope_column: scope_value, "entries": entries,
            "truncated": len(rows) > limit,
            "next_after_id": entries[-1]["id"] if entries else args.get("after_id"),
        }

    @staticmethod
    def _public_entry(entry: Mapping[str, Any]) -> dict[str, Any]:
        public = {key: value for key, value in entry.items() if key != "payload"}
        return public

__all__ = ["ProviderIOStore", "scan_provider_io_invariants"]
