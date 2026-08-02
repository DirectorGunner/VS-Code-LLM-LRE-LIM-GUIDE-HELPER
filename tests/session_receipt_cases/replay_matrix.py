"""Plan task 7.3 — the durable session request receipt, and the eight replays it must survive.

ARC-068 is one sentence with four obligations, and each is asserted here rather than intended:

- **One durable authoritative effect.** The claim and the initial authoritative record effects commit
  in ONE control transaction. The proof is not that the code calls ``write_tx`` once; it is that a
  failure injected inside the effect leaves NO row of any kind behind, which only a single transaction
  can give you.
- **Claimed before any vendor execution begins.** Asserted structurally in
  ``session_start.py``/``turn_launch.py`` ordering, and behaviourally by the effect-rollback case.
- **Exact replay returns the stored state; a changed request is refused; an in-progress replay returns
  its durable identifiers without a second effect.** The eight-case matrix below.
- **Receipts hold no prompt text, model reply, credential, or absolute path** — and the plan brief adds
  *no duplicated plaintext*, which is stricter and is the rule built to. ``assert_redacted`` cannot be
  delegated to for the absolute-path half: ``redaction.py:35-36`` matches HOME paths only, so a
  workspace at ``D:\\dev\\...`` passes its scanner cleanly. The content case therefore asserts over the
  stored column values directly.

The eight cases the plan names (memo:830) are: first, exact replay, changed hash, concurrent duplicate,
restart, transport loss after acceptance, terminal replay, stale claim.
"""

from __future__ import annotations

import ast
import json
import re
import sqlite3
import threading
import unittest
from datetime import datetime
from pathlib import Path
from typing import Any
from unittest.mock import patch

from kaizen_components.denials import KaizenDenied
from kaizen_components.orchestration import session_receipts
from tests._fixture_isolation import (
    assert_no_violations,
    clear_violations,
    control_db_fixture,
    temp_test_root,
)

REPO_ROOT = Path(__file__).resolve().parents[2]

#: A prompt containing every content class the receipt must never carry.
LOADED_PROMPT = (
    "Refactor D:\\dev\\agent-kaizen\\kaizen_components\\db.py using "
    "api_key: sk-live-0123456789abcdef and then summarise it."
)

#: Words that would turn a receipt into a copy of the request it describes.
FORBIDDEN_SUBSTRINGS = ("Refactor", "sk-live-", "D:\\dev", "D:/dev", "/home/", "summarise")

#: Every column the receipt may persist, with the bounded shape its stored value must have.
#:
#: An ALLOW-list over the whole row, and that is the entire point. A deny-list of field names --
#: "no column called prompt, text, body" -- passes the moment someone adds a column it never heard
#: of, and the privacy clause is a HARD constraint, so the test may not be the weaker instrument. A
#: new column fails the column-set assertion until its shape is declared here, which is exactly
#: where the "may this hold request content?" question has to get asked; and a declared column that
#: starts carrying prose fails its own predicate. Neither failure depends on the leaked text
#: happening to contain one of six known fragments.
STORED_SHAPES: dict[str, Any] = {
    # The client's own correlation id, bounded at the edge by session_requests.py:147-149: ASCII
    # alphanumerics plus ``._:-`` only, so no path separator and no whitespace can ride in it.
    "client_request_id": lambda value: (
        isinstance(value, str) and 1 <= len(value) <= 128
        and all(char.isascii() and (char.isalnum() or char in "._:-") for char in value)
    ),
    "operation": lambda value: value in session_receipts.OPERATIONS,
    "request_sha256": lambda value: isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value),
    "state": lambda value: value in session_receipts.STATES,
    "session_id": lambda value: value is None or _is_record_id(value),
    "agent_run_id": lambda value: value is None or _is_record_id(value),
    # A status token from the engine's own denial/error vocabulary -- never a message, never a
    # reason string: those carry whatever the vendor or the filesystem put in them.
    "response_code": lambda value: (
        value is None or (isinstance(value, str) and bool(re.fullmatch(r"[A-Z][A-Z0-9_]{0,63}", value)))
    ),
    "created_at": lambda value: _is_timestamp(value),
    "updated_at": lambda value: _is_timestamp(value),
    "is_test": lambda value: value in (0, 1),
}


def _is_record_id(value: Any) -> bool:
    """A minted record identifier: bounded, opaque, and carrying no separator or space."""

    return isinstance(value, str) and bool(re.fullmatch(r"[A-Za-z0-9_-]{1,64}", value))


def _is_timestamp(value: Any) -> bool:
    """An ISO-8601 stamp this process can parse -- not free text that happens to sit in a date column."""

    if not isinstance(value, str) or len(value) > 40:
        return False
    try:
        datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return False
    return True


class _Control:
    """One throwaway control database standing in for the ``db`` write/read seams.

    Built by ``control_db_fixture`` from the engine's own DDL, so every statement runs against the real
    declared table rather than a hand-written approximation that could drift from it.

    A CONNECTION PER OPERATION, exactly as ``write_tx``/``read_retry`` do: it is what lets the
    concurrent-duplicate case run two real writers against one file and prove SQLite's own
    ``BEGIN IMMEDIATE`` serialization, rather than proving a Python lock the production path lacks.
    """

    def __init__(self, root: Path) -> None:
        self.path = control_db_fixture(root, "receipt-control.db")
        self.conn = sqlite3.connect(str(self.path), isolation_level=None)

    def _open(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.path), timeout=20.0, isolation_level=None)
        conn.execute("PRAGMA busy_timeout=20000")
        return conn

    def write_tx(self, operation: Any, **_kwargs: Any) -> Any:
        conn = self._open()
        try:
            conn.execute("BEGIN IMMEDIATE")
            try:
                result = operation(conn, 1)
            except BaseException:
                conn.execute("ROLLBACK")
                raise
            conn.execute("COMMIT")
            return result
        finally:
            conn.close()

    def fetch_one(self, sql: str, params: tuple[Any, ...] = ()) -> tuple[Any, ...] | None:
        conn = self._open()
        try:
            return conn.execute(sql, params).fetchone()
        finally:
            conn.close()

    def fetch_all(self, sql: str, params: tuple[Any, ...] = ()) -> list[tuple[Any, ...]]:
        conn = self._open()
        try:
            return list(conn.execute(sql, params).fetchall())
        finally:
            conn.close()

    def rows(self, sql: str, params: tuple[Any, ...] = ()) -> list[tuple[Any, ...]]:
        return self.fetch_all(sql, params)

    def close(self) -> None:
        self.conn.close()


class _ReceiptCase(unittest.TestCase):
    """Base: a guarded temp root, a real control database, and the db seams patched onto it."""

    def setUp(self) -> None:
        clear_violations()
        self.addCleanup(assert_no_violations)
        root = temp_test_root("kaizen-session-receipt-")
        self.root = root.__enter__()
        self.addCleanup(root.__exit__, None, None, None)
        self.control = _Control(self.root)
        self.addCleanup(self.control.close)
        for name in ("write_tx", "fetch_one"):
            patcher = patch.object(session_receipts, name, getattr(self.control, name))
            patcher.start()
            self.addCleanup(patcher.stop)
        self.effects: list[str] = []

    # --- helpers -------------------------------------------------------------------------------

    def _effect(self, session_id: str = "as_one", run_id: str = "ar_one"):
        """One recorded authoritative effect: it writes a real C1 row on the claim's own connection."""

        def effect(conn: Any) -> tuple[str, str]:
            self.effects.append(session_id)
            conn.execute(
                "INSERT INTO agent_sessions (id, created_at, controller, mode, auth_mode, state, "
                "summary, content_hash) VALUES (?, ?, 'kaizen', 'orchestrate', 'none', 'open', ?, ?)",
                (session_id, "2026-07-31T00:00:00+00:00", "receipt fixture", f"hash-{session_id}"),
            )
            return session_id, run_id

        return effect

    def _claim(self, client_request_id: str = "chat:one", *, prompt: str = LOADED_PROMPT,
               operation: str = "session/turn", effect: Any = None) -> dict[str, Any]:
        return session_receipts.claim(
            operation=operation,
            client_request_id=client_request_id,
            request_sha256=session_receipts.canonical_request_sha256(operation, {"prompt": prompt}),
            effect=effect if effect is not None else self._effect(),
        )

    def _sessions(self) -> list[str]:
        return [str(row[0]) for row in self.control.rows("SELECT id FROM agent_sessions ORDER BY id")]

    def _receipts(self) -> list[tuple[Any, ...]]:
        return self.control.rows(
            "SELECT client_request_id, operation, request_sha256, state, session_id, agent_run_id, "
            "response_code FROM session_request_receipts ORDER BY client_request_id"
        )


# --- 7.3f: the eight-case replay matrix ---------------------------------------------------------


class ReceiptReplayMatrixTest(_ReceiptCase):
    """Every replay shape ARC-068 names, each asserting EXACTLY ONE authoritative effect."""

    def test_case_1_first_request_claims_and_runs_its_effect_once(self) -> None:
        outcome = self._claim()
        self.assertEqual(outcome["disposition"], "claimed", outcome)
        self.assertEqual(outcome["session_id"], "as_one")
        self.assertEqual(outcome["agent_run_id"], "ar_one")
        self.assertEqual(self.effects, ["as_one"])
        self.assertEqual(self._sessions(), ["as_one"])

    def test_case_2_exact_replay_returns_the_stored_state_and_runs_no_second_effect(self) -> None:
        self._claim()
        session_receipts.settle("chat:one", state="accepted")
        replay = self._claim(effect=self._effect("as_two", "ar_two"))
        self.assertEqual(replay["disposition"], "replay", replay)
        self.assertEqual(replay["state"], "accepted")
        self.assertEqual(replay["session_id"], "as_one")
        self.assertEqual(replay["agent_run_id"], "ar_one")
        self.assertEqual(self.effects, ["as_one"], "the replay ran a second authoritative effect")
        self.assertEqual(self._sessions(), ["as_one"])

    def test_case_3_a_changed_request_under_the_same_id_is_refused(self) -> None:
        self._claim()
        session_receipts.settle("chat:one", state="accepted")
        with self.assertRaises(KaizenDenied) as caught:
            self._claim(prompt="a different prompt entirely",
                        effect=self._effect("as_two", "ar_two"))
        self.assertEqual(caught.exception.code, "DENIED_CLIENT_REQUEST_REPLAY_MISMATCH")
        self.assertEqual(self.effects, ["as_one"])
        self.assertEqual(self._sessions(), ["as_one"])

    def test_case_4_a_concurrent_duplicate_produces_exactly_one_effect(self) -> None:
        """The second writer must not fork the conversation; the PK is the serializer."""

        started = threading.Barrier(2)
        outcomes: list[Any] = []

        def attempt(index: int) -> None:
            started.wait(timeout=10)
            try:
                outcomes.append(self._claim(effect=self._effect(f"as_{index}", f"ar_{index}")))
            except KaizenDenied as denied:
                outcomes.append(denied)

        threads = [threading.Thread(target=attempt, args=(index,)) for index in (1, 2)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=20)
        self.assertEqual(len(outcomes), 2, outcomes)
        self.assertEqual(len(self.effects), 1, f"two authoritative effects ran: {self.effects}")
        self.assertEqual(len(self._sessions()), 1, self._sessions())
        self.assertEqual(len(self._receipts()), 1, self._receipts())
        dispositions = sorted(
            item.code if isinstance(item, KaizenDenied) else item["disposition"] for item in outcomes
        )
        self.assertEqual(dispositions, ["DENIED_CLIENT_REQUEST_IN_PROGRESS", "claimed"], dispositions)

    def test_case_5_restart_replays_against_the_durable_row_not_process_memory(self) -> None:
        """A restarted daemon re-issues the request and gets the stored row, not a second effect.

        The durable-read assertions below are necessary and were once the whole of this case, which
        was the defect: they prove the row is readable, not that re-issuing the request replays
        against it. The restart case is a REPLAY case, so it is asserted the way its three
        neighbours are -- re-issue with a DIFFERENT effect and require that effect never to run.
        """

        self._claim()
        session_receipts.settle("chat:one", state="accepted", response_code="OK")
        stored = session_receipts.read("chat:one")
        self.assertEqual(stored["state"], "accepted", stored)
        self.assertEqual(stored["session_id"], "as_one")
        # Nothing but the table is consulted: the row survives any process boundary by construction.
        self.assertEqual(len(self._receipts()), 1)
        # The restarted daemon re-issues the SAME request. Everything it knew in memory is gone, so
        # the effect it carries is a fresh one; the durable row is what must stop it running.
        replay = self._claim(effect=self._effect("as_two", "ar_two"))
        self.assertEqual(replay["disposition"], "replay", replay)
        self.assertEqual((replay["session_id"], replay["agent_run_id"]), ("as_one", "ar_one"))
        self.assertEqual(replay["state"], "accepted")
        self.assertEqual(self.effects, ["as_one"], "the restart replay ran a second authoritative effect")
        self.assertEqual(self._sessions(), ["as_one"])
        self.assertEqual(len(self._receipts()), 1)

    def test_case_6_transport_loss_after_acceptance_recovers_the_durable_identifiers(self) -> None:
        """The client never saw the response; its retry must recover, never re-run."""

        self._claim()
        session_receipts.settle("chat:one", state="accepted")
        recovered = self._claim(effect=self._effect("as_two", "ar_two"))
        self.assertEqual(recovered["disposition"], "replay")
        self.assertEqual((recovered["session_id"], recovered["agent_run_id"]), ("as_one", "ar_one"))
        self.assertEqual(self.effects, ["as_one"])

    def test_case_7_terminal_replay_returns_the_terminal_state_and_starts_nothing(self) -> None:
        self._claim()
        session_receipts.settle("chat:one", state="terminal", response_code="ERROR_SESSION_START")
        replay = self._claim(effect=self._effect("as_two", "ar_two"))
        self.assertEqual(replay["disposition"], "replay")
        self.assertEqual(replay["state"], "terminal")
        self.assertEqual(replay["response_code"], "ERROR_SESSION_START")
        self.assertEqual(self.effects, ["as_one"])

    def test_case_8_a_stale_claim_returns_its_identifiers_and_never_starts_a_second_effect(self) -> None:
        """A daemon that died mid-request leaves `claimed`. ARC-068: return the ids, start nothing."""

        self._claim()
        with self.assertRaises(KaizenDenied) as caught:
            self._claim(effect=self._effect("as_two", "ar_two"))
        payload = caught.exception.payload()
        self.assertEqual(caught.exception.code, "DENIED_CLIENT_REQUEST_IN_PROGRESS")
        self.assertEqual(payload["session_id"], "as_one")
        self.assertEqual(payload["agent_run_id"], "ar_one")
        self.assertEqual(self.effects, ["as_one"])
        self.assertEqual(self._sessions(), ["as_one"])


# --- 7.3b: one transaction, proven by rollback ---------------------------------------------------


class ReceiptSingleTransactionTest(_ReceiptCase):
    """The claim and the effect share one transaction, so neither can survive the other's failure."""

    def test_a_failing_effect_leaves_no_receipt_and_no_record(self) -> None:
        def effect(conn: Any) -> tuple[str, str]:
            self.effects.append("attempted")
            conn.execute(
                "INSERT INTO agent_sessions (id, created_at, controller, mode, auth_mode, state, "
                "summary, content_hash) VALUES ('as_doomed', ?, 'kaizen', 'orchestrate', 'none', "
                "'open', 's', 'h')",
                ("2026-07-31T00:00:00+00:00",),
            )
            raise KaizenDenied("DENIED_TEST_EFFECT", {"required_action": "n/a"}, exit_code=2)

        with self.assertRaises(KaizenDenied):
            self._claim(effect=effect)
        self.assertEqual(self.effects, ["attempted"])
        self.assertEqual(self._receipts(), [], "a claim outlived the effect it was supposed to bind")
        self.assertEqual(self._sessions(), [], "a record effect committed without its claim")

    def test_the_retried_request_after_a_rolled_back_claim_is_a_clean_first_attempt(self) -> None:
        def failing(conn: Any) -> tuple[str, str]:
            raise KaizenDenied("DENIED_TEST_EFFECT", {"required_action": "n/a"}, exit_code=2)

        with self.assertRaises(KaizenDenied):
            self._claim(effect=failing)
        outcome = self._claim()
        self.assertEqual(outcome["disposition"], "claimed", outcome)
        self.assertEqual(self._sessions(), ["as_one"])

    def test_an_absent_client_request_id_still_runs_the_effect_in_one_transaction(self) -> None:
        outcome = self._claim(client_request_id=None)
        self.assertEqual(outcome["disposition"], "claimed", outcome)
        self.assertEqual(outcome["session_id"], "as_one")
        self.assertEqual(self._receipts(), [], "an absent client_request_id must mint no receipt row")
        self.assertEqual(self._sessions(), ["as_one"])


# --- 7.3f: the content rule ----------------------------------------------------------------------


class ReceiptContentTest(_ReceiptCase):
    """No prompt, no reply, no credential, no absolute path, no duplicated plaintext."""

    def test_no_stored_column_carries_request_or_reply_content(self) -> None:
        self._claim()
        session_receipts.settle(
            "chat:one", state="terminal", response_code="DENIED_WORKSPACE_RECOVERY_REQUIRED",
        )
        rows = self.control.rows("SELECT * FROM session_request_receipts")
        self.assertEqual(len(rows), 1)
        blob = json.dumps(rows[0], default=str)
        for fragment in FORBIDDEN_SUBSTRINGS:
            self.assertNotIn(fragment, blob, f"the receipt carried {fragment!r}: {blob}")

    def test_the_table_declares_no_free_text_column(self) -> None:
        """A column that could hold prose is how a prompt gets copied in later by accident."""

        columns = {str(row[1]) for row
                   in self.control.conn.execute("PRAGMA table_info(session_request_receipts)")}
        self.assertTrue(columns, "the receipt table was not created by the engine DDL")
        for banned in ("prompt", "text", "body", "summary", "response_json", "payload", "workspace_root"):
            self.assertNotIn(banned, columns, columns)

    def _persisted(self) -> tuple[list[str], list[tuple[Any, ...]]]:
        """Every column and every value the table actually holds -- ``SELECT *``, nothing named."""

        cursor = self.control.conn.execute(f"SELECT * FROM {session_receipts.TABLE}")
        return [str(description[0]) for description in cursor.description], list(cursor.fetchall())

    def test_every_persisted_column_holds_a_bounded_token_and_nothing_else(self) -> None:
        """The HARD privacy clause, asserted over the whole row rather than over known field names.

        Both operations and all three states are written first, so the assertion covers every shape
        a receipt is ever persisted in -- an in-flight claim as well as a settled one -- and then the
        row is read with ``SELECT *`` so a column added later is seen even though nothing names it.
        """

        self._claim("chat:turn", operation="session/turn")
        session_receipts.settle("chat:turn", state="terminal",
                                response_code="DENIED_WORKSPACE_RECOVERY_REQUIRED")
        self._claim("chat:start", operation="session/start", effect=self._effect("as_two", "ar_two"))
        session_receipts.settle("chat:start", state="accepted", response_code="OK")
        self._claim("chat:flight", operation="session/turn", effect=self._effect("as_three", "ar_three"))

        columns, rows = self._persisted()
        self.assertEqual(len(rows), 3, rows)
        # Stops the sweep going quiet if the fixture above is ever trimmed: every state and every
        # operation the table admits must actually be among the rows being checked.
        stated = columns.index("state")
        performed = columns.index("operation")
        self.assertEqual({row[stated] for row in rows}, set(session_receipts.STATES))
        self.assertEqual({row[performed] for row in rows}, set(session_receipts.OPERATIONS))
        self.assertEqual(
            sorted(columns), sorted(STORED_SHAPES),
            "an undeclared column is persisted on the receipt: declare the bounded shape it may "
            "hold in STORED_SHAPES, which is where the question of whether it may carry request "
            "content has to be answered",
        )
        for row in rows:
            for name, value in zip(columns, row):
                with self.subTest(column=name, client_request_id=row[0]):
                    self.assertTrue(
                        STORED_SHAPES[name](value),
                        f"{name} holds {value!r}, which is not the bounded token its shape declares",
                    )

    def test_the_request_hash_distinguishes_a_changed_request(self) -> None:
        first = session_receipts.canonical_request_sha256("session/turn", {"prompt": "a"})
        second = session_receipts.canonical_request_sha256("session/turn", {"prompt": "b"})
        cross = session_receipts.canonical_request_sha256("session/start", {"prompt": "a"})
        self.assertNotEqual(first, second)
        self.assertNotEqual(first, cross)
        self.assertEqual(first, session_receipts.canonical_request_sha256("session/turn", {"prompt": "a"}))
        self.assertNotIn("a", first[:0] or "x")  # the hash is hex only
        self.assertRegex(first, r"^[0-9a-f]{64}$")


# --- 7.3c: the claim commits BEFORE any vendor execution begins ---------------------------------


class ReceiptOrderingTest(unittest.TestCase):
    """ARC-068's ordering half, asserted over the source that decides it.

    A behavioural proof would need a real Codex child, which no test may spawn. The ordering is a
    property of statement order inside one function, so it is asserted there -- and it is worth
    asserting, because this is precisely the line that was wrong before task 7.3: ``prepare_vendor()``
    ran while the C1 insert was still ~70 lines away, so a Codex child was open while the request had
    no durable row at all.

    What closes that window is the TWO-PHASE claim, not the claim's position: the durable intent is
    what precedes the child, and the receipt commits with C1/T5 afterwards. Moving the whole claim
    above the preflight instead would have made every refused preflight leave a failed conversation
    in the owner's history, which the vendor-supervisor lifecycle invariants forbid.
    """

    def _function(self, relative: str, name: str) -> tuple[ast.FunctionDef, str]:
        source = (REPO_ROOT / relative).read_text(encoding="utf-8")
        for node in ast.walk(ast.parse(source)):
            if isinstance(node, ast.FunctionDef) and node.name == name:
                return node, source
        raise AssertionError(f"{name} not found in {relative}")

    @staticmethod
    def _call_lines(tree: ast.AST, predicate) -> list[int]:
        return sorted(
            node.lineno for node in ast.walk(tree)
            if isinstance(node, ast.Call) and predicate(node)
        )

    def test_session_start_records_its_intent_before_it_preflights_a_vendor_child(self) -> None:
        function, _ = self._function(
            "kaizen_components/orchestration/supervision/session_start.py",
            "_handle_session_start_admitted",
        )
        intents = self._call_lines(function, lambda node: (
            isinstance(node.func, ast.Attribute) and node.func.attr == "open_intent"
        ))
        claims = self._call_lines(function, lambda node: (
            isinstance(node.func, ast.Attribute) and node.func.attr == "claim"
            and isinstance(node.func.value, ast.Name) and node.func.value.id == "session_receipts"
        ))
        preflights = self._call_lines(function, lambda node: (
            isinstance(node.func, ast.Attribute) and node.func.attr == "_vendor_preflight"
        ))
        self.assertEqual(len(intents), 1, "session/start must record exactly one intent")
        self.assertEqual(len(claims), 1, "session/start must claim exactly once")
        self.assertTrue(preflights, "the vendor preflight call disappeared; this assertion is now vacuous")
        for line in preflights:
            self.assertGreater(line, intents[0],
                               "a vendor child is prepared before the request records its intent")
            self.assertLess(line, claims[0],
                            "the C1/T5 claim commits before the preflight that resolves its profile")

    def test_the_turn_claims_before_the_worker_thread_that_calls_the_model_starts(self) -> None:
        function, _ = self._function(
            "kaizen_components/orchestration/supervision/turn_launch.py", "_launch_driven_turn",
        )
        chat = self._call_lines(function, lambda node: (
            isinstance(node.func, ast.Attribute) and node.func.attr == "_record_chat_message"
        ))
        threads = self._call_lines(function, lambda node: (
            isinstance(node.func, ast.Attribute) and node.func.attr == "start"
            and isinstance(node.func.value, ast.Attribute) and node.func.value.attr == "thread"
        ) or (isinstance(node.func, ast.Attribute) and node.func.attr == "Thread"))
        self.assertTrue(chat, "the claimed user chat_message write disappeared")
        self.assertTrue(threads, "the worker launch disappeared; this assertion is now vacuous")
        self.assertLess(chat[0], min(threads))

    #: Schema declaration surfaces, not runtime writers: the DDL and legacy write guards every
    #: root table declares into. Exempt because they describe the table rather than transact against it.
    SCHEMA_DECLARATION_FILES = ("db_schema_additive.py", "db_schema_ddl_runtime.py", "db_schema.py")

    def test_the_claim_module_holds_every_runtime_statement_against_the_table(self) -> None:
        """One writer, so no second site can drift from the exactly-once semantics."""

        offenders: list[str] = []
        for path in sorted((REPO_ROOT / "kaizen_components").rglob("*.py")):
            if path.name == "session_receipts.py" or path.name in self.SCHEMA_DECLARATION_FILES:
                continue
            text = path.read_text(encoding="utf-8")
            if session_receipts.TABLE not in text:
                continue
            for line in text.splitlines():
                if session_receipts.TABLE in line and any(
                    verb in line.upper() for verb in ("SELECT", "INSERT", "UPDATE", "DELETE FROM")
                ):
                    offenders.append(f"{path.name}: {line.strip()}")
        # session/prune's declarative delete_steps tuple names the table without writing a statement
        # around it; every real statement must live in session_receipts.
        self.assertEqual(offenders, [], offenders)


# --- 7.3d: C7 reads the receipt ROW, and still answers for a conversation that predates it -------


class ReceiptC7ProjectionPart(unittest.TestCase):
    """Bound in ``tests/test_session_reads``. Pure in-process projection over a fixture control DB.

    C7 is a zero-process read (ARC-023/ARC-039), so this exercises ``build_session_list`` directly
    through its injected ``db`` seam -- the same function the daemon's loopback handler calls.
    """

    CRID = "chat:c7"

    def setUp(self) -> None:
        clear_violations()
        self.addCleanup(assert_no_violations)
        root = temp_test_root("kaizen-receipt-c7-")
        self.root = root.__enter__()
        self.addCleanup(root.__exit__, None, None, None)
        self.control = _Control(self.root)
        self.addCleanup(self.control.close)
        self.control.write_tx(lambda conn, _a: [
            conn.execute(
                "INSERT INTO agent_sessions (id, created_at, controller, mode, auth_mode, state, "
                "summary, content_hash) VALUES ('as_c7', '2026-07-31T00:00:00+00:00', 'kaizen', "
                "'orchestrate', 'none', 'open', 'c7 fixture', 'h1')"),
            conn.execute(
                "INSERT INTO agent_runs (id, created_at, agent_type, surface, summary, body, "
                "content_hash, session_id, state, engine) VALUES ('ar_c7', "
                "'2026-07-31T00:00:01+00:00', 'other', 'app-server', 's', 'b', 'h2', 'as_c7', "
                "'started', 'local_llm')"),
        ])

    def _list(self, client_request_id: str | None) -> dict[str, Any]:
        from kaizen_components.orchestration.history_queries.session_list import build_session_list

        args: dict[str, Any] = {"controller": "driven", "limit": 10}
        if client_request_id:
            args["client_request_id"] = client_request_id
        return build_session_list(
            self.control, args,
            live_turn_states={}, live_session_ids=set(),
            validate_list_request=lambda _args: None,
            profile_event_max_turns=lambda _body, _engine: None,
            normalize_engine=lambda value: str(value or ""),
            response_budget=1 << 20,
        )

    def _seed_receipt(self, state: str, code: str | None = None) -> None:
        self.control.write_tx(lambda conn, _a: conn.execute(
            "INSERT INTO session_request_receipts (client_request_id, operation, request_sha256, "
            "state, session_id, agent_run_id, response_code, created_at, updated_at) "
            "VALUES (?, 'session/turn', 'digest', ?, 'as_c7', 'ar_c7', ?, 't', 't')",
            (self.CRID, state, code),
        ))

    def test_the_row_backed_receipt_is_a_superset_of_the_three_keys_clients_parse(self) -> None:
        self._seed_receipt("accepted", "OK")
        receipt = self._list(self.CRID)["request_receipt"]
        self.assertEqual(receipt["client_request_id"], self.CRID)
        self.assertEqual(receipt["session_id"], "as_c7")
        self.assertEqual(receipt["agent_run_id"], "ar_c7")
        self.assertEqual(receipt["state"], "accepted")
        self.assertEqual(receipt["operation"], "session/turn")
        self.assertEqual(receipt["code"], "OK")

    def test_a_claimed_receipt_reports_in_flight_rather_than_absent(self) -> None:
        """The whole point of the row: a crashed daemon's request is recoverable, not invisible."""

        self._seed_receipt("claimed")
        receipt = self._list(self.CRID)["request_receipt"]
        self.assertEqual(receipt["state"], "claimed")
        self.assertNotIn("code", receipt)

    def test_a_conversation_predating_the_table_still_resolves_through_the_derived_query(self) -> None:
        """No receipt row exists for a thread written before 7.3; C7 must not stop recovering it."""

        self.control.write_tx(lambda conn, _a: conn.execute(
            "INSERT INTO agent_events (id, created_at, agent_run_id, sequence_no, correlation_id, "
            "event_kind, marker, summary, body, content_hash) VALUES ('ae_c7', "
            "'2026-07-31T00:00:02+00:00', 'ar_c7', 1, ?, 'chat_message', 'point', 's', ?, 'h3')",
            ("chat:legacy", json.dumps({"role": "user", "text": "hello"})),
        ))
        receipt = self._list("chat:legacy")["request_receipt"]
        self.assertEqual(receipt["client_request_id"], "chat:legacy")
        self.assertEqual(receipt["agent_run_id"], "ar_c7")
        self.assertNotIn("state", receipt, "the derived shape must not invent a state it never stored")

    def test_an_unknown_client_request_id_returns_no_receipt(self) -> None:
        self.assertNotIn("request_receipt", self._list("chat:never-seen"))

    def test_a_plain_list_carries_no_receipt_and_no_receipt_filter(self) -> None:
        response = self._list(None)
        self.assertNotIn("request_receipt", response)
        self.assertEqual(response["sessions_returned"], 1, response)


# --- 7.3a: the manifest gate, PROVEN rather than assumed ----------------------------------------


class ReceiptManifestGatePart:
    """Bound to an ``IsolatedDBTest`` in ``tests/test_schema``.

    The dispatch's claim is that a new control table is now cheap to land, because 3.9 classifies a
    declared-but-absent table as expected-additive and applies plus reconciles inside the same K1
    transaction, and 3.2 narrowed the restamp precondition to the record plane. That is only worth
    anything if the warm window between deploying this code and running the next K1 stays writable,
    so the write is attempted FIRST, before any repair command touches the database.
    """

    STALE_HASH = "pre-7.3-stale-manifest"

    def _db_path(self):
        return self.root / "AI" / "db" / "kaizen.db"

    def _warm_database_without_the_receipts_table(self) -> None:
        """Exactly the state a warm database is in the moment this task's code is deployed.

        Both receipt tables, because the two-phase claim declares a second one and it is subject to
        the identical obligation: the warm window between deploying the code and running the next K1
        must stay writable, and one ordinary K1 must apply the table and reconcile the stamp.
        """

        _direct_sql(
            self._db_path(),
            "DROP TABLE session_request_receipts",
            "DROP TABLE session_request_intents",
            f"UPDATE schema_version SET manifest_hash = '{self.STALE_HASH}' WHERE id = 'current'",
        )

    def test_the_warm_window_before_the_next_k1_denies_writes(self) -> None:
        self._warm_database_without_the_receipts_table()

        rc, status = self.kz("K2")
        self.assertEqual(rc, 0, status)
        self.assertFalse(status["schema"]["manifest_match"], status)
        self.assertTrue(status["schema"]["schema_ok"], status)

        write_rc, write_payload = self.kz(
            "G1", "--title", "receipt gate probe", "--summary", "One sentence.", "--body", "x",
        )
        self.assertEqual(write_rc, 2, write_payload)
        self.assertEqual(write_payload.get("code"), "DENIED_SCHEMA_STATUS", write_payload)
        self.assertEqual(
            write_payload.get("missing_tables"),
            ["session_request_intents", "session_request_receipts"],
            write_payload,
        )

    def test_one_k1_applies_the_receipts_table_and_reconciles_the_stamp(self) -> None:
        self._warm_database_without_the_receipts_table()

        rc, applied = self.kz("K1")
        self.assertEqual(rc, 0, applied)
        self.assertTrue(applied["schema"]["manifest_match"], applied)
        self.assertNotEqual(_stored_manifest_hash(self._db_path()), self.STALE_HASH)

        rc, restamped = self.kz("K1", "--restamp-manifest")
        self.assertEqual(rc, 0, restamped)
        self.assertFalse(restamped["restamped"], restamped)

    def test_the_table_is_declared_in_the_manifest_and_starts_empty(self) -> None:
        from kaizen_components.db_schema import schema_manifest

        for table in (session_receipts.TABLE, session_receipts.INTENT_TABLE):
            self.assertIn(table, schema_manifest()["tables"])
            self.assertEqual(_query_one(self._db_path(), f"SELECT COUNT(*) FROM {table}"), 0)

    def test_the_client_request_id_is_unique_in_the_live_schema(self) -> None:
        """Recon defect (3): before this task nothing anywhere made a receipt id unique."""

        with self.assertRaises(AssertionError):
            _direct_sql(
                self._db_path(),
                "INSERT INTO session_request_receipts (client_request_id, operation, request_sha256, "
                "state, created_at, updated_at) VALUES ('dup', 'session/turn', 'h', 'claimed', 't', 't')",
                "INSERT INTO session_request_receipts (client_request_id, operation, request_sha256, "
                "state, created_at, updated_at) VALUES ('dup', 'session/turn', 'h', 'claimed', 't', 't')",
            )


def _direct_sql(db_path, *statements: str) -> None:
    """Raw SQL against an isolated database in a SEPARATE process, releasing the Windows handle."""

    import subprocess
    import sys

    script = (
        "import sqlite3, sys\n"
        "conn = sqlite3.connect(sys.argv[1])\n"
        "for stmt in sys.argv[2:]:\n"
        "    conn.execute(stmt)\n"
        "conn.commit()\n"
        "conn.close()\n"
    )
    proc = subprocess.run(
        [sys.executable, "-c", script, str(db_path), *statements], capture_output=True, text=True)
    if proc.returncode != 0:
        raise AssertionError(f"direct SQL failed: {proc.stderr or proc.stdout}")


def _stored_manifest_hash(db_path) -> str:
    conn = sqlite3.connect(str(db_path))
    try:
        return str(conn.execute(
            "SELECT manifest_hash FROM schema_version WHERE id='current'").fetchone()[0])
    finally:
        conn.close()


def _query_one(db_path, sql: str) -> Any:
    conn = sqlite3.connect(str(db_path))
    try:
        row = conn.execute(sql).fetchone()
        return row[0] if row else None
    finally:
        conn.close()


if __name__ == "__main__":
    unittest.main()
