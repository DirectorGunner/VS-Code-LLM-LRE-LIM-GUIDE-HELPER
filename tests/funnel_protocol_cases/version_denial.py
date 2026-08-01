"""The funnel's request-level protocol version, and the denial an out-of-date client receives.

CODEX V-04 removes ``vector/exec``, ``vector/table-read`` and ``vector/table-write`` with **no
compatibility escape hatch** (ruling P-01): "an old-protocol client receives a version denial". Before
this task nothing carried a version on a REQUEST at all — ``vector_store._send`` wrote a hard-coded
``"epoch": 0`` that no reader anywhere in the repository consumed, and ``FunnelService.handle``
inspected only ``op`` and ``args``. An out-of-date client asking for a removed op therefore got
``DENIED_VECTOR_OP_UNKNOWN``, which reads as "you typed the name wrong" rather than "you are running
against a protocol that no longer exists".

Three properties are asserted here.

1. ``FUNNEL_PROTOCOL`` moved. The daemon's wire contract lost three operations, so a client built for
   the previous number is not merely missing a feature — it is wrong about what the funnel accepts.
2. Every DATA operation is gated on the request carrying exactly this funnel's protocol number, and
   the gate runs BEFORE op dispatch. That ordering is the whole point: it is what turns "unknown op"
   into a version denial for the client that most needs to hear one, and it means no request from a
   stale client can reach a handler even if a future edit reintroduces one.
3. ``ping`` and ``shutdown`` stay OUTSIDE the gate, deliberately and narrowly. ``ping`` is how a
   client discovers the version in the first place — its reply carries ``protocol`` — and
   ``vector_store.funnel_is_live`` documents a fail-safe that depends on a version-mismatched funnel
   still answering it. ``shutdown`` carries no data and touches no shard; gating it would leave an
   out-of-date operator unable to stop a daemon at all. Neither can express SQL text, a table name or
   a filter, so exempting them retains no compatibility path in ARC-064's sense. The exemption is
   pinned below so it cannot silently widen.

The counting connection is borrowed from ``tests/typed_read_cases/malformed_fields.py``: a denial is
only a denial if nothing ran on the shard first.
"""

from __future__ import annotations

import unittest
from pathlib import Path
from typing import Any

from kaizen_components import vector_funnel, vector_store
from kaizen_components.vector_funnel import FUNNEL_PROTOCOL, FunnelService
from tests._fixture_isolation import (
    assert_no_violations,
    clear_violations,
    guard_path,
    temp_test_root,
)

CORPUS_ID = "code-vectors"

# The protocol number the removed SQL-bearing surface shipped under. A funnel that still answered a
# request carrying it would be serving a client that believes ``vector/exec`` exists.
RETIRED_PROTOCOL = 1

# The only two ops that answer without a protocol version, and why each one has to.
UNVERSIONED_OPS = {
    "ping": "version discovery: the reply is where a client learns the number",
    "shutdown": "lifecycle: an out-of-date operator must still be able to stop a daemon",
}


class _CountingConnection:
    """Wraps the funnel's connection so a test can prove no statement ran."""

    def __init__(self, inner: Any) -> None:
        self._inner = inner
        self.statements: list[str] = []

    def execute(self, sql: str, params: Any = ()) -> Any:
        self.statements.append(sql)
        return self._inner.execute(sql, params)

    def close(self) -> None:
        self._inner.close()


class _FunnelCase(unittest.TestCase):
    def setUp(self) -> None:
        clear_violations()
        self.addCleanup(assert_no_violations)
        root = temp_test_root("kaizen-funnel-protocol-")
        self.root = root.__enter__()
        self.addCleanup(root.__exit__, None, None, None)
        path = guard_path(Path(self.root) / f"{CORPUS_ID}.db", test_root=self.root)
        self.service = FunnelService(CORPUS_ID, "code", path)
        self.addCleanup(self.service.close)
        self.counted = _CountingConnection(self.service.conn)
        self.service.conn = self.counted  # type: ignore[assignment]

    def send(self, envelope: dict[str, Any]) -> dict[str, Any]:
        self.counted.statements.clear()
        return self.service.handle(envelope)


class FunnelProtocolVersionTest(_FunnelCase):
    """The version denial itself: no fallback, no dispatch, no statement."""

    def test_the_wire_protocol_number_moved_past_the_sql_bearing_era(self) -> None:
        """A client built for the removed surface must not be describable as current."""

        self.assertGreater(FUNNEL_PROTOCOL, RETIRED_PROTOCOL)

    def test_a_request_carrying_no_protocol_version_is_denied(self) -> None:
        """Absence is the shape an old client actually has; it must not read as "current"."""

        answer = self.send({"op": "vector/status", "args": {}})
        self.assertEqual(answer["status"], "DENIED", answer)
        self.assertEqual(answer["code"], "DENIED_VECTOR_PROTOCOL_VERSION", answer)
        self.assertEqual(answer["expected_protocol"], FUNNEL_PROTOCOL, answer)
        self.assertEqual(self.counted.statements, [])

    def test_a_request_carrying_the_retired_protocol_version_is_denied(self) -> None:
        answer = self.send({"op": "vector/status", "args": {}, "protocol": RETIRED_PROTOCOL})
        self.assertEqual(answer["code"], "DENIED_VECTOR_PROTOCOL_VERSION", answer)
        self.assertEqual(answer["received_protocol"], RETIRED_PROTOCOL, answer)
        self.assertEqual(self.counted.statements, [])

    def test_a_future_protocol_version_is_denied_rather_than_downgraded(self) -> None:
        """A newer client is refused too: a fallback in either direction is the P-01 escape hatch."""

        answer = self.send({"op": "vector/status", "args": {}, "protocol": FUNNEL_PROTOCOL + 1})
        self.assertEqual(answer["code"], "DENIED_VECTOR_PROTOCOL_VERSION", answer)
        self.assertEqual(self.counted.statements, [])

    def test_a_boolean_is_not_accepted_as_a_protocol_version(self) -> None:
        """``True == 1`` in Python; a truthy field must never authenticate the wire contract."""

        answer = self.send({"op": "vector/status", "args": {}, "protocol": True})
        self.assertEqual(answer["code"], "DENIED_VECTOR_PROTOCOL_VERSION", answer)
        self.assertEqual(self.counted.statements, [])

    def test_the_denial_is_not_retryable(self) -> None:
        """A retry loop against an out-of-date client would hammer the funnel forever."""

        answer = self.send({"op": "vector/status", "args": {}})
        self.assertNotIn("retryable", answer, answer)

    def test_the_denial_names_the_action_that_resolves_it(self) -> None:
        answer = self.send({"op": "vector/status", "args": {}})
        self.assertIn("required_action", answer, answer)

    def test_a_correctly_versioned_request_is_served(self) -> None:
        """Non-vacuity: a gate that denied everything would prove nothing about the version."""

        answer = self.send({"op": "vector/status", "args": {}, "protocol": FUNNEL_PROTOCOL})
        self.assertEqual(answer["status"], "OK", answer)


class FunnelProtocolGateOrderTest(_FunnelCase):
    """The gate runs before dispatch, which is what makes it useful to an old client."""

    def test_a_removed_operation_is_a_version_denial_not_an_unknown_operation(self) -> None:
        """The headline P-01 obligation: the client is told it is out of date, not mistaken.

        ``vector/exec`` is the name an out-of-date client actually sends. Answering
        ``DENIED_VECTOR_OP_UNKNOWN`` would describe a typo; the client's real problem is its version.
        """

        for op in ("vector/exec", "vector/table-read", "vector/table-write"):
            with self.subTest(op=op):
                answer = self.send({"op": op, "args": {"sql": "SELECT 1"}})
                self.assertEqual(answer["code"], "DENIED_VECTOR_PROTOCOL_VERSION", answer)
                self.assertEqual(self.counted.statements, [])

    def test_a_removed_operation_at_the_current_version_is_simply_unknown(self) -> None:
        """A current client asking for a deleted op has no version problem; it has a bug."""

        for op in ("vector/exec", "vector/table-read", "vector/table-write"):
            with self.subTest(op=op):
                answer = self.send({"op": op, "args": {}, "protocol": FUNNEL_PROTOCOL})
                self.assertEqual(answer["code"], "DENIED_VECTOR_OP_UNKNOWN", answer)
                self.assertEqual(self.counted.statements, [])

    def test_an_unversioned_unknown_operation_is_still_a_version_denial(self) -> None:
        """The gate is on the envelope, not on a list of retired names it would have to be kept."""

        answer = self.send({"op": "vector/never-existed", "args": {}})
        self.assertEqual(answer["code"], "DENIED_VECTOR_PROTOCOL_VERSION", answer)


class FunnelProtocolExemptionTest(_FunnelCase):
    """``ping`` and ``shutdown`` answer an out-of-date client, and nothing else does."""

    def test_ping_answers_without_a_protocol_version_and_reports_the_number(self) -> None:
        """Version discovery: denying this would make the mismatch undiagnosable from the client."""

        reply = self.send({"op": "ping"})
        self.assertEqual(reply["status"], "OK", reply)
        self.assertEqual(reply["protocol"], FUNNEL_PROTOCOL, reply)

    def test_shutdown_answers_without_a_protocol_version(self) -> None:
        reply = self.send({"op": "shutdown", "args": {}})
        self.assertEqual(reply["status"], "OK", reply)
        self.assertTrue(self.service.stop_event.is_set())

    def test_the_exemption_is_exactly_ping_and_shutdown(self) -> None:
        """Pinned: widening the exemption by one op is how a data path escapes the gate."""

        self.assertEqual(sorted(vector_funnel.UNVERSIONED_OPS), sorted(UNVERSIONED_OPS))

    def test_every_other_declared_operation_is_gated(self) -> None:
        """Discovered from the funnel's own dispatch table, so a new op cannot forget the gate."""

        for op in sorted(self.service.dispatch()):
            with self.subTest(op=op):
                answer = self.send({"op": op, "args": {}})
                self.assertEqual(answer["code"], "DENIED_VECTOR_PROTOCOL_VERSION", answer)
                self.assertEqual(self.counted.statements, [])


class FunnelProtocolClientTest(unittest.TestCase):
    """The client stamps the version in exactly one place, so no call site can invent one."""

    def test_the_client_envelope_carries_this_engine_s_protocol_number(self) -> None:
        sent: dict[str, Any] = {}

        def send_request(root: Any, runtime_dir: Any, envelope: dict[str, Any],
                         timeout: float = 0.0) -> dict[str, Any]:
            sent.update(envelope)
            return {"status": "OK"}

        with temp_test_root("kaizen-funnel-envelope-") as root:
            runtime = guard_path(Path(root) / "vector" / CORPUS_ID, test_root=root)
            runtime.mkdir(parents=True)
            (runtime / vector_funnel.TOKEN_NAME).write_text("tok", encoding="utf-8")
            from unittest import mock
            with mock.patch("kaizen_components.orchestration.loopback.send_request", send_request), \
                    mock.patch("kaizen_components.vector_registry.funnel_runtime_dir",
                               return_value=runtime), \
                    mock.patch("kaizen_components.vector_registry.corpus_row",
                               return_value={"corpus_id": CORPUS_ID}), \
                    mock.patch("kaizen_components.vector_registry.shard_file",
                               return_value=Path(root) / "shard.db"):
                vector_store._send(CORPUS_ID, "vector/status", {})
        self.assertEqual(sent["protocol"], FUNNEL_PROTOCOL, sent)

    def test_only_one_module_stamps_the_protocol_onto_a_request(self) -> None:
        """P-01: exactly one place decides what version a request claims."""

        import ast

        from tests._harness import REPO_ROOT

        package = Path(REPO_ROOT) / "kaizen_components"
        stampers: list[str] = []
        for path in sorted(package.rglob("*.py")):
            if "__pycache__" in path.parts:
                continue
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
                if not isinstance(node, ast.Dict):
                    continue
                keys = {key.value for key in node.keys
                        if isinstance(key, ast.Constant) and isinstance(key.value, str)}
                if "protocol" in keys and "op" in keys:
                    stampers.append(f"{path.relative_to(package).as_posix()}:{node.lineno}")
        self.assertEqual([site.split(":")[0] for site in stampers], ["vector_store.py"], stampers)
