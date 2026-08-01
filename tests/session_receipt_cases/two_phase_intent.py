"""Plan task 7.3 — the two-phase claim: a durable INTENT before any external effect.

ARC-068 requires the request to be claimed *before* any external effect begins. `session/start`
satisfies that literally: its vendor preflight runs after the claim. The resume path cannot, and the
reason is recorded in the code it lives in — the claim commits in the SAME transaction as the new
linked T5, and that record does not exist until the resumed conversation has been rebuilt, which for
a native Codex resume means the vendor child is already open.

So the claim is split in two. Phase one writes an INTENT row before ``adapter.open``: no records, no
identifiers, just the durable fact that this exact request is about to open a vendor child. Phase two
is the claim exactly as it was — receipt and T5 in one transaction — and it removes the intent in that
same transaction. Neither phase can survive the other's failure in a way that loses information:

* a crash between the two leaves the intent and no receipt, which is the state a retry must refuse;
* a claim that commits leaves the receipt and no intent, because they went in together;
* a claim that rolls back leaves the intent standing, so the request is still reconcilable.

Recovery closes it. An intent no live daemon owns means a child may have been spawned for work that
never produced a record, so boot turns it into a TERMINAL receipt carrying no identifiers — the one
receipt shape that has no outcome to hand back and is therefore refused rather than replayed.
"""

from __future__ import annotations

import ast
import json
import unittest
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator
from unittest.mock import patch

from kaizen_components.denials import KaizenDenied
from kaizen_components.orchestration import session_receipts
from tests._crash_seams import CrashBoundary, SimulatedCrash, kill_between_statements
from tests.session_receipt_cases.replay_matrix import LOADED_PROMPT, _ReceiptCase

REPO_ROOT = Path(__file__).resolve().parents[2]

#: The daemon nonce a fixture request is stamped with, and the one a later boot claims under.
DEAD_NONCE = "nonce-dead"
LIVE_NONCE = "nonce-live"

#: Every column the intent may persist, with the bounded shape its stored value must have. Same
#: instrument and same reason as ``replay_matrix.STORED_SHAPES``: the intent is written on the request
#: path, so a column added later is exactly where "may this hold request content?" has to get asked.
#: ``vendor_runtime_key`` is the load-bearing one — it names a directory, and the whole point of
#: storing a bounded leaf rather than a path is that ARC-068 bars an absolute path from this record.
INTENT_SHAPES: dict[str, Any] = {
    "intent_id": lambda value: _is_token(value, 64),
    "client_request_id": lambda value: value is None or _is_token(value, 128, extra="._:-"),
    "operation": lambda value: value in session_receipts.OPERATIONS,
    "request_sha256": lambda value: isinstance(value, str) and len(value) == 64,
    "daemon_nonce": lambda value: _is_token(value, 128),
    "vendor_runtime_key": lambda value: value is None or _is_token(value, 64),
    "child_pid": lambda value: value is None or (isinstance(value, int) and value > 0),
    "created_at": lambda value: isinstance(value, str) and len(value) <= 40,
    "updated_at": lambda value: isinstance(value, str) and len(value) <= 40,
    "is_test": lambda value: value in (0, 1),
}


def _is_token(value: Any, limit: int, extra: str = "") -> bool:
    """A bounded opaque token: no separator, no whitespace, no path, no prose."""

    return (
        isinstance(value, str) and 1 <= len(value) <= limit
        and all(char.isascii() and (char.isalnum() or char in "-_" + extra) for char in value)
    )


class _IntentCase(_ReceiptCase):
    """The receipt fixture plus the multi-row read the intent sweep needs."""

    def setUp(self) -> None:
        super().setUp()
        patcher = patch.object(session_receipts, "fetch_all", self.control.fetch_all)
        patcher.start()
        self.addCleanup(patcher.stop)

    # --- helpers -------------------------------------------------------------------------------

    def _open_intent(self, client_request_id: str | None = "chat:one", *,
                     prompt: str = LOADED_PROMPT, operation: str = "session/turn",
                     nonce: str = DEAD_NONCE, is_test: bool = False) -> str:
        return session_receipts.open_intent(
            operation=operation,
            client_request_id=client_request_id,
            request_sha256=session_receipts.canonical_request_sha256(operation, {"prompt": prompt}),
            daemon_nonce=nonce,
            is_test=is_test,
        )

    def _claim(self, client_request_id: str = "chat:one", *, prompt: str = LOADED_PROMPT,
               operation: str = "session/turn", effect: Any = None,
               intent_id: str | None = None) -> dict[str, Any]:
        return session_receipts.claim(
            operation=operation,
            client_request_id=client_request_id,
            request_sha256=session_receipts.canonical_request_sha256(operation, {"prompt": prompt}),
            effect=effect if effect is not None else self._effect(),
            intent_id=intent_id,
        )

    def _intents(self) -> list[tuple[Any, ...]]:
        return self.control.rows(
            "SELECT intent_id, client_request_id, operation, daemon_nonce, vendor_runtime_key, "
            f"child_pid FROM {session_receipts.INTENT_TABLE} ORDER BY intent_id"
        )

    @contextmanager
    def _killed_at(self, *, match: str, after: int = 1) -> Iterator[list[CrashBoundary]]:
        """Run every write inside the block with its connection killed at a named statement.

        The seam wraps the CONNECTION the transaction runs on, so the statement at the boundary never
        reaches the database and no COMMIT follows it — the faithful shape of a process that died
        mid-request, and the only way to place the failure exactly between two statements of one
        transaction rather than before or after the whole of it.
        """

        boundaries: list[CrashBoundary] = []
        delegate = self.control.write_tx

        def killing(operation: Any, **kwargs: Any) -> Any:
            def wrapped(conn: Any, attempt: int) -> Any:
                killer = kill_between_statements(conn, boundary=match, after=after, match=match)
                boundaries.append(killer.crash_boundary)
                return operation(killer, attempt)

            return delegate(wrapped, **kwargs)

        with patch.object(session_receipts, "write_tx", killing):
            yield boundaries


# --- 7.3: the ordering hazard the intent closes -------------------------------------------------


class RequestIntentCrashTest(_IntentCase):
    """A crash between the external effect and the claim must leave evidence a retry can refuse."""

    def test_a_crash_between_the_external_effect_and_the_claim_leaves_a_refusable_intent(self) -> None:
        """The defect, stated as a test: today the retry is a clean first attempt and spawns again."""

        intent_id = self._open_intent()
        # The external effect happens here in production: _vendor_preflight -> adapter.open spawns a
        # Codex child. The fixture records only that it happened; no test may spawn a vendor.
        session_receipts.bind_intent_child(intent_id, vendor_runtime_key="codex-abc123", child_pid=4321)

        with self._killed_at(match="INSERT INTO SESSION_REQUEST_RECEIPTS") as marks:
            with self.assertRaises(SimulatedCrash):
                self._claim(intent_id=intent_id)

        self.assertTrue(marks and marks[0].tripped, "the crash boundary was never reached")
        # Nothing of the claim survived — which is exactly why the receipt alone cannot answer for
        # the child that IS out there.
        self.assertEqual(self._receipts(), [])
        self.assertEqual(self._sessions(), [])
        self.assertEqual(self.effects, [])
        # The intent did survive, and it carries what recovery needs to reach the orphaned child.
        self.assertEqual(
            self._intents(),
            [(intent_id, "chat:one", "session/turn", DEAD_NONCE, "codex-abc123", 4321)],
        )
        # A retry of the same request is refused rather than opening a second child.
        with self.assertRaises(KaizenDenied) as caught:
            self._open_intent()
        self.assertEqual(caught.exception.code, "DENIED_CLIENT_REQUEST_IN_PROGRESS")
        self.assertEqual(self.effects, [])

    def test_the_claim_clears_the_intent_in_the_same_transaction_as_the_receipt(self) -> None:
        intent_id = self._open_intent()
        outcome = self._claim(intent_id=intent_id)
        self.assertEqual(outcome["disposition"], "claimed", outcome)
        self.assertEqual(self._intents(), [], "the claim committed without clearing its intent")
        self.assertEqual(len(self._receipts()), 1)
        self.assertEqual(self.effects, ["as_one"])

    def test_a_crash_clearing_the_intent_rolls_the_receipt_back_with_it(self) -> None:
        """One transaction, proven from the other end: the intent removal cannot commit alone."""

        intent_id = self._open_intent()
        with self._killed_at(match="DELETE FROM SESSION_REQUEST_INTENTS") as marks:
            with self.assertRaises(SimulatedCrash):
                self._claim(intent_id=intent_id)
        self.assertTrue(marks and marks[0].tripped, "the crash boundary was never reached")
        self.assertEqual(self._receipts(), [], "a receipt outlived the intent it was supposed to clear")
        self.assertEqual(self._sessions(), [])
        self.assertEqual(len(self._intents()), 1)

    def test_a_rolled_back_claim_leaves_the_intent_standing(self) -> None:
        """A failing effect must not take the evidence of its own external effect down with it."""

        def failing(conn: Any) -> tuple[str, str]:
            raise KaizenDenied("DENIED_TEST_EFFECT", {"required_action": "n/a"}, exit_code=2)

        intent_id = self._open_intent()
        with self.assertRaises(KaizenDenied):
            self._claim(effect=failing, intent_id=intent_id)
        self.assertEqual(self._receipts(), [])
        self.assertEqual(len(self._intents()), 1, "the rollback destroyed the request's only evidence")

    def test_a_duplicate_request_loses_the_intent_and_starts_no_second_effect(self) -> None:
        """The UNIQUE correlation id is the serializer, exactly as the receipt's PRIMARY KEY is.

        Asserted sequentially rather than with threads: the transaction that serialises this is the
        same ``BEGIN IMMEDIATE`` the concurrent-duplicate receipt case already proves against two real
        writers, and repeating that machinery here would prove SQLite twice rather than this rule once.
        """

        self._open_intent()
        with self.assertRaises(KaizenDenied) as caught:
            self._open_intent()
        self.assertEqual(caught.exception.code, "DENIED_CLIENT_REQUEST_IN_PROGRESS")
        self.assertEqual(len(self._intents()), 1)
        self.assertEqual(self.effects, [])

    def test_an_absent_correlation_id_still_records_a_reconcilable_intent(self) -> None:
        """The orphaned child is not conditional on the client sending a correlation id."""

        first = self._open_intent(None)
        second = self._open_intent(None)
        self.assertNotEqual(first, second, "two uncorrelated requests must not share one intent")
        self.assertEqual(len(self._intents()), 2)

    def test_discarding_a_proven_reaped_child_drops_only_its_own_intent(self) -> None:
        keep = self._open_intent("chat:keep")
        drop = self._open_intent("chat:drop")
        self.assertTrue(session_receipts.discard_intent(drop))
        self.assertEqual([row[0] for row in self._intents()], [keep])


# --- 7.3: recovery reconciles an orphaned intent ------------------------------------------------


class RequestIntentReconcileTest(_IntentCase):
    """An intent no live daemon owns is refused durably, never replayed as an outcome."""

    def test_an_orphaned_intent_becomes_a_terminal_receipt_that_refuses_the_replay(self) -> None:
        intent_id = self._open_intent()
        session_receipts.bind_intent_child(intent_id, vendor_runtime_key="codex-abc123", child_pid=4321)

        orphans = session_receipts.orphaned_intents(LIVE_NONCE)
        self.assertEqual([item["intent_id"] for item in orphans], [intent_id])
        self.assertEqual(orphans[0]["vendor_runtime_key"], "codex-abc123")
        self.assertEqual(orphans[0]["child_pid"], 4321)
        self.assertTrue(session_receipts.reconcile_intent(orphans[0]))

        self.assertEqual(self._intents(), [])
        stored = session_receipts.read("chat:one")
        self.assertEqual(stored["state"], "terminal", stored)
        self.assertEqual(stored["response_code"], session_receipts.ORPHANED_EFFECT_CODE)
        self.assertIsNone(stored["session_id"], "a request that produced no record has no identifiers")
        self.assertIsNone(stored["agent_run_id"])

        # The replay is REFUSED rather than answered OK: there is no outcome to hand back.
        with self.assertRaises(KaizenDenied) as caught:
            self._claim(effect=self._effect("as_two", "ar_two"))
        self.assertEqual(caught.exception.code, "DENIED_CLIENT_REQUEST_UNRECOVERABLE")
        self.assertEqual(self.effects, [], "the refused replay ran an authoritative effect")
        self.assertEqual(self._sessions(), [])

    def test_a_changed_request_under_a_reconciled_id_keeps_its_own_mismatch_refusal(self) -> None:
        """The reconciled receipt still carries the digest, so the two refusals stay distinguishable."""

        intent_id = self._open_intent()
        session_receipts.reconcile_intent(session_receipts.orphaned_intents(LIVE_NONCE)[0])
        del intent_id
        with self.assertRaises(KaizenDenied) as caught:
            self._claim(prompt="a different prompt entirely", effect=self._effect("as_two", "ar_two"))
        self.assertEqual(caught.exception.code, "DENIED_CLIENT_REQUEST_REPLAY_MISMATCH")

    def test_a_live_daemons_own_intent_is_not_an_orphan(self) -> None:
        """Boot claims single-instance first, so only another nonce's intent is unowned."""

        self._open_intent(nonce=LIVE_NONCE)
        self.assertEqual(session_receipts.orphaned_intents(LIVE_NONCE), [])
        self.assertEqual(len(self._intents()), 1)

    def test_an_uncorrelated_orphan_is_dropped_without_minting_a_receipt(self) -> None:
        """Nothing can replay a request that carried no correlation id, so nothing needs refusing."""

        self._open_intent(None)
        orphan = session_receipts.orphaned_intents(LIVE_NONCE)[0]
        self.assertTrue(session_receipts.reconcile_intent(orphan))
        self.assertEqual(self._intents(), [])
        self.assertEqual(self._receipts(), [])

    def test_reconciliation_never_overwrites_a_receipt_the_claim_already_committed(self) -> None:
        """The safety net for a torn window: a committed receipt always wins over a stale intent."""

        intent_id = self._open_intent()
        self._claim(intent_id=None)  # the receipt commits; the intent is deliberately left behind
        session_receipts.settle("chat:one", state="accepted", session_id="as_one",
                                agent_run_id="ar_one", response_code="OK")
        orphan = next(
            item for item in session_receipts.orphaned_intents(LIVE_NONCE)
            if item["intent_id"] == intent_id
        )
        self.assertTrue(session_receipts.reconcile_intent(orphan))
        self.assertEqual(self._intents(), [])
        stored = session_receipts.read("chat:one")
        self.assertEqual(stored["state"], "accepted", stored)
        self.assertEqual(stored["agent_run_id"], "ar_one")

    def test_reconciliation_is_idempotent(self) -> None:
        self._open_intent()
        orphan = session_receipts.orphaned_intents(LIVE_NONCE)[0]
        self.assertTrue(session_receipts.reconcile_intent(orphan))
        self.assertTrue(session_receipts.reconcile_intent(orphan))
        self.assertEqual(self._intents(), [])
        self.assertEqual(len(self._receipts()), 1)


# --- 7.3f: the content rule, extended to the second table ---------------------------------------


class RequestIntentContentTest(_IntentCase):
    """The intent is written on the request path, so it obeys the receipt's content rule."""

    def _persisted(self) -> tuple[list[str], list[tuple[Any, ...]]]:
        cursor = self.control.conn.execute(f"SELECT * FROM {session_receipts.INTENT_TABLE}")
        return [str(item[0]) for item in cursor.description], list(cursor.fetchall())

    def test_every_persisted_column_holds_a_bounded_token_and_nothing_else(self) -> None:
        bound = self._open_intent("chat:bound")
        session_receipts.bind_intent_child(bound, vendor_runtime_key="codex-abc123", child_pid=4321)
        self._open_intent("chat:bare")
        self._open_intent(None, operation="session/start")

        columns, rows = self._persisted()
        self.assertEqual(len(rows), 3, rows)
        performed = columns.index("operation")
        self.assertEqual({row[performed] for row in rows}, set(session_receipts.OPERATIONS))
        self.assertEqual(
            sorted(columns), sorted(INTENT_SHAPES),
            "an undeclared column is persisted on the intent: declare the bounded shape it may hold "
            "in INTENT_SHAPES, which is where the question of whether it may carry request content "
            "has to be answered",
        )
        for row in rows:
            for name, value in zip(columns, row):
                with self.subTest(column=name):
                    self.assertTrue(
                        INTENT_SHAPES[name](value),
                        f"{name} holds {value!r}, which is not the bounded token its shape declares",
                    )

    def test_no_stored_column_carries_request_content_or_an_absolute_path(self) -> None:
        intent = self._open_intent()
        session_receipts.bind_intent_child(
            intent, vendor_runtime_key="codex-abc123", child_pid=4321,
        )
        blob = json.dumps(self._persisted()[1], default=str)
        for fragment in ("Refactor", "sk-live-", "D:\\dev", "D:/dev", "/home/", "summarise"):
            self.assertNotIn(fragment, blob, f"the intent carried {fragment!r}: {blob}")

    def test_the_table_declares_no_free_text_and_no_path_column(self) -> None:
        columns = {
            str(row[1]) for row
            in self.control.conn.execute(f"PRAGMA table_info({session_receipts.INTENT_TABLE})")
        }
        self.assertTrue(columns, "the intent table was not created by the engine DDL")
        for banned in ("prompt", "text", "body", "summary", "payload", "workspace_root",
                       "vendor_runtime_root", "runtime_root", "path"):
            self.assertNotIn(banned, columns, columns)


# --- 7.3c: the intent commits BEFORE the vendor child, asserted over the source that decides it --


class RequestIntentOrderingTest(unittest.TestCase):
    """The ordering half, asserted where a behavioural proof would need a real Codex child."""

    def _function(self, relative: str, name: str) -> ast.FunctionDef:
        source = (REPO_ROOT / relative).read_text(encoding="utf-8")
        for node in ast.walk(ast.parse(source)):
            if isinstance(node, ast.FunctionDef) and node.name == name:
                return node
        raise AssertionError(f"{name} not found in {relative}")

    @staticmethod
    def _call_lines(tree: ast.AST, predicate: Any) -> list[int]:
        return sorted(
            node.lineno for node in ast.walk(tree)
            if isinstance(node, ast.Call) and predicate(node)
        )

    def test_the_resume_path_records_its_intent_before_it_preflights_a_vendor_child(self) -> None:
        function = self._function(
            "kaizen_components/orchestration/supervision/continuation_resume.py",
            "_resume_driven_conversation",
        )
        intents = self._call_lines(function, lambda node: (
            isinstance(node.func, ast.Attribute) and node.func.attr == "open_intent"
        ))
        preflights = self._call_lines(function, lambda node: (
            isinstance(node.func, ast.Attribute) and node.func.attr == "_vendor_preflight"
        ))
        claims = self._call_lines(function, lambda node: (
            isinstance(node.func, ast.Attribute) and node.func.attr == "claim"
            and isinstance(node.func.value, ast.Name) and node.func.value.id == "session_receipts"
        ))
        self.assertEqual(len(intents), 1, "the resumed request must record exactly one intent")
        self.assertEqual(len(claims), 1, "session/turn must claim exactly once")
        self.assertTrue(preflights, "the vendor preflight call disappeared; this assertion is vacuous")
        for line in preflights:
            self.assertGreater(line, intents[0],
                               "a vendor child is prepared before the request records its intent")
            self.assertLess(line, claims[0])

    def test_the_claim_module_holds_every_runtime_statement_against_the_intent_table(self) -> None:
        """One writer for the second table too, so no site can drift from the two-phase discipline."""

        exempt = ("session_receipts.py", "db_schema_additive.py", "db_schema_ddl_runtime.py",
                  "db_schema.py")
        offenders: list[str] = []
        for path in sorted((REPO_ROOT / "kaizen_components").rglob("*.py")):
            if path.name in exempt:
                continue
            text = path.read_text(encoding="utf-8")
            if session_receipts.INTENT_TABLE not in text:
                continue
            for line in text.splitlines():
                if session_receipts.INTENT_TABLE in line and any(
                    verb in line.upper() for verb in ("SELECT", "INSERT", "UPDATE", "DELETE FROM")
                ):
                    offenders.append(f"{path.name}: {line.strip()}")
        self.assertEqual(offenders, [], offenders)

    def test_the_intent_table_is_declared_in_the_manifest(self) -> None:
        from kaizen_components.db_schema import schema_manifest

        self.assertIn(session_receipts.INTENT_TABLE, schema_manifest()["tables"])


if __name__ == "__main__":
    unittest.main()
