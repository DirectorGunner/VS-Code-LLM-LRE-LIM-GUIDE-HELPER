"""Proof for plan task 3.6: the unbounded shard-id enumeration is denied by the loopback frame cap,
and the paged form completes over the same corpus.

The defect is a transport bound, not a SQL bound. ``SELECT line_id FROM code_vector_line_f32``
(``integrity.py:160`` before this task) has no LIMIT, so the funnel serialises every id into one
JSON-Lines response; ``_encode_response`` (``client_transport.py:21-29``) REPLACES any frame over
``MAX_LINE_BYTES`` with the ``PAYLOAD_TOO_LARGE`` refusal, and ``vector_store._ok`` turns that into a
``KaizenDenied`` at the caller. Nothing truncates: the whole scan fails.

Two levels, because the honest proof needs both:

- ``IdFrameBoundTest`` works at the REAL 1 MiB constant with no shard at all. It encodes the exact
  response shape an unbounded enumeration produces and asserts the refusal, then asserts that one
  full ``ID_PAGE_ROWS`` page of widest-possible ids still fits. That is what makes the derived page
  cap a proof rather than an assertion.

Plan task 6.3 removed the ``vector/exec`` endpoint the pre-fix statement travelled on, so the defect
is no longer reproducible by sending SQL across the wire — which is the point of that task. Both
reproductions below therefore build the same response from the same corpus on the fixture's own
connection and put it through the same encoder; what is under test is the FRAME, and the frame does
not care which side of the wire serialised the rows.
- ``PagedShardEnumerationTest`` runs a REAL ``FunnelService`` over a throwaway shard, through the
  REAL response encoder, with the frame cap and the page cap scaled down together. Scaling is what
  keeps it a fast deterministic test instead of a 116,000-row fixture: the ratio under test is
  "one unbounded enumeration overflows the frame, one page never does", and that ratio is the
  defect. The 1 MiB instance of it is pinned by ``IdFrameBoundTest``.
"""

from __future__ import annotations

import json
import unittest
from unittest import mock

from kaizen_components import vector_funnel, vector_store
from kaizen_components.denials import KaizenDenied
from kaizen_components.orchestration import loopback
from tests._fixture_isolation import assert_no_violations, clear_violations, temp_test_root
from tests.vector_atomicity_cases.support import CORPUS_ID, FakeControlDatabase, InProcessFunnel

# Scaled transport for the end-to-end case. 1,200 line ids encode to roughly 8.5 KB in the
# unbounded row form and so cannot fit; a 200-id page encodes to roughly 1.2 KB and always does.
FRAME_BYTES = 4096
PAGE_ROWS = 200
LINE_VECTORS = 1200
# Line ids carried by a SECOND profile as well, so the enumeration is proven to deduplicate.
SHARED_WITH_SECOND_PROFILE = 10
BLANK_LINE_IDS = (5, 500, 1199)


class IdFrameBoundTest(unittest.TestCase):
    """The 1 MiB frame contract itself: what an unbounded enumeration costs, and what a page costs.

    Bound into ``tests/test_loopback_transport`` (platform lane) because it is a transport contract;
    it opens no database and spawns nothing.
    """

    def test_unbounded_id_enumeration_is_replaced_by_the_refusal_frame(self) -> None:
        """A full-corpus ``SELECT line_id`` response cannot cross the transport at all."""

        response = {"status": "OK", "rows": [[line_id] for line_id in range(1, 130_001)]}
        self.assertGreater(len(json.dumps(response)), loopback._MAX_LINE_BYTES)
        frame = loopback._encode_response(response)
        self.assertLessEqual(len(frame), loopback._MAX_LINE_BYTES)
        self.assertEqual(json.loads(frame), loopback._payload_too_large())

    def test_the_refusal_frame_reaches_the_caller_as_a_denial_not_a_short_read(self) -> None:
        """``_ok`` must raise: a truncated id set would silently under-report every invariant."""

        refusal = json.loads(loopback._encode_response(
            {"status": "OK", "rows": [[line_id] for line_id in range(1, 130_001)]}
        ))
        with self.assertRaises(KaizenDenied) as denied:
            vector_store._ok(refusal, CORPUS_ID, "vector/id-page")
        self.assertEqual(denied.exception.code, "PAYLOAD_TOO_LARGE")
        self.assertEqual(denied.exception.exit_code, 2)

    def test_the_page_cap_is_derived_from_the_frame_cap(self) -> None:
        """A picked constant would drift from the transport it exists to respect."""

        self.assertEqual(vector_funnel.ID_PAGE_ROWS, vector_funnel.id_page_rows(loopback.MAX_LINE_BYTES))
        self.assertLess(vector_funnel.id_page_rows(1 << 15), vector_funnel.ID_PAGE_ROWS)
        self.assertGreaterEqual(vector_funnel.id_page_rows(1), 1)

    def test_one_full_page_of_widest_ids_still_fits_one_frame(self) -> None:
        """The worst case the derivation budgets for: a full page of 19-digit SQLite integers."""

        widest = 10 ** 18
        response = {
            "status": "OK",
            "column": "line_id",
            "ids": [widest + offset for offset in range(vector_funnel.ID_PAGE_ROWS)],
        }
        self.assertEqual(len(str(response["ids"][0])), 19)
        frame = loopback._encode_response(response)
        self.assertNotEqual(json.loads(frame), loopback._payload_too_large())
        self.assertLessEqual(len(frame), loopback._MAX_LINE_BYTES)


class PagedShardEnumerationTest(unittest.TestCase):
    """End to end over a real funnel: the unbounded form is denied, the paged form completes.

    Bound into ``tests/test_code_vectors_scope`` (core lane) beside the shard-write drills, which
    already build a throwaway shard the same way.
    """

    def setUp(self) -> None:
        clear_violations()
        self.addCleanup(assert_no_violations)
        root = temp_test_root("kaizen-paged-ids-")
        self.root = root.__enter__()
        self.addCleanup(root.__exit__, None, None, None)
        self.funnel = InProcessFunnel(self.root)
        self.addCleanup(self.funnel.close)
        self._seed_line_vectors()
        # ``create=True``: this test is authored failing-first, before the op exists.
        page_cap = mock.patch.object(vector_funnel, "ID_PAGE_ROWS", PAGE_ROWS, create=True)
        page_cap.start()
        self.addCleanup(page_cap.stop)

    def _seed_line_vectors(self) -> None:
        """``LINE_VECTORS`` ids under profile 1, the lowest few also under profile 2.

        The overlap is load-bearing. ``(profile_key, line_id)`` is the primary key, so one line id
        can carry a vector per profile; the pre-fix code collapsed that with a Python set, and a
        paged replacement that counted rows instead of ids would over-report every blank line held
        by two profiles.
        """
        self.funnel.execute("BEGIN IMMEDIATE")
        for line_id in range(1, LINE_VECTORS + 1):
            self.funnel.execute(
                "INSERT INTO code_vector_line_f32 (profile_key,line_id,vector) VALUES (1,?,?)",
                (line_id, b"\x00\x00\x00\x00"),
            )
        for line_id in range(1, SHARED_WITH_SECOND_PROFILE + 1):
            self.funnel.execute(
                "INSERT INTO code_vector_line_f32 (profile_key,line_id,vector) VALUES (2,?,?)",
                (line_id, b"\x00\x00\x00\x00"),
            )
        self.funnel.execute("COMMIT")

    def _framed(self):
        """Route ``vector_store`` through the funnel AND the real response encoder.

        ``InProcessFunnel.wired`` hands the response dict back directly, which is the one thing this
        proof cannot do: the frame cap is the defect.
        """
        from kaizen_components.orchestration.loopback_transport import client_transport

        def request(corpus_id: str, op: str, args: dict | None = None) -> dict:
            response = self.funnel.service.handle(
                {"op": op, "args": args or {}, "protocol": vector_funnel.FUNNEL_PROTOCOL})
            with mock.patch.object(client_transport, "_MAX_LINE_BYTES", FRAME_BYTES):
                frame = client_transport._encode_response(response)
            return json.loads(frame.decode("utf-8"))

        return mock.patch.object(vector_store, "request", request)

    def _unbounded_enumeration(self) -> dict:
        """The pre-fix defect, reproduced against this fixture after its endpoint was removed.

        The statement ``integrity.py`` used to issue is still executed here, verbatim, against the
        same corpus and through the same response encoder — but on the fixture's OWN connection
        rather than across the wire, because plan task 6.3 deleted ``vector/exec`` and the
        ``ShardConn`` seam that carried it. That is the correct place for the change: the defect
        this proves was never a SQL fault, it was a TRANSPORT fault about the RESPONSE an unbounded
        enumeration produces, and the response is identical whichever side built it. Handing it to
        ``vector_store._ok`` exactly as the removed client did keeps the caller's half of the proof
        intact too — the refusal frame must arrive as a denial, never as a short read.
        """
        from kaizen_components.orchestration.loopback_transport import client_transport

        rows = [[int(row[0])] for row in
                self.funnel.execute("SELECT line_id FROM code_vector_line_f32").fetchall()]
        with mock.patch.object(client_transport, "_MAX_LINE_BYTES", FRAME_BYTES):
            frame = client_transport._encode_response({"status": "OK", "rows": rows})
        return json.loads(frame.decode("utf-8"))

    def _control(self) -> FakeControlDatabase:
        control = FakeControlDatabase(line_shas=("f" * 64,) * LINE_VECTORS)
        self.addCleanup(control.close)
        control.conn.executemany(
            "UPDATE verification_code_lines SET is_blank=1 WHERE line_id=?",
            [(line_id,) for line_id in BLANK_LINE_IDS],
        )
        control.conn.commit()
        return control

    def test_the_unbounded_shard_id_query_is_denied_by_the_frame_cap(self) -> None:
        """The pre-fix statement, verbatim, against this fixture — the defect itself."""

        with self.assertRaises(KaizenDenied) as denied:
            vector_store._ok(self._unbounded_enumeration(), CORPUS_ID, "vector/id-page")
        self.assertEqual(denied.exception.code, "PAYLOAD_TOO_LARGE")

    def test_the_paged_form_enumerates_every_id_within_the_frame(self) -> None:
        """Same corpus, same transport, bounded pages: every id arrives, in order, deduplicated."""

        with self._framed():
            pages = list(vector_store.iter_shard_id_pages(CORPUS_ID, scope="line"))
        self.assertGreater(len(pages), 1, "a single page would not have proven anything")
        self.assertTrue(all(len(page) <= PAGE_ROWS for page in pages))
        self.assertEqual([line_id for page in pages for line_id in page],
                         list(range(1, LINE_VECTORS + 1)))

    def test_the_profile_filter_scopes_the_enumeration(self) -> None:
        """Task 5.4's sweep enumerates one profile's payload; the helper has to carry that."""

        with self._framed():
            pages = list(vector_store.iter_shard_id_pages(CORPUS_ID, scope="line", profile_key=2))
        self.assertEqual([line_id for page in pages for line_id in page],
                         list(range(1, SHARED_WITH_SECOND_PROFILE + 1)))

    def test_an_empty_payload_table_terminates_without_a_page(self) -> None:
        """``code_vector_line_f64`` carries nothing here; the loop must end, not spin."""

        with self._framed():
            pages = list(vector_store.iter_shard_id_pages(CORPUS_ID, scope="line", storage="float64"))
        self.assertEqual(pages, [])

    def test_an_unknown_scope_is_refused_rather_than_executed(self) -> None:
        """A typed op denies a malformed field; it never builds a table name out of one."""

        with self._framed():
            with self.assertRaises(KaizenDenied) as denied:
                list(vector_store.iter_shard_id_pages(CORPUS_ID, scope="paragraph"))
        self.assertEqual(denied.exception.code, "DENIED_VECTOR_SCOPE_UNKNOWN")

    def test_the_blank_absence_leg_completes_where_the_unbounded_form_is_denied(self) -> None:
        """The proof obligation, both halves, on one fixture: pre-fix denied, paged form completes.

        The blank count is three, not four: line id 5 is blank and carries a vector under both
        profiles, and a blank line is one violation however many profiles embedded it.
        """
        from kaizen_components import db, vector_registry
        from kaizen_components.code_vectors import integrity

        control = self._control()
        with self.assertRaises(KaizenDenied) as denied:
            vector_store._ok(self._unbounded_enumeration(), CORPUS_ID, "vector/id-page")
        self.assertEqual(denied.exception.code, "PAYLOAD_TOO_LARGE")

        with self._framed():
            with mock.patch.object(db, "read_retry", control.read_retry), \
                    mock.patch.object(vector_registry, "corpus_row",
                                      return_value={"corpus_id": CORPUS_ID}), \
                    mock.patch.object(vector_registry, "shard_file", return_value=self.funnel.path):
                results = integrity.scan_code_vector_shard_invariants()

        blank = next(item for item in results if item["invariant"] == "code_vector_blank_absence")
        self.assertEqual(blank["sample"], [{"table": "code_vector_line_f32", "rows": 3}])
        self.assertEqual(blank["violations"], 1)
