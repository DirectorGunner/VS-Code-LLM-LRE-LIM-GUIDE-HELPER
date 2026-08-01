"""D-06 + CLAUDE F-02 contract: a denial names the plane it closed on and whether another path may answer.

Two requirements land on one envelope, which is why they are proved together. The write gate answered with a
bare code (``runtime_registration.py:192``), so a client meeting it learned neither which plane was dark nor
which integrity check darkened it -- while ``_initialize_model_io`` had already computed both and published
them to the boot report. And the extension's read client decided whether to retry a read through the
zero-process CLI path by matching an exact three-code list held CLIENT-side, so a write-gate code added later
would silently lose its fallback.

The same envelope answers both. ``domain`` and ``invariants`` name what the gate measured; ``fallback_eligible``
publishes engine-side the classification the C8 read already performs
(``session_read_model/session_queries.py:145-150``) -- a denial that reports the PLANE may be retried through a
path that does not depend on the gate, a per-request read fault may not, because every path reading the same
store reproduces it identically.

Names and counts only, and that is load-bearing here rather than incidental: this envelope reaches the
extension exactly as the boot report and the daemon status payload do, and a scanner ``sample`` carries row
content. The privacy case below runs the REAL boot gate against a sample-carrying scan and asserts the
envelopes it feeds are clean, so the proof covers the projection rather than a hand-built status dict.
"""

from __future__ import annotations

import json
from types import SimpleNamespace
from unittest import mock

from kaizen_components.database_lifecycle import integrity_report as report
from kaizen_components.denials import KaizenDenied

# Row content a scanner puts in its `sample`. Distinctive strings so a leak is unambiguous in a substring
# assertion rather than a shape comparison that a future field could satisfy accidentally.
_LEAKY_INVARIANTS = (
    {"invariant": "model_io_integrity", "violations": 3,
     "sample": [{"model_io_id": "leaky-envelope-model-io-id"}]},
    {"invariant": "provider_io_exact_append_only", "violations": 7,
     "sample": [{"provider_io_id": "leaky-envelope-provider-io-id"}]},
)

_LEAKY_RELATIONSHIPS = (
    {"child": "model_io_entries.session_id", "parent": "agent_sessions.id", "orphans": 4,
     "sample": [{"child_id": 9, "missing_ref": "leaky-envelope-session"}]},
)

_LEAKS = ("leaky-envelope-model-io-id", "leaky-envelope-provider-io-id", "leaky-envelope-session")


def _scan(*, ready: bool) -> dict:
    """One partitioned report whose model/provider block is open, or violated with sample-carrying rows.

    Built through the real ``integrity_report.partition`` rather than hand-written: a hand-built block would
    let this keep passing after the projection it exists to prove has drifted away from it.
    """

    return report.partition(
        relationships=[] if ready else list(_LEAKY_RELATIONSHIPS),
        invariants=[] if ready else list(_LEAKY_INVARIANTS),
        mode="startup-safe",
        derived=None,
    )


def _booted_supervisor(*, ready: bool) -> tuple[object, list[str]]:
    """Run the real ``_initialize_model_io`` against a stubbed control plane; return it and its log."""

    from kaizen_components.orchestration.supervision import boot_control
    from kaizen_components.orchestration.supervisor import Supervisor

    supervisor = Supervisor.__new__(Supervisor)  # boot gate only; no lease, runtime dir, or DB
    lines: list[str] = []
    supervisor.log = lines.append
    supervisor.nonce = "denial-envelope-fixture"
    supervisor._model_io_store = object()
    supervisor._gate_domains = None
    supervisor._model_io_status = None
    with mock.patch("kaizen_components.db.ensure_schema"), \
            mock.patch("kaizen_components.db.integrity_scan", return_value=_scan(ready=ready)), \
            mock.patch("kaizen_components.db.fetch_all", return_value=[]), \
            mock.patch.object(boot_control, "recover_stranded_model_io", return_value=[]):
        supervisor._initialize_model_io()
    return supervisor, lines


def _read_probe(**attributes: object) -> object:
    """A supervisor carrying only what one read handler touches, so no daemon state is constructed."""

    from kaizen_components.orchestration.supervisor import Supervisor

    supervisor = Supervisor.__new__(Supervisor)
    supervisor.log = lambda _message: None
    for name, value in attributes.items():
        setattr(supervisor, name, value)
    return supervisor


class _RaisingHistory:
    """A history/provider store whose read raises one exact ``KaizenDenied``."""

    def __init__(self, denial: KaizenDenied) -> None:
        self._denial = denial

    def list_model_io(self, args: dict) -> dict:
        raise self._denial

    def list_entries(self, args: dict) -> dict:
        raise self._denial


def _c8_read(denial: KaizenDenied) -> dict:
    """Run the real C8 read with a store that raises ``denial``, touching no database."""

    from kaizen_components.orchestration.session_read_model import session_queries

    with mock.patch.object(session_queries, "_db_exists", return_value=True), \
            mock.patch.object(
                session_queries, "_IdentityValidatedSessionReads",
                lambda _db: SimpleNamespace(read_retry=None, ensure_schema=None),
            ), \
            mock.patch.object(session_queries, "ModelIOStore", lambda **_kwargs: object()), \
            mock.patch.object(session_queries, "HistoryService", lambda _store: _RaisingHistory(denial)):
        return session_queries.session_model_io_read({"agent_run_id": "ar_envelope_fixture"})


class DenialEnvelopePart:
    """Bound to a ``TestCase`` in ``tests/test_model_io``."""

    # --- CLAUDE F-02: the gate says which plane closed and which checks closed it ------------------

    def test_the_closed_gate_envelopes_name_the_domain_and_the_failing_checks(self) -> None:
        """Both write-gate envelopes carry the gated domain and the named checks, worst first."""

        supervisor, _lines = _booted_supervisor(ready=False)
        named = [
            {"invariant": "provider_io_exact_append_only", "violations": 7},
            {"invariant": "orphaned_reference:model_io_entries.session_id->agent_sessions.id",
             "violations": 4},
            {"invariant": "model_io_integrity", "violations": 3},
        ]
        for envelope in (supervisor._model_io_unavailable(), supervisor._provider_io_unavailable()):
            with self.subTest(code=envelope["code"]):
                self.assertEqual(envelope["domain"], "model_provider_writes", envelope)
                self.assertEqual(envelope["invariants"], named, envelope)

    def test_the_gate_domain_is_the_one_the_gate_registry_declares(self) -> None:
        """The published domain is the report's own answer for this gate site, not a restated literal."""

        supervisor, _lines = _booted_supervisor(ready=False)
        self.assertEqual(
            supervisor._model_io_unavailable()["domain"],
            report.GATED_OPERATIONS["supervisor.model_io_boot_gate"],
        )

    def test_the_boot_payload_and_log_name_the_domain_on_both_branches(self) -> None:
        """An open gate publishes the domain too, so a status consumer never branches on absence."""

        for ready in (True, False):
            with self.subTest(ready=ready):
                supervisor, lines = _booted_supervisor(ready=ready)
                self.assertEqual(supervisor._model_io_status["domain"], "model_provider_writes")
        self.assertIn("domain=model_provider_writes", lines[0])

    def test_the_provider_envelope_keeps_its_own_code_and_still_nests_the_reason(self) -> None:
        """Naming the plane must not relabel the provider-capture gate or lose its underlying code."""

        supervisor, _lines = _booted_supervisor(ready=False)
        envelope = supervisor._provider_io_unavailable()
        self.assertEqual(envelope["code"], "DENIED_PROVIDER_IO_PERSISTENCE")
        self.assertEqual(envelope["persistence_code"], "DENIED_MODEL_IO_INTEGRITY")
        self.assertEqual(supervisor._model_io_unavailable()["code"], "DENIED_MODEL_IO_INTEGRITY")

    def test_no_scanner_sample_or_row_content_reaches_either_gate_envelope(self) -> None:
        """The privacy contract, on the surface this task widened: names and counts only, still."""

        supervisor, lines = _booted_supervisor(ready=False)
        envelopes = (supervisor._model_io_unavailable(), supervisor._provider_io_unavailable())
        serialized = json.dumps(envelopes, sort_keys=True) + "\n".join(lines)
        self.assertNotIn("sample", serialized)
        for leak in _LEAKS:
            self.assertNotIn(leak, serialized)
        for envelope in envelopes:
            for entry in envelope["invariants"]:
                self.assertEqual(set(entry), {"invariant", "violations"}, entry)

    def test_a_caller_editing_the_envelope_cannot_reach_the_gate_status(self) -> None:
        """The envelope is handed out; the published gate status it was projected from is not."""

        supervisor, _lines = _booted_supervisor(ready=False)
        envelope = supervisor._model_io_unavailable()
        envelope["invariants"][0]["violations"] = 99
        envelope["invariants"].append({"invariant": "invented", "violations": 1})
        self.assertEqual(supervisor._model_io_status["invariants"][0]["violations"], 7)
        self.assertEqual(len(supervisor._model_io_status["invariants"]), 3)

    # --- D-06: the envelope carries fallback eligibility, so the client stops guessing -------------

    def test_both_gate_envelopes_are_fallback_eligible(self) -> None:
        """A gate denial reports the PLANE, so a read of committed history may be retried elsewhere."""

        supervisor, _lines = _booted_supervisor(ready=False)
        self.assertIs(supervisor._model_io_unavailable()["fallback_eligible"], True)
        self.assertIs(supervisor._provider_io_unavailable()["fallback_eligible"], True)

    def test_a_per_request_read_fault_from_the_daemon_is_not_fallback_eligible(self) -> None:
        """The loopback read handlers label their own denials: retrying one only reproduces it."""

        model_io = _read_probe(_history_service=_RaisingHistory(
            KaizenDenied("DENIED_MODEL_IO_NOT_FOUND", {"required_action": "name an existing entry"}),
        ))._handle_session_model_io({"agent_run_id": "ar_envelope_fixture"})
        provider_io = _read_probe(_provider_io_store=_RaisingHistory(
            KaizenDenied("DENIED_PROVIDER_IO_READ_CURSOR", {"required_action": "resubmit the cursor"}),
        ))._handle_session_provider_io({"agent_run_id": "ar_envelope_fixture"})
        self.assertEqual(model_io["code"], "DENIED_MODEL_IO_NOT_FOUND")
        self.assertEqual(provider_io["code"], "DENIED_PROVIDER_IO_READ_CURSOR")
        self.assertIs(model_io["fallback_eligible"], False)
        self.assertIs(provider_io["fallback_eligible"], False)

    def test_the_c8_read_publishes_the_classification_it_already_performs(self) -> None:
        """The cited three-way split now LABELS its two denial legs instead of only shaping them."""

        per_request = _c8_read(
            KaizenDenied("DENIED_MODEL_IO_NOT_FOUND", {"required_action": "name an existing entry"}),
        )
        self.assertEqual(per_request["code"], "DENIED_MODEL_IO_NOT_FOUND")
        self.assertIs(per_request["fallback_eligible"], False)

        plane = _c8_read(KaizenDenied("DENIED_SCHEMA_SHAPE_DIVERGENT", {}))
        self.assertEqual(plane["code"], "DENIED_SCHEMA_SHAPE_DIVERGENT")
        self.assertIs(plane["fallback_eligible"], True)

    def test_the_zero_process_read_labels_an_absent_plane_as_fallback_eligible(self) -> None:
        """An absent database is the plane speaking, not an answer to this request."""

        from kaizen_components.orchestration.session_read_model import session_queries

        with mock.patch.object(session_queries, "_db_exists", return_value=False):
            payload = session_queries.session_model_io_read({"agent_run_id": "ar_envelope_fixture"})
        self.assertEqual(payload["code"], "DENIED_MODEL_IO_PERSISTENCE")
        self.assertIs(payload["fallback_eligible"], True)
