"""Plan task 6.1's last two unbounded shard enumerations, in ``code_vectors/generation.py``.

Task 3.6 built the paged id enumeration and converted ``integrity.py``; it did not convert these two.
``_files_for_profile`` and ``_missing_lines`` each issued one ``SELECT <owner_id> FROM <payload>
WHERE profile_key=?`` and folded the whole answer into a Python set. That is the exact shape 3.6
removed: a profile covering the repository returns more ids than one loopback frame carries, and the
transport REPLACES an oversized response with PAYLOAD_TOO_LARGE rather than truncating it, so the
generation pass fails outright instead of embedding anything.

The proof does not need a corpus-scale fixture. It needs the page cap to be smaller than the answer,
which ``ID_PAGE_ROWS`` patching supplies deterministically, plus the assertion that no request other
than ``vector/id-page`` reaches the funnel — a single ``vector/exec`` here would mean the old
statement is still live and the frame bound is still reachable.
"""

from __future__ import annotations

import sqlite3
import unittest
from typing import Any
from unittest import mock

from kaizen_components import vector_funnel
from kaizen_components.vector_funnel import FUNNEL_PROTOCOL
from kaizen_components.code_vectors import generation
from tests._fixture_isolation import (
    assert_no_violations,
    clear_violations,
    temp_test_root,
)
from tests.vector_atomicity_cases.support import CORPUS_ID, InProcessFunnel, seed_profile

PROFILE_KEY = 1
OWNERS = 7          # more than two pages at the patched cap
PAGE_ROWS = 2


class _ControlPlane:
    """The inventory rows ``generation``'s two readers diff the shard against."""

    def __init__(self, owners: int) -> None:
        self.conn = sqlite3.connect(":memory:")
        self.conn.executescript(
            """
            CREATE TABLE verification_code_directories (
                directory_id INTEGER PRIMARY KEY, path TEXT NOT NULL);
            CREATE TABLE verification_code_files (
                file_id INTEGER PRIMARY KEY, directory_id INTEGER NOT NULL,
                filename TEXT NOT NULL, content_sha256 TEXT NOT NULL);
            CREATE TABLE verification_code_lines (
                line_id INTEGER PRIMARY KEY, file_id INTEGER NOT NULL, line_number INTEGER NOT NULL,
                content_sha256 TEXT NOT NULL, is_blank INTEGER NOT NULL DEFAULT 0);
            """
        )
        self.conn.execute("INSERT INTO verification_code_directories VALUES (1,'src')")
        self.conn.executemany(
            "INSERT INTO verification_code_files VALUES (?,1,?,?)",
            [(index, f"f{index}.py", f"{index:064d}") for index in range(1, owners + 1)],
        )
        self.conn.executemany(
            "INSERT INTO verification_code_lines VALUES (?,?,?,?,0)",
            [(index, index, 1, f"{index:064d}") for index in range(1, owners + 1)],
        )
        self.conn.commit()

    def read_retry(self, operation: Any) -> Any:
        return operation(self.conn)

    def close(self) -> None:
        self.conn.close()


class GenerationPagedEnumerationTest(unittest.TestCase):
    """Both readers page the shard and reach every id across the page boundary."""

    def setUp(self) -> None:
        clear_violations()
        self.addCleanup(assert_no_violations)
        root = temp_test_root("kaizen-generation-pages-")
        self.root = root.__enter__()
        self.addCleanup(root.__exit__, None, None, None)
        self.funnel = InProcessFunnel(self.root)
        self.addCleanup(self.funnel.close)
        self.control = _ControlPlane(OWNERS)
        self.addCleanup(self.control.close)
        self.ops: list[str] = []
        for scope in ("file", "line"):
            seed_profile(self.funnel, scope, PROFILE_KEY, "building",
                         profile_sha256=("a" if scope == "file" else "b") * 64,
                         expected=OWNERS, committed=0)
        # Every owner id but the last is already vectored, so the answer is one id and the shard
        # enumeration that produced it had to cross several pages to find it.
        for scope, table in (("file", "code_vector_file_f32"), ("line", "code_vector_line_f32")):
            owner = "file_id" if scope == "file" else "line_id"
            for index in range(1, OWNERS):
                self.funnel.execute(
                    f"INSERT INTO {table} (profile_key,{owner},vector) VALUES (?,?,?)",
                    (PROFILE_KEY, index, b"\x00\x00\x00\x00"),
                )

    def _wired(self):
        def request(corpus_id: str, op: str, args: dict[str, Any] | None = None) -> dict[str, Any]:
            self.ops.append(op)
            return self.funnel.service.handle({"op": op, "args": args or {}, "protocol": FUNNEL_PROTOCOL})

        from kaizen_components import vector_store

        return mock.patch.multiple(
            vector_store,
            request=request,
        )

    def test_the_file_reader_pages_and_finds_the_one_unvectored_file(self) -> None:
        with self._wired(), \
                mock.patch.object(vector_funnel, "ID_PAGE_ROWS", PAGE_ROWS), \
                mock.patch.object(generation, "read_retry", self.control.read_retry):
            sources = generation._files_for_profile(PROFILE_KEY)
        self.assertEqual([source.file_id for source in sources], [OWNERS])
        self.assertEqual(set(self.ops), {"vector/id-page"})
        self.assertGreater(len(self.ops), 2, "a single page would not have crossed a boundary")

    def test_the_line_reader_pages_and_finds_the_one_unvectored_line(self) -> None:
        with self._wired(), \
                mock.patch.object(vector_funnel, "ID_PAGE_ROWS", PAGE_ROWS), \
                mock.patch.object(generation, "read_retry", self.control.read_retry):
            missing = generation._missing_lines(PROFILE_KEY)
        self.assertEqual([row[0] for row in missing], [OWNERS])
        self.assertEqual(set(self.ops), {"vector/id-page"})
        self.assertGreater(len(self.ops), 2, "a single page would not have crossed a boundary")

    def test_neither_reader_issues_a_raw_shard_statement(self) -> None:
        """A surviving ``vector/exec`` here would keep the frame bound reachable at corpus scale."""
        with self._wired(), \
                mock.patch.object(vector_funnel, "ID_PAGE_ROWS", PAGE_ROWS), \
                mock.patch.object(generation, "read_retry", self.control.read_retry):
            generation._files_for_profile(PROFILE_KEY)
            generation._missing_lines(PROFILE_KEY)
        self.assertNotIn("vector/exec", self.ops)
