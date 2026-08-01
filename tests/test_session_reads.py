"""Zero-process C7/C8/C10 session reads (plan D21 / P1R): byte-identical shapes, no daemon side effects.

The extension (and a CLI user) must browse the session list and model-I/O history with ZERO processes
running: no daemon, no single-instance lock, no control token, no telemetry. C7 ``session-list``, C8
``session-model-io``, and C10 ``session-events-read`` are pure DB reads that MUST return the byte-identical
JSON row shape the live loopback handlers return, because the extension falls back from loopback to
these CLI reads when no token/daemon is reachable and the two shapes must be indistinguishable.

Every DB touch runs in a subprocess pinned to a fresh isolated ``KAIZEN_REPO_ROOT`` (the suite idiom:
``paths.REPO_ROOT`` freezes at import, and a separate process exits deterministically, releasing the
Windows file handle before the next one opens the same database, so the shared test runner never opens
the scratch plane in-process). A
fixture-builder subprocess writes session/run/model-I/O rows, then emits the loopback-projection JSON
(``build_session_list`` / ``HistoryService.list_model_io`` -- the exact functions the daemon handlers call)
so this test can assert the out-of-process C7/C8 CLI reads are byte-identical to the daemon's shapes. Every
subprocess spawn is bounded by an explicit timeout (never unbounded, per the doc-example GOTCHA).
"""

from __future__ import annotations

import ast
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from tests._harness import KAIZEN, REPO_ROOT, kaizen, run

# The ARC-068 receipt proof set. ``ReceiptC7ProjectionPart`` is composed below; the other four are
# ``TestCase`` subclasses that unittest collects from this namespace directly, which is how they
# reach the core lane -- ``tests/lane_manifest.py`` names root modules, so a subpackage class that
# no root module binds is written and never run. This module owns them because the receipt is a
# session read's evidence: C7 is the surface a client recovers a lost request through.
from tests.session_receipt_cases.replay_matrix import (  # noqa: F401 -- collected by name
    ReceiptC7ProjectionPart,
    ReceiptContentTest,
    ReceiptOrderingTest,
    ReceiptReplayMatrixTest,
    ReceiptSingleTransactionTest,
)
from tests.session_receipt_cases.resume_denial import (  # noqa: F401 -- collected by name
    ResumeReceiptDenialTest,
)
from tests.session_receipt_cases.two_phase_intent import (  # noqa: F401 -- collected by name
    RequestIntentContentTest,
    RequestIntentCrashTest,
    RequestIntentOrderingTest,
    RequestIntentReconcileTest,
)


# The fixture-builder runs in the child process pinned to the scratch plane. It writes a fully-valid
# closed session (rated, so thread_rating/rating_updated_at are exercised) plus a driven linked run and one
# outbound model-I/O occurrence, then prints, on tagged lines, the loopback-handler JSON for session/list
# and for session/model-io (metadata + one exact chunk). Those are the daemon's authoritative shapes; the
# test compares the out-of-process C7/C8/C10 CLI reads against them byte-for-byte.
_FIXTURE_BUILDER = r"""
import hashlib, json, os, sys, threading
sys.path.insert(0, os.environ["KAIZEN_REPO_ROOT_REPO"])
from kaizen_components import db

db.write_tx(lambda conn, attempt: conn.execute(
    "INSERT INTO agent_sessions (id,created_at,controller,mode,auth_mode,state,summary,content_hash,"
    "title,engine,user_rating,user_rating_updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
    ("as_reads_fixture", "2026-07-20T00:00:00+00:00", "kaizen", "orchestrate", "none", "closed",
     "fixture summary", "hash-1", "fixture thread", "local_llm", "poor", "2026-07-20T00:01:00+00:00")))
db.write_tx(lambda conn, attempt: conn.execute(
    "INSERT INTO agent_runs (id,created_at,agent_type,surface,summary,body,content_hash,session_id,state,engine,model) "
    "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
    ("ar_reads_fixture", "2026-07-20T00:00:01+00:00", "other", "app-server", "run summary", "run body",
     "hash-2", "as_reads_fixture", "running", "codex", "codex-fixture")))
event_rows = [
    ("ev-1", 1, "profile", "point", "profile", None, None, json.dumps({"effective": {"model": "codex-fixture"}})),
    ("ev-2", 2, "chat_message", "point", "user", None, None, json.dumps({"role": "user", "text": "hello", "source": "driven"})),
    ("ev-3", 3, "turn", "open", "turn", "turn-1", None, json.dumps({"turn_id": "turn-1"})),
    ("ev-4", 4, "chat_message", "point", "assistant", None, None, json.dumps({"role": "assistant", "text": "answer", "source": "driven"})),
    ("ev-5", 5, "turn", "close_ok", "turn done", "turn-1", None, json.dumps({"turn_id": "turn-1"})),
    ("ev-6", 6, "finalization", "close_ok", "done", None, None, ""),
    ("ev-7", 7, "status", "point", "legacy oversized", None, None, "x" * (1 << 20)),
]
db.write_tx(lambda conn, attempt: conn.executemany(
    "INSERT INTO agent_events (id,created_at,agent_run_id,sequence_no,event_kind,marker,summary,"
    "correlation_id,code,body,content_hash) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
    [(event_id, "2026-07-20T00:00:02+00:00", "ar_reads_fixture", sequence_no, kind, marker, summary,
      correlation_id, code, body, "event-hash-" + str(sequence_no))
     for event_id, sequence_no, kind, marker, summary, correlation_id, code, body in event_rows]))

db.write_tx(lambda conn, attempt: conn.execute(
    "INSERT INTO agent_sessions (id,created_at,controller,mode,auth_mode,state,summary,content_hash,"
    "title,engine) VALUES (?,?,?,?,?,?,?,?,?,?)",
    ("as_observed_fixture", "2026-07-20T00:02:00+00:00", "observed", "orchestrate", "none", "closed",
     "observed fixture", "hash-observed-1", "observed fixture", "claude")))
db.write_tx(lambda conn, attempt: conn.execute(
    "INSERT INTO agent_runs (id,created_at,agent_type,surface,summary,body,content_hash,session_id,state,engine,model) "
    "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
    ("ar_observed_fixture", "2026-07-20T00:02:01+00:00", "claude", "cli", "observed run", "run body",
     "hash-observed-2", "as_observed_fixture", "running", "claude", "claude-fixture")))
observed_rows = [
    ("obs-1", 1, "chat_message", "point", "user", json.dumps({"role": "user", "text": "observe", "source": "observed"})),
    ("obs-2", 2, "provider_activity", "point", "provider activity", json.dumps({
        "provider_io_id": "pio-1", "capture_kind": "visible_reasoning_summary",
        "visibility": "displayed_to_user", "provider_id": "claude", "transport_id": "claude-cli",
        "display_text": "provider-visible summary",
    })),
    ("obs-3", 3, "chat_message", "point", "assistant", json.dumps({"role": "assistant", "text": "observed answer", "source": "observed"})),
    ("obs-4", 4, "finalization", "close_ok", "done", ""),
]
db.write_tx(lambda conn, attempt: conn.executemany(
    "INSERT INTO agent_events (id,created_at,agent_run_id,sequence_no,event_kind,marker,summary,body,content_hash) "
    "VALUES (?,?,?,?,?,?,?,?,?)",
    [(event_id, "2026-07-20T00:02:02+00:00", "ar_observed_fixture", sequence_no, kind, marker, summary,
      body, "observed-hash-" + str(sequence_no))
     for event_id, sequence_no, kind, marker, summary, body in observed_rows]))

from kaizen_components.orchestration.model_io_store import ModelIOStore
store = ModelIOStore()
payload = b'{"model":"fixture","messages":[{"role":"user","content":"hi"}]}'
prepared = store.prepare_outbound(
    session_id="as_reads_fixture", agent_run_id="ar_reads_fixture", source_event_id="query-1",
    boundary_kind="query_configuration", payload=payload, context_sha256=hashlib.sha256(payload).hexdigest(),
)
model_io_id = prepared["model_io_id"]

# The loopback session/list handler delegates to build_session_list with EMPTY live state when no engine is
# driving (which is exactly the zero-process case); replicate that call to capture the daemon's shape.
from kaizen_components.orchestration.history_service import HistoryService, build_session_list
from kaizen_components.orchestration.model_io_store import ModelIOStore as _Store
from kaizen_components.orchestration.session_reads import (
    _normalize_engine, _profile_event_max_turns, _validate_list_request,
    _LOOPBACK_RESPONSE_BUDGET,
)

list_args = {"controller": "driven", "limit": 100}
loopback_list = build_session_list(
    db, list_args, live_turn_states={}, live_session_ids=set(),
    validate_list_request=_validate_list_request,
    profile_event_max_turns=_profile_event_max_turns,
    normalize_engine=_normalize_engine, response_budget=_LOOPBACK_RESPONSE_BUDGET,
)

service = HistoryService(_Store())
loopback_meta = service.list_model_io({"agent_run_id": "ar_reads_fixture", "limit": 100})
loopback_chunk = service.list_model_io(
    {"agent_run_id": "ar_reads_fixture", "model_io_id": model_io_id, "index": 0}
)

from kaizen_components.orchestration.supervisor import Supervisor
supervisor = Supervisor.__new__(Supervisor)
supervisor._driven = {}
supervisor._driven_lock = threading.RLock()
supervisor._clock = None
supervisor._sleep = None
loopback_events = supervisor._handle_session_events(
    {"agent_run_id": "ar_reads_fixture", "since": 0, "limit": 6, "wait": 0}
)
loopback_oversized = supervisor._handle_session_events(
    {"agent_run_id": "ar_reads_fixture", "since": 6, "limit": 1, "wait": 0}
)
loopback_observed = supervisor._handle_session_events(
    {"agent_run_id": "ar_observed_fixture", "since": 0, "limit": 100, "wait": 0}
)

# W4 engine-first poll reads: session/digest (R0) and session/timeline (C5) reuse the CLI read
# functions verbatim, so the loopback handler shape and the CLI shape are identical by construction;
# capture the handler outputs (including the C5 deny path, which returns the denial payload instead
# of raising) so the test can prove that construction byte-for-byte.
loopback_digest = supervisor._handle_session_digest({})
loopback_timeline = supervisor._handle_session_timeline({"session_id": "as_reads_fixture"})
loopback_timeline_denied = supervisor._handle_session_timeline({})

# Reads are served under a CLOSED model/provider write gate: the `model_provider_writes` domain guards
# durable *writes*, so gating the read handlers on it only hides history that is already committed and
# readable through the zero-process C8 path. Build a supervisor whose gate is closed and capture what its
# read and capture handlers produce, so the test can prove reads serve (and surface their own read faults)
# while every capture path stays denied.
from kaizen_components.orchestration.provider_io_store import ProviderIOStore

gated = Supervisor.__new__(Supervisor)
gated._gate_domains = {}
gated._model_io_status = {"ready": False, "code": "DENIED_MODEL_IO_INTEGRITY", "invariants": []}
gated._history_service = service
gated._provider_io_store = ProviderIOStore()
gated.log = lambda message: None

gated_meta = gated._handle_session_model_io({"agent_run_id": "ar_reads_fixture", "limit": 100})
gated_chunk = gated._handle_session_model_io(
    {"agent_run_id": "ar_reads_fixture", "model_io_id": model_io_id, "index": 0}
)
gated_model_io_fault = gated._handle_session_model_io({"agent_run_id": "ar_reads_fixture", "nope": 1})
gated_provider_io = gated._handle_session_provider_io({"agent_run_id": "ar_reads_fixture", "limit": 100})
gated_provider_io_fault = gated._handle_session_provider_io({"provider_io_id": "pio-absent", "index": 0})
gated_capture = gated._handle_capture_record({"event": {}, "payload": ""})
gated_capture_pair = gated._handle_capture_record_pair({"pair": {}, "member": "", "chunk": {}})

print("MODEL_IO_ID " + model_io_id)
print("LOOPBACK_LIST " + json.dumps(loopback_list, ensure_ascii=True, sort_keys=True))
print("LOOPBACK_META " + json.dumps(loopback_meta, ensure_ascii=True, sort_keys=True))
print("LOOPBACK_CHUNK " + json.dumps(loopback_chunk, ensure_ascii=True, sort_keys=True))
print("LOOPBACK_EVENTS " + json.dumps(loopback_events, ensure_ascii=True, sort_keys=True))
print("LOOPBACK_OVERSIZED " + json.dumps(loopback_oversized, ensure_ascii=True, sort_keys=True))
print("LOOPBACK_OBSERVED " + json.dumps(loopback_observed, ensure_ascii=True, sort_keys=True))
print("LOOPBACK_DIGEST " + json.dumps(loopback_digest, ensure_ascii=True, sort_keys=True))
print("LOOPBACK_TIMELINE " + json.dumps(loopback_timeline, ensure_ascii=True, sort_keys=True))
print("LOOPBACK_TIMELINE_DENIED " + json.dumps(loopback_timeline_denied, ensure_ascii=True, sort_keys=True))
print("GATED_META " + json.dumps(gated_meta, ensure_ascii=True, sort_keys=True))
print("GATED_CHUNK " + json.dumps(gated_chunk, ensure_ascii=True, sort_keys=True))
print("GATED_MODEL_IO_FAULT " + json.dumps(gated_model_io_fault, ensure_ascii=True, sort_keys=True))
print("GATED_PROVIDER_IO_FAULT " + json.dumps(gated_provider_io_fault, ensure_ascii=True, sort_keys=True))
print("GATED_PROVIDER_IO " + json.dumps(gated_provider_io, ensure_ascii=True, sort_keys=True))
print("GATED_CAPTURE_PAIR " + json.dumps(gated_capture_pair, ensure_ascii=True, sort_keys=True))
print("GATED_CAPTURE " + json.dumps(gated_capture, ensure_ascii=True, sort_keys=True))
"""

_SCHEMA_IDENTITY_UPDATE = r"""
import os, sys
sys.path.insert(0, os.environ["KAIZEN_REPO_ROOT_REPO"])
from kaizen_components import db

column, value = sys.argv[1:3]
if column not in {"manifest_hash", "migration_id"}:
    raise ValueError("unsupported schema identity column")
conn = db.connect()
try:
    conn.execute(f"UPDATE schema_version SET {column} = ? WHERE id = 'current'", (value,))
    conn.commit()
finally:
    conn.close()
"""


def _canonical(value: object) -> str:
    """Return a key-sorted canonical JSON string so two response dicts compare byte-for-byte."""
    return json.dumps(value, ensure_ascii=True, sort_keys=True)


class ZeroProcessSessionReadsTest(unittest.TestCase):
    """C7/C8/C10 CLI reads equal loopback shapes and leave zero daemon artifacts behind."""

    def setUp(self) -> None:
        self.root = Path(tempfile.mkdtemp(prefix="kaizen-c7c8-"))
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        rc, payload = kaizen(self.root, "K1")
        self.assertEqual(rc, 0, payload)
        self.fixture = self._build_fixture()

    def _build_fixture(self) -> dict[str, object]:
        """Run the fixture builder in the scratch plane and return the daemon-shape captures + model_io id."""
        env = dict(os.environ)
        env["KAIZEN_REPO_ROOT"] = str(self.root)
        env["KAIZEN_REPO_ROOT_REPO"] = str(REPO_ROOT)
        proc = subprocess.run(
            [sys.executable, "-c", _FIXTURE_BUILDER],
            capture_output=True, text=True, encoding="utf-8",
            cwd=str(REPO_ROOT), env=env, timeout=120.0,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        captured: dict[str, object] = {}
        for line in proc.stdout.splitlines():
            if line.startswith("MODEL_IO_ID "):
                captured["model_io_id"] = line[len("MODEL_IO_ID "):]
            elif line.startswith("LOOPBACK_LIST "):
                captured["list"] = json.loads(line[len("LOOPBACK_LIST "):])
            elif line.startswith("LOOPBACK_META "):
                captured["meta"] = json.loads(line[len("LOOPBACK_META "):])
            elif line.startswith("LOOPBACK_CHUNK "):
                captured["chunk"] = json.loads(line[len("LOOPBACK_CHUNK "):])
            elif line.startswith("LOOPBACK_EVENTS "):
                captured["events"] = json.loads(line[len("LOOPBACK_EVENTS "):])
            elif line.startswith("LOOPBACK_OVERSIZED "):
                captured["oversized"] = json.loads(line[len("LOOPBACK_OVERSIZED "):])
            elif line.startswith("LOOPBACK_OBSERVED "):
                captured["observed"] = json.loads(line[len("LOOPBACK_OBSERVED "):])
            elif line.startswith("LOOPBACK_DIGEST "):
                captured["digest"] = json.loads(line[len("LOOPBACK_DIGEST "):])
            elif line.startswith("LOOPBACK_TIMELINE_DENIED "):
                captured["timeline_denied"] = json.loads(line[len("LOOPBACK_TIMELINE_DENIED "):])
            elif line.startswith("LOOPBACK_TIMELINE "):
                captured["timeline"] = json.loads(line[len("LOOPBACK_TIMELINE "):])
            elif line.startswith("GATED_META "):
                captured["gated_meta"] = json.loads(line[len("GATED_META "):])
            elif line.startswith("GATED_CHUNK "):
                captured["gated_chunk"] = json.loads(line[len("GATED_CHUNK "):])
            elif line.startswith("GATED_MODEL_IO_FAULT "):
                captured["gated_model_io_fault"] = json.loads(line[len("GATED_MODEL_IO_FAULT "):])
            elif line.startswith("GATED_PROVIDER_IO_FAULT "):
                captured["gated_provider_io_fault"] = json.loads(line[len("GATED_PROVIDER_IO_FAULT "):])
            elif line.startswith("GATED_PROVIDER_IO "):
                captured["gated_provider_io"] = json.loads(line[len("GATED_PROVIDER_IO "):])
            elif line.startswith("GATED_CAPTURE_PAIR "):
                captured["gated_capture_pair"] = json.loads(line[len("GATED_CAPTURE_PAIR "):])
            elif line.startswith("GATED_CAPTURE "):
                captured["gated_capture"] = json.loads(line[len("GATED_CAPTURE "):])
        for key in ("model_io_id", "list", "meta", "chunk", "events", "oversized", "observed",
                    "digest", "timeline", "timeline_denied", "gated_meta", "gated_chunk",
                    "gated_model_io_fault", "gated_provider_io", "gated_provider_io_fault",
                    "gated_capture", "gated_capture_pair"):
            self.assertIn(key, captured, f"fixture builder never emitted {key}: {proc.stdout}\n{proc.stderr}")
        return captured

    def _update_schema_identity(self, column: str, value: str) -> None:
        env = dict(os.environ)
        env["KAIZEN_REPO_ROOT"] = str(self.root)
        env["KAIZEN_REPO_ROOT_REPO"] = str(REPO_ROOT)
        proc = subprocess.run(
            [sys.executable, "-c", _SCHEMA_IDENTITY_UPDATE, column, value],
            capture_output=True, text=True, encoding="utf-8",
            cwd=str(REPO_ROOT), env=env, timeout=30.0,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)

    # --- C7 session-list parity -------------------------------------------------------------------

    def test_c7_session_list_is_byte_identical_to_the_loopback_shape(self) -> None:
        rc, payload = kaizen(self.root, "C7", "--controller", "driven", "--limit", "100")
        self.assertEqual(rc, 0, payload)
        self.assertEqual(payload["status"], "OK")
        # The daemon's session/list projection and the C7 zero-process read share build_session_list, so the
        # response is byte-identical, including thread_rating, rating_updated_at, runs, resumable, fidelity.
        self.assertEqual(_canonical(payload), _canonical(self.fixture["list"]))
        entry = payload["sessions"][0]
        for field in ("thread_rating", "rating_updated_at", "runs", "resumable"):
            self.assertIn(field, entry)
        self.assertEqual(entry["thread_rating"], "poor")
        self.assertEqual(entry["rating_updated_at"], "2026-07-20T00:01:00+00:00")

    def test_c7_default_and_alias_forms_agree(self) -> None:
        # The alias name and the bare code select the same read; an unfiltered read still returns the row.
        rc_code, by_code = kaizen(self.root, "C7")
        rc_alias, by_alias = kaizen(self.root, "session-list")
        self.assertEqual((rc_code, rc_alias), (0, 0), (by_code, by_alias))
        self.assertEqual(_canonical(by_code), _canonical(by_alias))
        self.assertEqual(by_code["sessions_total"], 2)

    # --- W4 session/digest + session/timeline parity (loopback reuses the CLI reads verbatim) ------

    def test_session_digest_loopback_shape_is_byte_identical_to_the_r0_cli_read(self) -> None:
        rc, payload = kaizen(self.root, "R0")
        self.assertEqual(rc, 0, payload)
        self.assertEqual(payload["status"], "OK")
        self.assertEqual(_canonical(payload), _canonical(self.fixture["digest"]))

    def test_session_timeline_loopback_shape_is_byte_identical_to_the_c5_cli_read(self) -> None:
        rc, payload = kaizen(self.root, "C5", "--session-id", "as_reads_fixture")
        self.assertEqual(rc, 0, payload)
        self.assertEqual(payload["session"]["id"], "as_reads_fixture")
        self.assertEqual(_canonical(payload), _canonical(self.fixture["timeline"]))

    def test_session_timeline_denial_payload_matches_the_c5_cli_denial(self) -> None:
        # The loopback handler returns the denial payload instead of raising. The CLI emit layer
        # appends exit_code to every denial; loopback denials never carry it (uniform across all
        # loopback handlers), so parity here is the payload minus that emit-layer field.
        rc, payload = kaizen(self.root, "C5")
        self.assertEqual(rc, 2, payload)
        cli_denial = {key: value for key, value in payload.items() if key != "exit_code"}
        self.assertEqual(_canonical(cli_denial), _canonical(self.fixture["timeline_denied"]))
        self.assertEqual(payload["code"], "DENIED_SESSION_ID_REQUIRED")

    def test_c7_missing_db_returns_empty_without_initializing_a_plane(self) -> None:
        empty_root = Path(tempfile.mkdtemp(prefix="kaizen-c7-empty-"))
        self.addCleanup(shutil.rmtree, empty_root, ignore_errors=True)
        rc, payload = kaizen(empty_root, "C7")
        self.assertEqual(rc, 0, payload)
        self.assertEqual(payload, {
            "status": "OK", "sessions": [], "truncated": False,
            "sessions_returned": 0, "sessions_total": 0, "sessions_omitted": 0,
        })
        self.assertFalse((empty_root / "AI" / "db" / "kaizen.db").exists())

    def test_c7_manifest_only_drift_keeps_history_readable(self) -> None:
        self._update_schema_identity("manifest_hash", "reviewed-additive-v1-stale-manifest")
        rc, payload = kaizen(self.root, "C7", "--controller", "driven", "--limit", "100")
        self.assertEqual(rc, 0, payload)
        self.assertEqual(payload["status"], "OK")
        self.assertEqual(_canonical(payload), _canonical(self.fixture["list"]))

    def test_history_reads_reject_mismatched_migration_identity(self) -> None:
        self._update_schema_identity("migration_id", "unsupported-schema-identity")
        for command, expected_rc in (
            (("C7",), 1),
            (("C8", "--agent-run-id", "ar_reads_fixture"), 0),
            (("C10", "--agent-run-id", "ar_reads_fixture"), 1),
        ):
            with self.subTest(command=command):
                rc, payload = kaizen(self.root, *command)
                self.assertEqual(rc, expected_rc, payload)
                self.assertEqual(payload["code"], "DENIED_SCHEMA_STATUS")

    # --- C8 session-model-io parity ---------------------------------------------------------------

    def test_c8_metadata_is_byte_identical_to_the_loopback_shape(self) -> None:
        rc, payload = kaizen(self.root, "C8", "--agent-run-id", "ar_reads_fixture", "--limit", "100")
        self.assertEqual(rc, 0, payload)
        self.assertEqual(payload["status"], "OK")
        self.assertEqual(_canonical(payload), _canonical(self.fixture["meta"]))
        self.assertEqual(payload["entries"][0]["id"], self.fixture["model_io_id"])

    def test_c8_manifest_only_drift_keeps_model_io_readable(self) -> None:
        self._update_schema_identity("manifest_hash", "reviewed-additive-v1-stale-manifest")
        rc, payload = kaizen(self.root, "C8", "--agent-run-id", "ar_reads_fixture", "--limit", "100")
        self.assertEqual(rc, 0, payload)
        self.assertEqual(payload["status"], "OK")
        self.assertEqual(_canonical(payload), _canonical(self.fixture["meta"]))

    def test_c8_one_chunk_is_byte_identical_to_the_loopback_shape(self) -> None:
        model_io_id = str(self.fixture["model_io_id"])
        rc, payload = kaizen(
            self.root, "C8", "--agent-run-id", "ar_reads_fixture", "--model-io-id", model_io_id, "--index", "0",
        )
        self.assertEqual(rc, 0, payload)
        self.assertEqual(payload["status"], "OK")
        self.assertEqual(_canonical(payload), _canonical(self.fixture["chunk"]))
        self.assertEqual(payload["chunk"]["transfer_id"], model_io_id)
        self.assertEqual(payload["chunk"]["index"], 0)

    # --- gate-closed loopback reads (the write gate must never darken history) ---------------------

    def test_gate_closed_session_model_io_is_byte_identical_to_the_c8_cli_read(self) -> None:
        # The `model_provider_writes` gate covers durable WRITES. History already committed stays readable through the
        # zero-process C8 path regardless, so a live-but-gated daemon that refused the same read would
        # make the loopback and CLI shapes diverge -- the one thing this module exists to forbid.
        rc, cli_meta = kaizen(self.root, "C8", "--agent-run-id", "ar_reads_fixture", "--limit", "100")
        self.assertEqual(rc, 0, cli_meta)
        self.assertEqual(_canonical(self.fixture["gated_meta"]), _canonical(cli_meta))
        self.assertEqual(_canonical(self.fixture["gated_meta"]), _canonical(self.fixture["meta"]))

        model_io_id = str(self.fixture["model_io_id"])
        rc, cli_chunk = kaizen(
            self.root, "C8", "--agent-run-id", "ar_reads_fixture", "--model-io-id", model_io_id, "--index", "0",
        )
        self.assertEqual(rc, 0, cli_chunk)
        self.assertEqual(_canonical(self.fixture["gated_chunk"]), _canonical(cli_chunk))
        self.assertEqual(self.fixture["gated_chunk"]["chunk"]["transfer_id"], model_io_id)

    def test_gate_closed_session_provider_io_serves_instead_of_reporting_the_write_gate(self) -> None:
        served = self.fixture["gated_provider_io"]
        self.assertEqual(served["status"], "OK", served)
        # A genuine read fault keeps its own code under the closed gate. This is what proves the handler
        # really reached the store rather than short-circuiting: the write gate answers every request with
        # DENIED_PROVIDER_IO_PERSISTENCE, which would mask NOT_FOUND and every other read fault.
        fault = self.fixture["gated_provider_io_fault"]
        self.assertEqual(fault["status"], "DENIED", fault)
        self.assertEqual(fault["code"], "DENIED_PROVIDER_IO_NOT_FOUND")
        model_io_fault = self.fixture["gated_model_io_fault"]
        self.assertEqual(model_io_fault["status"], "DENIED", model_io_fault)
        self.assertEqual(model_io_fault["code"], "DENIED_MODEL_IO_HISTORY_ARGS")

    def test_gate_closed_capture_stays_denied(self) -> None:
        # Reads open, writes shut: the same closed gate that now serves history must still refuse every
        # capture path, and must refuse it *at the gate* rather than by falling through to field validation.
        for name in ("gated_capture", "gated_capture_pair"):
            with self.subTest(handler=name):
                payload = self.fixture[name]
                self.assertEqual(payload["status"], "DENIED", payload)
                self.assertEqual(payload["code"], "DENIED_MODEL_IO_INTEGRITY", payload)

    # --- C10 session-events parity ---------------------------------------------------------------

    def test_c10_durable_page_is_byte_identical_to_the_loopback_shape(self) -> None:
        rc, payload = kaizen(
            self.root, "C10", "--agent-run-id", "ar_reads_fixture", "--since", "0", "--limit", "6",
        )
        self.assertEqual(rc, 0, payload)
        self.assertEqual(_canonical(payload), _canonical(self.fixture["events"]))
        self.assertEqual(payload["cursor"], 6)
        self.assertEqual(payload["controller"], "driven")
        self.assertEqual(payload["terminal_state"], "success")
        assistant = next(event for event in payload["events"] if event["summary"] == "assistant")
        self.assertEqual((assistant["provider"], assistant["model"]), ("codex", "codex-fixture"))

    def test_c10_manifest_only_drift_keeps_event_replay_readable(self) -> None:
        self._update_schema_identity("manifest_hash", "reviewed-additive-v1-stale-manifest")
        rc, payload = kaizen(
            self.root, "C10", "--agent-run-id", "ar_reads_fixture", "--since", "0", "--limit", "6",
        )
        self.assertEqual(rc, 0, payload)
        self.assertEqual(_canonical(payload), _canonical(self.fixture["events"]))

    def test_manifest_only_drift_leaves_both_the_read_and_the_write_open(self) -> None:
        """Inverted by plan task 3.9, deliberately: this probe asserted the behaviour ARC-067 removes.

        It required ``DENIED_SCHEMA_DRIFT`` on a manifest-only drift. Under ARC-067 a stored identity
        that moved while every declared object stayed identical is an identity-input change, and the
        write gate classifies objects rather than trusting the hash. The probe still earns its place:
        it now pins that this class opens the write gate WITHOUT the manual command that used to be
        required, which is the property Stage 4.1 deploys against.
        """

        self._update_schema_identity("manifest_hash", "reviewed-additive-v1-stale-manifest")
        read_rc, read_payload = kaizen(self.root, "C7")
        write_rc, write_payload = kaizen(
            self.root, "W1", "--title", "identity-only drift", "--summary", "write gate regression probe",
            "--body", "manifest-only drift reconciles rather than blocking",
        )
        self.assertEqual(read_rc, 0, read_payload)
        self.assertEqual(write_rc, 0, write_payload)
        status_rc, status = kaizen(self.root, "K2")
        self.assertEqual(status_rc, 0, status)
        self.assertFalse(status["schema"]["manifest_match"], status)
        self.assertEqual(status["schema_difference"]["classes"], ["identity_only"], status)

    def test_c10_pages_gaplessly_and_alias_matches(self) -> None:
        rc_first, first = kaizen(
            self.root, "C10", "--agent-run-id", "ar_reads_fixture", "--since", "0", "--limit", "2",
        )
        rc_second, second = kaizen(
            self.root, "session-events-read", "--agent-run-id", "ar_reads_fixture",
            "--since", str(first["cursor"]), "--limit", "2",
        )
        self.assertEqual((rc_first, rc_second), (0, 0), (first, second))
        self.assertEqual([event["sequence_no"] for event in first["events"]], [1, 2])
        self.assertEqual([event["sequence_no"] for event in second["events"]], [3, 4])
        self.assertEqual((first["cursor"], second["cursor"]), (2, 4))

    def test_c10_oversized_legacy_body_matches_loopback_omission_shape(self) -> None:
        rc, payload = kaizen(
            self.root, "C10", "--agent-run-id", "ar_reads_fixture", "--since", "6", "--limit", "1",
        )
        self.assertEqual(rc, 0, payload)
        self.assertEqual(_canonical(payload), _canonical(self.fixture["oversized"]))
        self.assertEqual(payload["cursor"], 7)
        self.assertTrue(payload["body_omitted"])
        self.assertEqual(payload["events"][0]["body_omission_code"], "PAYLOAD_TOO_LARGE")

    def test_c10_observed_provider_activity_and_reply_attribution_match_loopback(self) -> None:
        rc, payload = kaizen(
            self.root, "C10", "--agent-run-id", "ar_observed_fixture", "--since", "0", "--limit", "100",
        )
        self.assertEqual(rc, 0, payload)
        self.assertEqual(_canonical(payload), _canonical(self.fixture["observed"]))
        self.assertEqual(payload["controller"], "observed")
        self.assertEqual(payload["events"][1]["event_kind"], "provider_activity")
        assistant = payload["events"][2]
        self.assertEqual((assistant["provider"], assistant["model"]), ("claude", "claude-fixture"))

    def test_c10_validates_durable_only_request_fields(self) -> None:
        for command, code in (
            (("C10",), "DENIED_AGENT_RUN_REQUIRED"),
            (("C10", "--agent-run-id", "ar_reads_fixture", "--since", "-1"), "DENIED_EVENTS_CURSOR_INVALID"),
            (("C10", "--agent-run-id", "ar_reads_fixture", "--limit", "-1"), "DENIED_EVENTS_LIMIT_INVALID"),
        ):
            with self.subTest(command=command):
                rc, payload = kaizen(self.root, *command)
                self.assertEqual(rc, 0, payload)
                self.assertEqual(payload["code"], code)

    def test_c10_missing_db_denies_without_initializing_a_plane(self) -> None:
        empty_root = Path(tempfile.mkdtemp(prefix="kaizen-c10-empty-"))
        self.addCleanup(shutil.rmtree, empty_root, ignore_errors=True)
        rc, payload = kaizen(empty_root, "C10", "--agent-run-id", "missing-run")
        self.assertEqual(rc, 0, payload)
        self.assertEqual(payload["code"], "DENIED_AGENT_RUN_NOT_DRIVEN")
        self.assertFalse((empty_root / "AI" / "db" / "kaizen.db").exists())

    def test_zero_process_read_module_has_no_supervisor_import(self) -> None:
        path = REPO_ROOT / "kaizen_components" / "orchestration" / "session_reads.py"
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        imports = [
            node.module or ""
            for node in ast.walk(tree)
            if isinstance(node, ast.ImportFrom)
        ] + [
            alias.name
            for node in ast.walk(tree)
            if isinstance(node, ast.Import)
            for alias in node.names
        ]
        self.assertFalse(any(name.endswith("supervisor") for name in imports), imports)

    # --- zero-process invariants ------------------------------------------------------------------

    def _runtime_entries(self) -> list[str]:
        """Return the names under the orchestration runtime dir (lock/token/addr artifacts a daemon leaves)."""
        runtime = self.root / "AI" / "work" / "orchestration" / "runtime"
        if not runtime.exists():
            return []
        return sorted(path.name for path in runtime.iterdir())

    def test_c7_c8_and_c10_create_no_daemon_runtime_artifacts_and_never_claim_the_lock(self) -> None:
        # A pure read must not create the single-instance pidfile, the control token, a TCP addr file, or
        # any process lock -- nothing that would collide with or masquerade as a live daemon.
        self.assertEqual(self._runtime_entries(), [], "runtime artifacts existed before the reads ran")
        model_io_id = str(self.fixture["model_io_id"])
        commands = (
            ("C7",),
            ("C7", "--controller", "driven"),
            ("C8", "--agent-run-id", "ar_reads_fixture"),
            ("C8", "--agent-run-id", "ar_reads_fixture", "--model-io-id", model_io_id, "--index", "0"),
            ("C10", "--agent-run-id", "ar_reads_fixture"),
        )
        for command in commands:
            with self.subTest(command=command):
                rc, payload = kaizen(self.root, *command)
                self.assertEqual(rc, 0, payload)
        # No pidfile / control.token / control.addr / control.sock / supervisor.lock was ever minted.
        forbidden = {"supervisor.pid", "control.token", "control.addr", "control.sock", "supervisor.lock",
                     "owned_runs.json"}
        self.assertEqual(set(self._runtime_entries()) & forbidden, set(), self._runtime_entries())

    def test_c7_c8_and_c10_succeed_with_no_daemon_running(self) -> None:
        # A status probe proves nothing is listening; the reads still succeed (they never require a daemon).
        status = run(self.root, "daemon", "status", "--json", timeout=30.0)
        self.assertEqual(status.returncode, 0, status.stderr)
        self.assertFalse(json.loads(status.stdout)["running"])
        rc7, list_payload = kaizen(self.root, "C7")
        rc8, meta_payload = kaizen(self.root, "C8", "--agent-run-id", "ar_reads_fixture")
        rc10, events_payload = kaizen(self.root, "C10", "--agent-run-id", "ar_reads_fixture")
        self.assertEqual((rc7, rc8, rc10), (0, 0, 0), (list_payload, meta_payload, events_payload))
        self.assertEqual(list_payload["status"], "OK")
        self.assertEqual(meta_payload["status"], "OK")
        self.assertEqual(events_payload["status"], "OK")


# --- C7's request_receipt is now backed by a durable row (plan task 7.3) ------------------------


class ReceiptC7ProjectionTest(ReceiptC7ProjectionPart):
    """ARC-068: the receipt is a stored row with a state, and the legacy derived form still answers."""


if __name__ == "__main__":
    unittest.main()
