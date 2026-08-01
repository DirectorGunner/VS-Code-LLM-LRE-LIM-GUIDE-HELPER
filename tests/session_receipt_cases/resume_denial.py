"""ARC-068: a receipt refusal on the resume path keeps its own code, and still reaps the preflight child.

``continuation_resume.py`` opens its receipt claim inside a deliberately broad ``except Exception`` whose
comment states what it is for: no preflight child may survive a record failure. The breadth is
load-bearing -- the handler kills the Codex adapter, clears its one-turn attachments, removes the vendor
runtime directory, and releases the writer claim -- so narrowing the catch to spare a denial would leak a
child process, which is worse than the defect it would fix.

What the broad catch must NOT do is answer a receipt refusal with ``ERROR_SESSION_RECORD``.
:func:`session_receipts.claim` raises ``DENIED_CLIENT_REQUEST_IN_PROGRESS`` for a duplicate still in
flight and ``DENIED_CLIENT_REQUEST_REPLAY_MISMATCH`` for a changed request under a reused id; both carry
the durable identifiers a client recovers through. Collapsing either into a generic record error tells
that client the record plane is broken and leaves it unable to distinguish its own duplicate submission
from a real fault.

Both halves are asserted here, and the second is what makes the first safe: every case -- denial and
generic fault alike -- checks the same teardown, so a denial that kept its code but skipped the reaping
fails just as loudly as one that lost its code.

The sibling that already does this is ``session_start.py:369-377``: cleanup, then ``denied.payload()``.
"""

from __future__ import annotations

import json
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import patch

from kaizen_components import agent_runs, db
from kaizen_components.orchestration import policy, session_receipts
from tests._fixture_isolation import assert_no_violations, clear_violations, temp_test_root
from tests.session_receipt_cases.replay_matrix import _Control

#: The conversation being resumed. Fixed ids keep the stubbed row reads and the seeded receipt in step.
RUN_ID = "ar_resume_denial"
SESSION_ID = "as_resume_denial"
PROMPT = "carry on from where we stopped"
CLIENT_REQUEST_ID = "chat:resume-denial"
#: Codex, because only a vendor-preopened engine has a preflight child at the claim, which is the whole
#: reason the catch is broad; ``agent`` because only a source-writer mode holds a writer claim to release.
ENGINE = "codex"
PERMISSION_MODE = "agent"


class _RecordingLease:
    """The writer lease seam, recording what the handler proved rather than asserting it in place."""

    def __init__(self) -> None:
        self.released: list[tuple[str | None, bool]] = []
        self.recovery_required = False

    def release(self, claim_id: str | None, *, termination_proven: bool = True) -> bool:
        self.released.append((claim_id, termination_proven))
        return True

    def require_recovery(self, _reason: str) -> None:
        self.recovery_required = True

    def recovery_denial(self) -> dict[str, Any]:
        return {"status": "DENIED", "code": "DENIED_WORKSPACE_RECOVERY_REQUIRED"}


class _PreflightChild:
    """A stand-in vendor adapter that records the exact teardown the broad catch exists to perform."""

    def __init__(self, vendor_runtime: Path, *, terminates: bool = True) -> None:
        self.cleared = 0
        self.kills = 0
        self._terminates = terminates
        self._kaizen_vendor_runtime = str(vendor_runtime)

    def clear_next_turn_artifacts(self) -> None:
        self.cleared += 1

    def kill(self) -> dict[str, Any]:
        self.kills += 1
        return {"status": "OK", "killed": self._terminates, "termination_proven": self._terminates}


class ResumeReceiptDenialTest(unittest.TestCase):
    """Drive a REAL ``session_receipts.claim`` refusal through ``_resume_driven_conversation``."""

    def setUp(self) -> None:
        clear_violations()
        self.addCleanup(assert_no_violations)
        root = temp_test_root("kaizen-resume-denial-")
        self.root = root.__enter__()
        self.addCleanup(root.__exit__, None, None, None)
        self.control = _Control(self.root)
        self.addCleanup(self.control.close)

    # --- harness ---------------------------------------------------------------------------------

    def _supervisor(self, *, terminates: bool = True):
        """A supervisor carrying the REAL teardown methods, with only the pre-claim resolution stubbed.

        Imported here rather than at module scope: importing the orchestration package runs
        ``paths.ensure_runtime_dirs``, which redirects process-global TEMP/TMP/TMPDIR, and the modules
        this one is collected beside build their own temp roots.
        """

        from kaizen_components.orchestration.supervisor import Supervisor

        workspace = self.root / "workspace"
        workspace.mkdir(parents=True, exist_ok=True)
        snapshot = policy.build_policy_snapshot(
            ENGINE, PERMISSION_MODE, str(workspace), [str(workspace)], [],
            protected_paths=[], vendor_config_paths=[],
        )
        self.snapshot_json = policy.snapshot_to_json(snapshot)
        self.profile_hash = snapshot.profile_hash
        self.vendor_runtime = (
            self.root / "AI" / "work" / "orchestration" / "runtime" / "vendor-driving" / "child"
        )
        self.vendor_runtime.mkdir(parents=True, exist_ok=True)
        self.child = _PreflightChild(self.vendor_runtime, terminates=terminates)
        self.lease = _RecordingLease()
        self.logs: list[str] = []

        supervisor = Supervisor.__new__(Supervisor)
        supervisor.repo_root = self.root
        # ARC-068 phase one stamps the request intent with the daemon that opened it, so the ownership
        # a later boot reconciles against is real rather than inferred.
        supervisor.nonce = "nonce-resume-denial"
        supervisor.workspace_root = workspace
        supervisor._driven = {}
        supervisor._driven_lock = threading.RLock()
        supervisor._driven_test_records = True
        supervisor._adapter_factory = None
        supervisor._writer_lease = self.lease
        supervisor.log = self.logs.append
        # Everything the resume resolves BEFORE the record claim; each returns its accepted shape so the
        # test exercises the claim and its failure handler rather than the eligibility ladder above them.
        supervisor._safe_reduce = lambda _run_id: {"terminal": True}
        supervisor._validate_session_workspace_root = lambda _root: None
        supervisor._durable_effective_profile = lambda _run_id: {}
        supervisor._resolve_resume_provider_target = lambda **_kwargs: (
            {"provider_target": None, "direct_claude_transport": False}, None)
        supervisor._engine_feature = lambda _engine, _feature: False
        supervisor._prepare_resume_local_profile = lambda **_kwargs: ({
            "durable_local_profile": {}, "local_backend_flags": {}, "local_provider": None,
            "image_attachments_enabled": False,
        }, None)
        supervisor._is_profile_continuation_snapshot = lambda _snapshot_json: False
        supervisor._driven_continuation_history = lambda _session_id, _engine: SimpleNamespace(
            messages=[], invalid_message_count=0, expired_artifacts=[])
        supervisor._retained_context_ids = lambda _history, _count: ((), ())
        supervisor._acquire_writer_claim = lambda _mode, **_kwargs: (
            SimpleNamespace(claim_id="claim-resume-denial"), None)
        supervisor._materialize_request_artifacts = lambda **_kwargs: (
            SimpleNamespace(runtime_context=[], attachments=[]), None)
        supervisor._resume_profile_views = lambda **_kwargs: {
            "effective_model": "codex-fixture", "reasoning_effort": None, "max_turns": None,
            "requested_model": None, "requested_reasoning_effort": None,
            "profile_hash": self.profile_hash, "effective": {"model": "codex-fixture"}, "requested": {},
        }
        supervisor._vendor_preflight = lambda *_args, **_kwargs: {
            "status": "OK", "adapter": self.child,
            "recorder": SimpleNamespace(flush_to=lambda _recorder: None),
            "effective": {"model": "codex-fixture"},
        }
        supervisor._stage_adapter_attachments = lambda _adapter, _attachments: None
        return supervisor

    def _run_rows(self):
        """The two row reads the resume performs, answered without a control-plane database."""

        run_row = (SESSION_ID, ENGINE, "subscription", PERMISSION_MODE, "codex-fixture", None, None,
                   None, self.profile_hash, self.snapshot_json)
        session_row = ("kaizen", "closed", "", self.snapshot_json, "subscription", PERMISSION_MODE,
                       self.profile_hash, None, None, ENGINE)

        def fetch_one(sql: str, params: tuple[Any, ...] = ()) -> tuple[Any, ...] | None:
            if "FROM agent_runs WHERE id" in sql:
                return run_row
            if "FROM agent_sessions WHERE id" in sql:
                return session_row
            if "ORDER BY created_at DESC" in sql:
                return (RUN_ID,)
            raise AssertionError(f"unexpected resume query: {sql}")

        return fetch_one

    def _seed_receipt(self, *, prompt: str = PROMPT, settle_as: str | None = None) -> None:
        """Leave a durable receipt for ``CLIENT_REQUEST_ID``, which is what makes the retry a replay."""

        session_receipts.claim(
            operation="session/turn",
            client_request_id=CLIENT_REQUEST_ID,
            request_sha256=session_receipts.turn_request_sha256(RUN_ID, prompt),
            effect=lambda _conn: (SESSION_ID, RUN_ID),
            is_test=True,
        )
        if settle_as is not None:
            session_receipts.settle(CLIENT_REQUEST_ID, state=settle_as, response_code="OK")

    def _resume(self, *, seed: Any = None, record_plane_fault: bool = False,
                terminates: bool = True) -> dict[str, Any]:
        """Seed the receipt plane, then resume the conversation under it, and return the response."""

        supervisor = self._supervisor(terminates=terminates)
        with patch.object(session_receipts, "write_tx", self.control.write_tx), \
                patch.object(session_receipts, "fetch_one", self.control.fetch_one), \
                patch.object(db, "fetch_one", self._run_rows()):
            if seed is not None:
                seed()
            if record_plane_fault:
                def refuse(*_args: Any, **_kwargs: Any):
                    raise RuntimeError("record plane down")

                with patch.object(agent_runs, "agent_run_start_conn", refuse):
                    return supervisor._resume_driven_conversation(
                        RUN_ID, PROMPT, {"client_request_id": CLIENT_REQUEST_ID})
            return supervisor._resume_driven_conversation(
                RUN_ID, PROMPT, {"client_request_id": CLIENT_REQUEST_ID})

    def _teardown_record(self) -> dict[str, Any]:
        """Exactly what the broad catch promises: no child, no attachments, no vendor dir, no claim."""

        return {
            "attachments_cleared": self.child.cleared,
            "adapter_kills": self.child.kills,
            "vendor_runtime_removed": not self.vendor_runtime.exists(),
            "claim_released": self.lease.released,
        }

    #: The teardown every path through the record catch must produce, denial or otherwise.
    REAPED = {
        "attachments_cleared": 1,
        "adapter_kills": 1,
        "vendor_runtime_removed": True,
        "claim_released": [("claim-resume-denial", True)],
    }

    # --- the denial keeps its own code ------------------------------------------------------------

    def test_an_in_progress_duplicate_keeps_its_own_denial_code_and_identifiers(self) -> None:
        """The client resubmitted a request already durable and in flight; it must be told exactly that."""

        response = self._resume(seed=self._seed_receipt)
        self.assertEqual(response["status"], "DENIED", response)
        self.assertEqual(response["code"], "DENIED_CLIENT_REQUEST_IN_PROGRESS", response)
        self.assertEqual(response["client_request_id"], CLIENT_REQUEST_ID, response)
        self.assertEqual(response["session_id"], SESSION_ID, response)
        self.assertEqual(response["agent_run_id"], RUN_ID, response)
        self.assertIn("required_action", response)
        self.assertEqual(self._teardown_record(), self.REAPED)

    def test_a_replay_mismatch_keeps_its_own_denial_code(self) -> None:
        """A reused client_request_id carrying a different message is a client-side fault, not a fault here."""

        response = self._resume(
            seed=lambda: self._seed_receipt(prompt="an entirely different message", settle_as="accepted"),
        )
        self.assertEqual(response["status"], "DENIED", response)
        self.assertEqual(response["code"], "DENIED_CLIENT_REQUEST_REPLAY_MISMATCH", response)
        self.assertEqual(response["client_request_id"], CLIENT_REQUEST_ID, response)
        self.assertEqual(self._teardown_record(), self.REAPED)

    # --- the cleanup guarantee the broad catch exists for -----------------------------------------

    def test_a_generic_record_plane_fault_is_still_the_generic_record_error(self) -> None:
        """The narrowing that would have been the wrong fix, pinned: a real fault keeps ERROR_SESSION_RECORD."""

        response = self._resume(record_plane_fault=True)
        self.assertEqual(response["status"], "ERROR", response)
        self.assertEqual(response["code"], "ERROR_SESSION_RECORD", response)
        self.assertEqual(response["session_id"], SESSION_ID, response)
        self.assertEqual(self._teardown_record(), self.REAPED)

    def test_a_denial_whose_child_could_not_be_proven_dead_returns_the_recovery_denial(self) -> None:
        """The writer-lease invariant outranks the denial: an unreaped child is never reported as DENIED."""

        response = self._resume(seed=self._seed_receipt, terminates=False)
        self.assertEqual(response["code"], "DENIED_WORKSPACE_RECOVERY_REQUIRED", response)
        self.assertTrue(self.lease.recovery_required)
        self.assertEqual(self.child.kills, 1)

    def test_the_denial_response_carries_no_receipt_content(self) -> None:
        """The receipt stores no prompt; the payload it is rendered into must not reintroduce one."""

        response = self._resume(seed=self._seed_receipt)
        self.assertNotIn(PROMPT, json.dumps(response, default=str))


if __name__ == "__main__":
    unittest.main()
