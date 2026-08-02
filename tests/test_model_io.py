"""D15 model-I/O protocol, atomic store, retry, transition, revision, and invariant coverage."""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import subprocess
import sys
import unittest
from types import SimpleNamespace
from unittest import mock

from kaizen_components.agent_runs import agent_event_add
from kaizen_components.db_schema import DDL, INDEXES
from kaizen_components.denials import KaizenDenied
from kaizen_components.orchestration.model_io_protocol import (
    CHUNK_BYTES,
    assemble_chunks,
    canonical_json_bytes,
    chunk_payload,
    context_sha256,
    make_ack,
    scan_model_io_invariants,
    validate_ack,
)
from kaizen_components.orchestration.model_io_store import ModelIOStore
from kaizen_components.schemas.validator import validate_model_io_event_body
from tests._harness import IsolatedDBTest, REPO_ROOT
from tests.denial_envelope_cases.envelope_fields import DenialEnvelopePart
from tests.integrity_recheck_cases.recheck_modes import IntegrityRecheckPart
from tests.readiness_cases.consumer_map import ModelIOConsumerMapPart
from tests.vector_health_cases.engine_status import EngineVectorHealthPart


def _sha(payload: bytes) -> str:
    """Return a lowercase SHA-256 fixture digest."""

    return hashlib.sha256(payload).hexdigest()


class ModelIOProtocolTest(unittest.TestCase):
    """Bounded byte/hash/chunk/ACK and strict event-body behavior."""

    def test_canonical_json_and_multichunk_round_trip_are_exact(self):
        """Canonical JSON is deterministic and 192 KiB chunks reassemble byte-for-byte."""

        self.assertEqual(canonical_json_bytes({"b": 2, "a": "é"}), b'{"a":"\xc3\xa9","b":2}')
        payload = bytes(range(251)) * ((CHUNK_BYTES * 2 // 251) + 2)
        frames = chunk_payload(payload, "transfer-1")
        self.assertGreaterEqual(len(frames), 3)
        self.assertEqual(
            set(frames[0]),
            {"type", "transfer_id", "index", "count", "payload_bytes", "payload_sha256", "data_b64"},
        )
        assembled = assemble_chunks(frames)
        self.assertEqual(assembled["payload"], payload)
        self.assertEqual(assembled["payload_sha256"], _sha(payload))

    def test_context_manifest_hash_is_key_order_independent_but_revision_order_sensitive(self):
        """Canonical object ordering is stable while selected revision list order remains authoritative."""

        left = {"selected_revisions": ["r1", "r2"], "model": "fixture"}
        right = {"model": "fixture", "selected_revisions": ["r1", "r2"]}
        reordered = {"model": "fixture", "selected_revisions": ["r2", "r1"]}
        self.assertEqual(context_sha256(left), context_sha256(right))
        self.assertNotEqual(context_sha256(left), context_sha256(reordered))

    def test_chunk_order_hash_and_ack_mismatches_fail_closed(self):
        """Reordered chunks, changed hashes, and nonmatching ACK metadata never release a boundary."""

        payload = b"x" * (CHUNK_BYTES + 7)
        frames = chunk_payload(payload, "transfer-2")
        with self.assertRaises(KaizenDenied) as order:
            assemble_chunks(list(reversed(frames)))
        self.assertEqual(order.exception.code, "DENIED_MODEL_IO_CHUNK_ORDER")
        for frame in frames:
            frame["payload_sha256"] = "0" * 64
        with self.assertRaises(KaizenDenied) as digest:
            assemble_chunks(frames)
        self.assertEqual(digest.exception.code, "DENIED_MODEL_IO_PAYLOAD_HASH")
        ack = make_ack("mio-1", _sha(payload), len(payload), "committed")
        with self.assertRaises(KaizenDenied) as mismatch:
            validate_ack(ack, expected_payload_sha256=_sha(b"different"), expected_payload_bytes=len(payload))
        self.assertEqual(mismatch.exception.code, "DENIED_MODEL_IO_ACK_MISMATCH")

    def test_event_body_conditional_keys_and_transition_graph_are_strict(self):
        """Only the exact D15 conditional body shape and state graph validate."""

        body = {
            "model_io_id": "mio-1",
            "direction": "outbound",
            "boundary_kind": "query_configuration",
            "payload_bytes": 2,
            "payload_sha256": _sha(b"{}"),
            "previous_delivery_state": None,
            "delivery_state": "prepared",
            "context_sha256": "1" * 64,
        }
        self.assertEqual(validate_model_io_event_body(json.dumps(body)), body)
        with self.assertRaises(KaizenDenied):
            validate_model_io_event_body({**body, "unknown": True})
        with self.assertRaises(KaizenDenied):
            validate_model_io_event_body({**body, "previous_delivery_state": "prepared", "delivery_state": "committed"})

    # This assertion moved to ModelIOStoreIntegrationTest on 2026-08-01. It called agent_event_add
    # IN-PROCESS from a plain TestCase, so `paths.DB_PATH` — frozen at import — resolved to whatever
    # database the ambient environment had. On this repository's own machine that is the live control
    # plane and the call reaches the atomic-write guard; on a fresh clone there is no database at all
    # (`git ls-files AI` returns four files, none under AI/db), so it raises DENIED_DB_ABSENT first
    # and the assertion fails. It therefore could not pass in CI on either operating system, and it
    # sits in the required core lane. Verified by driving the shipped call under an empty
    # KAIZEN_REPO_ROOT: code=DENIED_DB_ABSENT, not DENIED_MODEL_IO_ATOMIC_WRITE_REQUIRED.


class ModelIOStoreTest(unittest.TestCase):
    """SQLite-backed atomic store tests using the exact D15 table/index DDL."""

    def setUp(self) -> None:
        """Create minimal parents/events plus the exact D15 table and bind deterministic DB primitives."""

        self.conn = sqlite3.connect(":memory:")
        self.addCleanup(self.conn.close)
        self.conn.executescript(
            "CREATE TABLE agent_sessions(id TEXT PRIMARY KEY, is_test INTEGER NOT NULL);"
            "CREATE TABLE agent_runs(id TEXT PRIMARY KEY, session_id TEXT, is_test INTEGER NOT NULL);"
            "CREATE TABLE agent_events("
            "id TEXT PRIMARY KEY,created_at TEXT NOT NULL,agent_run_id TEXT NOT NULL,sequence_no INTEGER NOT NULL,"
            "source_event_id TEXT,correlation_id TEXT,event_kind TEXT NOT NULL,marker TEXT NOT NULL,code TEXT,name TEXT,"
            "status_message TEXT,summary TEXT NOT NULL,body TEXT NOT NULL,content_hash TEXT NOT NULL);"
            "CREATE UNIQUE INDEX idx_agent_events_source ON agent_events(agent_run_id,source_event_id) "
            "WHERE source_event_id IS NOT NULL;"
        )
        self.conn.execute(next(stmt for stmt in DDL if "CREATE TABLE IF NOT EXISTS model_io_entries" in stmt))
        for stmt in INDEXES:
            if "idx_model_io_" in stmt:
                self.conn.execute(stmt)
        self.conn.execute(
            "INSERT INTO agent_sessions(id,is_test) VALUES ('session-1',0),('session-2',0)"
        )
        self.conn.execute(
            "INSERT INTO agent_runs(id,session_id,is_test) "
            "VALUES ('run-1','session-1',0),('run-2','session-2',0)"
        )
        self.conn.commit()
        self._clock_tick = 0
        self._event_tick = 0
        self.store = ModelIOStore(
            write_tx=self._write_tx,
            read_retry=lambda operation: operation(self.conn),
            ensure_schema=lambda: None,
            clock=self._clock,
            event_id_factory=self._event_id,
        )

    def _write_tx(self, operation):
        """Run a test operation in one SQLite transaction and roll back every exception."""

        self.conn.execute("BEGIN")
        try:
            result = operation(self.conn, 1)
            self.conn.commit()
            return result
        except Exception:
            self.conn.rollback()
            raise

    def _clock(self) -> str:
        """Return increasing ISO-like fixture timestamps for stable history order."""

        self._clock_tick += 1
        return f"2026-07-18T00:00:{self._clock_tick:02d}+00:00"

    def _event_id(self) -> str:
        """Return unique deterministic event IDs for atomicity assertions."""

        self._event_tick += 1
        return f"ae-{self._event_tick}"

    def _prepare(self, source: str = "query-1", payload: bytes = b'{"model":"fixture"}') -> dict:
        """Prepare a valid query-configuration occurrence fixture."""

        return self.store.prepare_outbound(
            session_id="session-1",
            agent_run_id="run-1",
            source_event_id=source,
            boundary_kind="query_configuration",
            payload=payload,
            context_sha256=_sha(payload),
        )

    def test_creation_transition_and_exact_retries_are_atomic_and_idempotent(self):
        """Creation and two transitions append gapless events; exact retries add no rows or events."""

        prepared = self._prepare()
        self.assertEqual(prepared["delivery_state"], "prepared")
        self.assertEqual(self._prepare(), prepared)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM model_io_entries").fetchone()[0], 1)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM agent_events").fetchone()[0], 1)
        accepted = self.store.transition_outbound(
            model_io_id=prepared["model_io_id"], delivery_state="accepted", transition_source_id="accepted-1",
        )
        self.assertEqual(accepted["delivery_state"], "accepted")
        self.assertEqual(
            self.store.transition_outbound(
                model_io_id=prepared["model_io_id"], delivery_state="accepted", transition_source_id="accepted-1",
            ),
            accepted,
        )
        committed = self.store.transition_outbound(
            model_io_id=prepared["model_io_id"], delivery_state="committed", transition_source_id="committed-1",
        )
        self.assertEqual(committed["delivery_state"], "committed")
        self.assertEqual(
            self.store.transition_outbound(
                model_io_id=prepared["model_io_id"], delivery_state="accepted", transition_source_id="accepted-1",
            ),
            accepted,
        )
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM agent_events").fetchone()[0], 3)
        self.assertEqual(
            [row[0] for row in self.conn.execute("SELECT sequence_no FROM agent_events ORDER BY sequence_no")],
            [1, 2, 3],
        )

    def test_invalid_transition_and_mismatched_occurrence_retry_are_denied(self):
        """Skipping accepted and changing bytes under a deterministic source both fail closed."""

        prepared = self._prepare()
        with self.assertRaises(KaizenDenied) as transition:
            self.store.transition_outbound(
                model_io_id=prepared["model_io_id"], delivery_state="committed", transition_source_id="bad",
            )
        self.assertEqual(transition.exception.code, "DENIED_MODEL_IO_TRANSITION")
        with self.assertRaises(KaizenDenied) as replay:
            self._prepare(payload=b'{"model":"changed"}')
        self.assertEqual(replay.exception.code, "DENIED_MODEL_IO_REPLAY_MISMATCH")

    def test_query_configuration_hash_and_transition_source_identity_fail_closed(self):
        """The context digest binds exact manifest bytes and K1 rejects malformed transition dedup IDs."""

        payload = b'{"model":"fixture"}'
        with self.assertRaises(KaizenDenied) as context:
            self.store.prepare_outbound(
                session_id="session-1",
                agent_run_id="run-1",
                source_event_id="query-mismatch",
                boundary_kind="query_configuration",
                payload=payload,
                context_sha256="0" * 64,
            )
        self.assertEqual(context.exception.code, "DENIED_MODEL_IO_CONTEXT_MANIFEST")

        prepared = self.store.prepare_outbound(
            session_id="session-1",
            agent_run_id="run-1",
            source_event_id="query-valid",
            boundary_kind="query_configuration",
            payload=payload,
            context_sha256=_sha(payload),
        )
        self.store.transition_outbound(
            model_io_id=prepared["model_io_id"],
            delivery_state="accepted",
            transition_source_id="accepted-valid",
        )
        events = self.conn.execute(
            "SELECT id,body FROM agent_events WHERE correlation_id = ? ORDER BY sequence_no",
            (prepared["model_io_id"],),
        ).fetchall()
        for event_id, raw_body in events:
            body = json.loads(raw_body)
            body["context_sha256"] = "0" * 64
            self.conn.execute("UPDATE agent_events SET body = ? WHERE id = ?", (json.dumps(body), event_id))
        self.conn.execute(
            "UPDATE agent_events SET source_event_id = 'model_io:transition:not-a-digest' WHERE id = ?",
            (events[-1][0],),
        )
        violations = {item["code"] for item in scan_model_io_invariants(self.conn)["sample"]}
        self.assertIn("context_sha256_mismatch", violations)
        self.assertIn("transition_event_identity", violations)

    def test_inbound_revision_selection_and_same_session_integrity(self):
        """Inbound ACK, immutable revision, and selected outbound lineage preserve same-session references."""

        inbound = self.store.commit_inbound(
            session_id="session-1", agent_run_id="run-1", source_event_id="sdk-1",
            boundary_kind="sdk_message", payload=b'{"type":"assistant"}',
        )
        revision = self.store.record_revision(
            session_id="session-1", agent_run_id="run-1", source_event_id="revision-1",
            payload=b'{"edited":"copy","reason":"review"}', revises_model_io_id=inbound["model_io_id"],
        )
        selected = self.store.prepare_outbound(
            session_id="session-1", agent_run_id="run-1", source_event_id="selected-1",
            boundary_kind="user_message", payload=b'{"text":"copy"}', source_revision_id=revision["model_io_id"],
        )
        self.assertEqual(selected["delivery_state"], "prepared")
        self.assertEqual(scan_model_io_invariants(self.conn)["violations"], 0)
        self.conn.execute("UPDATE agent_runs SET session_id = NULL WHERE id = 'run-1'")
        self.assertIn(
            "run_session_reference",
            {item["code"] for item in scan_model_io_invariants(self.conn)["sample"]},
        )
        self.conn.execute("UPDATE agent_runs SET session_id = 'session-1' WHERE id = 'run-1'")
        self.conn.commit()
        with self.assertRaises(KaizenDenied) as cross_session:
            self.store.prepare_outbound(
                session_id="session-2", agent_run_id="run-2", source_event_id="selected-2",
                boundary_kind="user_message", payload=b'{"text":"copy"}', source_revision_id=revision["model_io_id"],
            )
        self.assertEqual(cross_session.exception.code, "DENIED_MODEL_IO_REVISION_REFERENCE")

    def test_run_must_be_bound_to_the_exact_session(self):
        """A legacy NULL-linked run cannot lend false provenance to a model-I/O occurrence."""

        self.conn.execute(
            "INSERT INTO agent_runs(id,session_id,is_test) VALUES ('run-unbound',NULL,0)"
        )
        self.conn.commit()
        with self.assertRaises(KaizenDenied) as denied:
            self.store.commit_inbound(
                session_id="session-1",
                agent_run_id="run-unbound",
                source_event_id="sdk-unbound",
                boundary_kind="sdk_message",
                payload=b'{}',
            )
        self.assertEqual(denied.exception.code, "DENIED_MODEL_IO_REFERENCE")

    def test_event_insert_failure_rolls_back_row_and_returns_no_ack(self):
        """A correlated-event failure rolls back its row and normalizes to the persistence denial."""

        self.conn.execute(
            "CREATE TRIGGER fail_model_event BEFORE INSERT ON agent_events WHEN NEW.event_kind = 'model_io' "
            "BEGIN SELECT RAISE(ABORT, 'fixture failure'); END"
        )
        with self.assertRaises(KaizenDenied) as denied:
            self._prepare()
        self.assertEqual(denied.exception.code, "DENIED_MODEL_IO_PERSISTENCE")
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM model_io_entries").fetchone()[0], 0)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM agent_events").fetchone()[0], 0)

    def test_recovery_history_cursor_and_integrity_scan(self):
        """Restart recovery makes pending rows uncertain once; bounded history and invariants remain authoritative."""

        first = self._prepare("query-1")
        second = self.store.prepare_outbound(
            session_id="session-1", agent_run_id="run-1", source_event_id="message-1",
            boundary_kind="user_message", payload=b'{"text":"hi"}',
        )
        self.store.transition_outbound(
            model_io_id=second["model_io_id"], delivery_state="accepted", transition_source_id="accept-message",
        )
        recovered = self.store.recover_stranded(agent_run_id="run-1", recovery_source_id="restart-1")
        self.assertEqual({ack["delivery_state"] for ack in recovered}, {"uncertain"})
        self.assertEqual(self.store.recover_stranded(agent_run_id="run-1", recovery_source_id="restart-1"), [])
        page = self.store.list_entries("run-1", limit=1)
        self.assertEqual(len(page), 1)
        self.assertEqual(len(self.store.list_entries("run-1", after_id=page[0]["id"])), 1)
        integrity = scan_model_io_invariants(self.conn)
        self.assertEqual(integrity["violations"], 0, integrity)
        self.conn.execute("UPDATE model_io_entries SET payload = X'00' WHERE id = ?", (first["model_io_id"],))
        self.assertGreater(scan_model_io_invariants(self.conn)["violations"], 0)

    def test_metadata_history_and_maximum_payload_chunks_never_materialize_the_full_blob(self):
        """Metadata pages omit payloads and first/middle/last slices cover the exact 32 MiB ceiling."""

        payload = (b"0123456789abcdef" * (32 * 1024 * 1024 // 16))
        prepared = self._prepare("max-payload", payload)
        metadata = self.store.list_entry_metadata("run-1")
        self.assertEqual(len(metadata), 1)
        self.assertNotIn("payload", metadata[0])
        count = (len(payload) + 192 * 1024 - 1) // (192 * 1024)
        for index in (0, count // 2, count - 1):
            chunk = self.store.read_payload_chunk("run-1", prepared["model_io_id"], index)
            start = index * 192 * 1024
            self.assertEqual(chunk["payload"], payload[start:start + 192 * 1024])
            self.assertEqual(chunk["count"], count)
        with self.assertRaises(KaizenDenied) as cross_run:
            self.store.read_payload_chunk("run-2", prepared["model_io_id"], 0)
        self.assertEqual(cross_run.exception.code, "DENIED_MODEL_IO_NOT_FOUND")
        with self.assertRaises(KaizenDenied) as past_end:
            self.store.read_payload_chunk("run-1", prepared["model_io_id"], count)
        self.assertEqual(past_end.exception.code, "DENIED_MODEL_IO_CHUNK_ORDER")


class ModelIOStoreIntegrationTest(IsolatedDBTest):
    """Default-store integration against an isolated real Turso data plane."""

    def test_binary_round_trip_and_ack_use_the_committed_turso_row(self):
        """The production DB primitives preserve binary bytes and return ACK only after row/event commit."""

        script = (
            "import base64,json\n"
            "from kaizen_components import db\n"
            "from kaizen_components.orchestration.model_io_store import ModelIOStore\n"
            "def seed(conn,attempt):\n"
            " conn.execute(\"INSERT INTO agent_sessions(id,created_at,controller,mode,auth_mode,state,summary,content_hash,is_test) VALUES ('s1',?,'kaizen','assist','subscription','active','fixture','h',0)\",(db.now(),))\n"
            " conn.execute(\"INSERT INTO agent_runs(id,created_at,agent_type,surface,state,summary,body,content_hash,is_test,session_id) VALUES ('r1',?,'claude','vscode-extension','started','fixture','','h',0,'s1')\",(db.now(),))\n"
            "db.write_tx(seed)\n"
            "payload=b'\\x00\\xff{}\\n'\n"
            "store=ModelIOStore()\n"
            "ack=store.commit_inbound(session_id='s1',agent_run_id='r1',source_event_id='sdk-1',boundary_kind='sdk_message',payload=payload)\n"
            "row=store.get(ack['model_io_id'])\n"
            "events=db.fetch_one(\"SELECT COUNT(*) FROM agent_events WHERE correlation_id=? AND event_kind='model_io'\",(ack['model_io_id'],))[0]\n"
            "print(json.dumps({'ack':ack,'payload_b64':base64.b64encode(row['payload']).decode('ascii'),'events':events}))\n"
        )
        env = dict(os.environ)
        env["KAIZEN_REPO_ROOT"] = str(self.root)
        proc = subprocess.run(
            [sys.executable, "-c", script],
            cwd=str(REPO_ROOT),
            env=env,
            capture_output=True,
            text=True,
            timeout=60,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr or proc.stdout)
        result = json.loads(proc.stdout)
        self.assertEqual(result["ack"]["delivery_state"], "committed")
        self.assertEqual(result["payload_b64"], "AP97fQo=")
        self.assertEqual(result["events"], 1)

    def test_generic_agent_event_path_denies_nonatomic_model_io_write(self):
        """T6 cannot create a standalone model-I/O event outside ModelIOStore's atomic transaction.

        Driven through a subprocess pinned to this test's isolated root, which is the only way the
        assertion is reachable: `paths.DB_PATH` freezes at import, so an in-process call resolves
        against the ambient plane and a clone -- which ships no database -- denies DB_ABSENT before
        the atomic-write guard is ever consulted. The seed rows exist so the run is real; the denial
        under test is about the EVENT KIND, not about a missing database.
        """

        script = '''import json
from types import SimpleNamespace
from kaizen_components import db
from kaizen_components.agent_runs import agent_event_add

def seed(conn, attempt):
    conn.execute(
        "INSERT INTO agent_sessions(id,created_at,controller,mode,auth_mode,state,summary,content_hash,is_test)"
        " VALUES ('s1',?,'kaizen','assist','subscription','active','fixture','h',0)", (db.now(),))
    conn.execute(
        "INSERT INTO agent_runs(id,created_at,agent_type,surface,state,summary,body,content_hash,is_test,session_id)"
        " VALUES ('run-1',?,'claude','vscode-extension','started','fixture','','h',0,'s1')", (db.now(),))

db.write_tx(seed)
args = SimpleNamespace(
    agent_run_id="run-1", payload_json=json.dumps({"event_kind": "model_io"}),
    payload_json_file=None, summary=None, summary_file=None, body=None, body_file=None)
try:
    agent_event_add(args)
    print(json.dumps({"code": None}))
except BaseException as error:
    print(json.dumps({"code": getattr(error, "code", type(error).__name__)}))
'''
        env = dict(os.environ)
        env["KAIZEN_REPO_ROOT"] = str(self.root)
        proc = subprocess.run(
            [sys.executable, "-c", script], cwd=str(REPO_ROOT), env=env,
            capture_output=True, text=True, timeout=60,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr or proc.stdout)
        self.assertEqual(json.loads(proc.stdout)["code"], "DENIED_MODEL_IO_ATOMIC_WRITE_REQUIRED")

    def test_concurrent_writers_commit_one_gapless_model_io_event_sequence(self):
        """Shared-run writers serialize atomic MAX+1 allocation without duplicate or missing events."""

        script = (
            "import json,threading\n"
            "from types import SimpleNamespace\n"
            "from kaizen_components import db\n"
            "from kaizen_components.agent_runs import agent_event_add\n"
            "from kaizen_components.orchestration.model_io_store import ModelIOStore\n"
            "def seed(conn,attempt):\n"
            " conn.execute(\"INSERT INTO agent_sessions(id,created_at,controller,mode,auth_mode,state,summary,content_hash,is_test) VALUES ('s1',?,'kaizen','assist','subscription','active','fixture','h',0)\",(db.now(),))\n"
            " conn.execute(\"INSERT INTO agent_runs(id,created_at,agent_type,surface,state,summary,body,content_hash,is_test,session_id) VALUES ('r1',?,'claude','vscode-extension','started','fixture','','h',0,'s1')\",(db.now(),))\n"
            "db.write_tx(seed)\n"
            "barrier=threading.Barrier(9); errors=[]; acks=[]; lock=threading.Lock()\n"
            "def write(index):\n"
            " try:\n"
            "  barrier.wait()\n"
            "  if index%2:\n"
            "   ack=ModelIOStore().commit_inbound(session_id='s1',agent_run_id='r1',source_event_id=f'sdk-{index}',boundary_kind='sdk_message',payload=json.dumps({'type':'result','result':str(index)}).encode())\n"
            "  else:\n"
            "   payload=json.dumps({'event_kind':'transport','marker':'point','summary':f'transport {index}','body':'','source_event_id':f'transport-{index}'})\n"
            "   ack=agent_event_add(SimpleNamespace(agent_run_id='r1',payload_json=payload,payload_json_file=None,summary=None,summary_file=None,body=None,body_file=None))\n"
            "  with lock: acks.append(ack)\n"
            " except BaseException as error:\n"
            "  with lock: errors.append(type(error).__name__+':'+str(error))\n"
            "threads=[threading.Thread(target=write,args=(index,)) for index in range(8)]\n"
            "[thread.start() for thread in threads]; barrier.wait(); [thread.join() for thread in threads]\n"
            "rows=db.fetch_all(\"SELECT sequence_no,id FROM agent_events WHERE agent_run_id='r1' ORDER BY sequence_no\")\n"
            "print(json.dumps({'errors':errors,'ack_count':len(acks),'sequences':[row[0] for row in rows],'ids':[row[1] for row in rows]}))\n"
        )
        env = dict(os.environ)
        env["KAIZEN_REPO_ROOT"] = str(self.root)
        proc = subprocess.run(
            [sys.executable, "-c", script],
            cwd=str(REPO_ROOT),
            env=env,
            capture_output=True,
            text=True,
            timeout=60,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr or proc.stdout)
        result = json.loads(proc.stdout)
        self.assertEqual(result["errors"], [], result)
        self.assertEqual(result["ack_count"], 8)
        self.assertEqual(result["sequences"], list(range(1, 9)))
        self.assertEqual(len(set(result["ids"])), 8)


class _SchemaDenied(Exception):
    """A non-integrity boot failure carrying its own gate code, as ``ensure_schema`` raises."""

    code = "DENIED_SCHEMA_SHAPE_DIVERGENT"


def _gate_report(*, relationships: tuple = (), invariants: tuple = ()) -> dict:
    """Assemble a report exactly the way ``integrity_scan`` does, from scanner-shaped inputs.

    Deliberately built through the real ``integrity_report.partition`` rather than hand-written: a
    hand-written domain block would let this fixture keep passing after the partition it is meant to
    prove has drifted away from it.
    """

    from kaizen_components.database_lifecycle import integrity_report

    orphans = sum(int(item.get("orphans") or 0) for item in relationships)
    violations = sum(int(item.get("violations") or 0) for item in invariants)
    report = {
        "ok": orphans == 0 and violations == 0,
        "total_orphans": orphans,
        "relationships_checked": len(relationships),
        "orphaned_relationships": [item for item in relationships if item.get("orphans")],
        "invariants": [item for item in invariants if item.get("violations")],
        "invariants_checked": list(invariants),
        "total_invariant_violations": violations,
    }
    report.update(integrity_report.partition(
        relationships=list(relationships), invariants=list(invariants),
        mode="startup-safe", derived=None,
    ))
    return report


_GATE_INVARIANT_FAILURE = _gate_report(invariants=(
    {"invariant": "model_io_integrity", "violations": 3,
     "sample": [{"model_io_id": "leaky-model-io-id"}]},
    {"invariant": "provider_io_exact_append_only", "violations": 7,
     "sample": [{"provider_io_id": "leaky-provider-io-id"}]},
))

_GATE_ORPHAN_FAILURE = _gate_report(relationships=(
    {"child": "model_io_entries.session_id", "parent": "agent_sessions.id", "orphans": 4,
     "sample": [{"child_id": 9, "missing_ref": "leaky-missing-session"}], "sample_truncated": True},
))

# Both legs fail, and neither is a model/provider write fact: a stale child-leak in the run graph and
# a dangling eval score. The aggregate ``ok`` is false; the provider plane is unaffected.
_GATE_RECORD_PLANE_FAILURE = _gate_report(
    relationships=(
        {"child": "eval_scores.eval_run_id", "parent": "eval_runs.id", "orphans": 5,
         "sample": [{"child_id": 1, "missing_ref": "leaky-missing-run"}]},
    ),
    invariants=(
        {"invariant": "parent_completed_with_live_children", "violations": 7,
         "sample": [{"agent_run_id": "leaky-run-id", "open_children": 2}]},
    ),
)

_GATE_CLEAN = _gate_report()


def _bounded_gate_report(count: int) -> dict:
    """A model/provider block carrying ``count`` failures, for the payload's own bound.

    Hand-built on purpose: the domain has ten declared members, so the overflow this bounds cannot be
    produced by partitioning real scanner results.
    """

    failures = [
        {"id": f"mpw.invariant_{index:02d}", "invariant": f"invariant_{index:02d}",
         "violations": index + 1, "severity": "error"}
        for index in range(count)
    ]
    return {
        "report_version": 1,
        "scan_mode": "startup-safe",
        "ok": False,
        "domains": {
            "model_provider_writes": {
                "domain": "model_provider_writes", "ready": False, "evaluated": True,
                "evaluated_at": "2026-07-30T00:00:00+00:00", "checks": count,
                "violations": sum(failure["violations"] for failure in failures),
                "failures": failures,
            },
        },
    }


def _run_boot_gate(
    scan: object, *, ensure_schema_error: Exception | None = None,
) -> tuple[dict, list[str], mock.Mock]:
    """Run the real ``_initialize_model_io`` against a stubbed control plane.

    Returns the published status, the log lines, and the ``integrity_scan`` mock so a caller can
    assert HOW the scan was asked for as well as what it answered.
    """

    from kaizen_components.orchestration.supervision import boot_control
    from kaizen_components.orchestration.supervisor import Supervisor

    supervisor = Supervisor.__new__(Supervisor)  # boot gate only; no lease, runtime dir, or DB
    lines: list[str] = []
    supervisor.log = lines.append
    supervisor.nonce = "gate-fixture-nonce"
    supervisor._model_io_store = object()
    supervisor._gate_domains = None
    supervisor._model_io_status = None
    with mock.patch("kaizen_components.db.ensure_schema") as ensure_schema, \
            mock.patch("kaizen_components.db.integrity_scan", return_value=scan) as integrity_scan, \
            mock.patch("kaizen_components.db.fetch_all", return_value=[]), \
            mock.patch.object(boot_control, "recover_stranded_model_io", return_value=[]):
        if ensure_schema_error is not None:
            ensure_schema.side_effect = ensure_schema_error
        supervisor._initialize_model_io()
    return dict(supervisor._model_io_status), lines, integrity_scan


class ModelIOBootGateNamingTest(unittest.TestCase):
    """The closed model-I/O boot gate names every failing integrity check with its count, and nothing else.

    ``_initialize_model_io`` used to collapse the full ``integrity_scan`` result into one bare
    ``RuntimeError``, so the gate payload carried only ``DENIED_MODEL_IO_INTEGRITY`` and the log carried
    only the exception class name -- neither said WHICH invariant failed, while the scan had already
    computed the failing family names and their counts. Samples are deliberately NOT propagated: the gate
    payload reaches the boot report (``boot_control.py:104``) and the daemon status payload
    (``runtime_loop.py:81``), and a scan sample carries row content rather than a name or a count.
    """

    def test_failing_invariants_are_named_with_counts_in_payload_and_log(self):
        """A failed invariant scan reaches the gate payload and the log as name=count, worst first."""

        status, lines, _ = _run_boot_gate(_GATE_INVARIANT_FAILURE)
        self.assertIs(status["ready"], False)
        self.assertEqual(status["code"], "DENIED_MODEL_IO_INTEGRITY")
        self.assertEqual(
            status["invariants"],
            [
                {"invariant": "provider_io_exact_append_only", "violations": 7},
                {"invariant": "model_io_integrity", "violations": 3},
            ],
        )
        self.assertEqual(len(lines), 1, lines)
        self.assertIn("provider_io_exact_append_only=7", lines[0])
        self.assertIn("model_io_integrity=3", lines[0])
        self.assertIn("DENIED_MODEL_IO_INTEGRITY", lines[0])

    def test_orphaned_reference_failure_is_named_too(self):
        """Orphans alone close the gate too; the relationship is named or the gate says nothing."""

        status, lines, _ = _run_boot_gate(_GATE_ORPHAN_FAILURE)
        self.assertEqual(status["code"], "DENIED_MODEL_IO_INTEGRITY")
        self.assertEqual(
            status["invariants"],
            [{"invariant": "orphaned_reference:model_io_entries.session_id->agent_sessions.id",
              "violations": 4}],
        )
        self.assertIn("orphaned_reference:model_io_entries.session_id->agent_sessions.id=4", lines[0])

    def test_no_sample_row_content_reaches_the_gate_payload_or_log(self):
        """Names and counts only: no ``sample`` key and no sampled row value in the payload or the log."""

        for label, scan in (("invariants", _GATE_INVARIANT_FAILURE), ("orphans", _GATE_ORPHAN_FAILURE)):
            with self.subTest(scan=label):
                status, lines, _ = _run_boot_gate(scan)
                serialized = json.dumps(status) + "\n".join(lines)
                self.assertNotIn("sample", serialized)
                for leak in ("leaky-model-io-id", "leaky-provider-io-id", "leaky-missing-session"):
                    self.assertNotIn(leak, serialized)
                for entry in status["invariants"]:
                    self.assertEqual(set(entry), {"invariant", "violations"})

    def test_named_invariants_are_bounded(self):
        """An unbounded scan cannot grow the gate payload; the overflow is marked, not dropped silently."""

        status, lines, _ = _run_boot_gate(_bounded_gate_report(40))
        self.assertEqual(len(status["invariants"]), 12)
        self.assertIs(status["invariants_truncated"], True)
        self.assertEqual(status["invariants"][0]["invariant"], "invariant_39")
        self.assertIn("+28 more", lines[0])

    def test_non_integrity_failure_keeps_its_own_code_and_names_nothing(self):
        """A schema denial is not an invariant violation: its code survives and no invariant is invented."""

        status, lines, _ = _run_boot_gate(_GATE_CLEAN, ensure_schema_error=_SchemaDenied("shape divergent"))
        self.assertEqual(status["code"], "DENIED_SCHEMA_SHAPE_DIVERGENT")
        self.assertEqual(status["invariants"], [])
        self.assertNotIn("invariants_truncated", status)
        self.assertIn("invariants=none", lines[0])

    def test_ready_gate_carries_the_key_so_consumers_never_branch_on_absence(self):
        """The success path publishes the same key set; ``model_io`` consumers forward the dict verbatim."""

        status, lines, _ = _run_boot_gate(_GATE_CLEAN)
        self.assertEqual(
            status,
            {"ready": True, "recovered": [], "invariants": [], "domain": "model_provider_writes"},
        )
        self.assertEqual(lines, [])

    def test_the_gate_names_the_domain_it_gated_on_in_the_payload_and_the_log(self):
        """CLAUDE F-02: the closed gate says WHICH plane is dark, not only that something is."""

        status, lines, _ = _run_boot_gate(_GATE_INVARIANT_FAILURE)
        self.assertEqual(status["domain"], "model_provider_writes")
        self.assertIn("domain=model_provider_writes", lines[0])


class ModelIOBootGatePartitionTest(unittest.TestCase):
    """The boot gate consumes ONE domain, asks for the startup-safe scan, and fails closed without it.

    Before this partition the daemon gated every provider write on the whole-database aggregate, so a
    stale child-leak in the run graph or a dangling eval score darkened model and provider capture --
    faults with no bearing on whether an exchange row can be written. ARC-051 makes the derived vector
    plane rebuildable and ARC-053 puts it in a different database entirely, so the aggregate is not
    even a coherent question to gate on.
    """

    def test_a_record_plane_failure_leaves_the_provider_plane_ready(self):
        """The aggregate is false and the provider plane is still ready: that IS the partition."""

        self.assertFalse(_GATE_RECORD_PLANE_FAILURE["ok"], "fixture must fail the old aggregate gate")
        status, lines, _ = _run_boot_gate(_GATE_RECORD_PLANE_FAILURE)
        self.assertEqual(
            status,
            {"ready": True, "recovered": [], "invariants": [], "domain": "model_provider_writes"},
        )
        self.assertEqual(lines, [])

    def test_the_boot_scan_is_asked_for_in_startup_safe_mode(self):
        """Boot must not ask for the sweep that reaches the shard, whatever it then consumes."""

        _, _, integrity_scan = _run_boot_gate(_GATE_CLEAN)
        integrity_scan.assert_called_once_with(mode="startup-safe")

    def test_a_report_without_the_domain_block_fails_closed(self):
        """A gate that cannot find its evidence darkens; it never reads a missing block as ready."""

        status, lines, _ = _run_boot_gate({"ok": True})
        self.assertIs(status["ready"], False)
        self.assertEqual(status["code"], "DENIED_MODEL_IO_INTEGRITY")
        self.assertEqual(status["invariants"], [])
        self.assertEqual(len(lines), 1, lines)

    def test_an_unevaluated_domain_block_fails_closed(self):
        """Zero known violations because nobody looked is not readiness."""

        report = _bounded_gate_report(0)
        report["domains"]["model_provider_writes"].update({"ready": True, "evaluated": False})
        status, _, _ = _run_boot_gate(report)
        self.assertIs(status["ready"], False)
        self.assertEqual(status["code"], "DENIED_MODEL_IO_INTEGRITY")


class IntegrityRecheckTest(IntegrityRecheckPart, unittest.TestCase):
    """The read-only ``integrity/recheck`` loopback op (task 3.5); cases in
    ``tests/integrity_recheck_cases/recheck_modes.py``. Mounted here rather than in a root module of
    its own because ``tests/lane_manifest.py`` is orchestrator-owned and an unregistered root
    ``test_*.py`` fails every lane at import; this module already owns the supervisor's integrity
    gate and is in the ``core`` lane."""


class EngineVectorHealthTest(EngineVectorHealthPart, unittest.TestCase):
    """The derived-vector plane on the daemon status surface (task 3.8); cases in
    ``tests/vector_health_cases/engine_status.py``. Mounted here for the same reason
    ``IntegrityRecheckTest`` is: the boot integrity evaluation this task publishes is the one this
    module already owns, and a root ``test_*.py`` would need an edit to the orchestrator-owned
    ``tests/lane_manifest.py``."""


class ModelIOConsumerMapTest(ModelIOConsumerMapPart, unittest.TestCase):
    """Every readiness consumer names the domain it depends on, and the retired flat flag has no
    live reference left anywhere (task 3.4); cases in ``tests/readiness_cases/consumer_map.py``.
    Mounted here for the same reason ``IntegrityRecheckTest`` is."""


class DenialEnvelopeTest(DenialEnvelopePart, unittest.TestCase):
    """The write-gate denial envelope names its domain and failing checks (CLAUDE F-02) and publishes
    the fallback eligibility the extension's read client keys on (D-06); cases in
    ``tests/denial_envelope_cases/envelope_fields.py``. Mounted here for the same reason
    ``IntegrityRecheckTest`` is: this module already owns the boot gate whose verdict the envelope
    projects."""


if __name__ == "__main__":
    unittest.main()
