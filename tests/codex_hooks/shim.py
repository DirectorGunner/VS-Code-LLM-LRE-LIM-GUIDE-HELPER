"""Static test mixins for codex_observed_hooks."""

from __future__ import annotations

from tests.codex_hooks.support import (
    codex_hook_shim,
    hashlib,
    io,
    json,
    mock,
    validate_provider_event,
)
class CodexObserveShimTestPart1:
    def test_success_requires_exact_occurrence_and_gap_ack(self) -> None:
        raw = b'{"hook_event_name":"Stop","session_id":"codex-session"}\n'
        seen: list[tuple] = []
        capture = {
            "vendor_session_root_id": "codex-session",
            "gap_provider_io_id": "pio-gap",
        }

        def commit(event: str, payload: dict, exact: bytes, timeout: float) -> dict:
            seen.append(("commit", event, payload, exact, timeout))
            return capture

        def send(event: str, payload: dict, attestation: dict, timeout: float) -> dict:
            seen.append(("attest", event, payload, attestation, timeout))
            return {
                "status": "OK",
                "recorded": True,
                "capture_recorded": True,
                "gap_provider_io_id": "pio-gap",
            }

        code = codex_hook_shim.run_observe(
            timeout=3.0,
            read_payload=lambda: (json.loads(raw), raw),
            commit=commit,
            send=send,
        )
        self.assertEqual(code, 0)
        self.assertEqual(
            seen,
            [
                ("commit", "Stop", json.loads(raw), raw, 3.0),
                (
                    "attest",
                    "Stop",
                    {"hook_event_name": "Stop", "session_id": "codex-session"},
                    capture,
                    3.0,
                ),
            ],
        )

    def test_missing_commit_or_gap_ack_surfaces_failure(self) -> None:
        capture = {
            "vendor_session_root_id": "codex-session",
            "gap_provider_io_id": "pio-gap",
        }
        code = codex_hook_shim.run_observe(
            read_payload=lambda: (
                {"hook_event_name": "Stop", "session_id": "codex-session"},
                b"{}",
            ),
            commit=lambda *_args: (_ for _ in ()).throw(RuntimeError("commit failed")),
        )
        self.assertEqual(code, 1)
        for response in (
            {"status": "ERROR", "code": "ERROR_PROVIDER_IO_CAPTURE"},
            {"status": "OK", "recorded": False},
            {"status": "OK", "recorded": True, "capture_recorded": False},
            {
                "status": "OK",
                "recorded": True,
                "capture_recorded": True,
                "gap_provider_io_id": "wrong-gap",
            },
        ):
            with self.subTest(response=response):
                code = codex_hook_shim.run_observe(
                    read_payload=lambda: (
                        {"hook_event_name": "Stop", "session_id": "codex-session"},
                        b"{}",
                    ),
                    commit=lambda *_args: capture,
                    send=lambda *_args, result=response: result,
                )
                self.assertEqual(code, 1)

    def test_stdin_is_bounded_before_parse(self) -> None:
        stdin = mock.Mock(buffer=io.BytesIO(b"12345"))
        with mock.patch.object(codex_hook_shim, "MAX_STDIN_BYTES", 4), \
                mock.patch.object(codex_hook_shim.sys, "stdin", stdin), \
                self.assertRaisesRegex(codex_hook_shim.HookInputInvalid, "exceeds") as caught:
            codex_hook_shim._read_observe_payload()
        self.assertEqual(caught.exception.raw, b"1234")
        self.assertTrue(caught.exception.truncated)

    def test_invalid_intake_commits_exact_bounded_bytes_before_visible_failure(self) -> None:
        cases = (
            (b"{", "malformed_json"),
            (b"[]", "non_object_json"),
            (b'{"hook_event_name":"Future"}', "unsupported_event"),
        )
        for raw, reason in cases:
            with self.subTest(reason=reason):
                committed: list[tuple[str, bytes, bool, float]] = []
                send = mock.Mock(side_effect=AssertionError("invalid intake must not attest"))

                def commit_error(
                    failure_reason: str,
                    exact: bytes,
                    *,
                    truncated: bool,
                    timeout: float,
                ) -> dict:
                    committed.append((failure_reason, exact, truncated, timeout))
                    return {"type": "provider_hook_error_capture_attestation_v1"}

                stdin = mock.Mock(buffer=io.BytesIO(raw))
                with mock.patch.object(codex_hook_shim.sys, "stdin", stdin):
                    code = codex_hook_shim.run_observe(
                        timeout=3.0,
                        commit_error=commit_error,
                        send=send,
                    )
                self.assertEqual(code, 1)
                self.assertEqual(committed, [(reason, raw, False, 3.0)])
                send.assert_not_called()

    def test_oversize_intake_commits_only_the_exact_storable_prefix_before_failure(self) -> None:
        committed: list[tuple[str, bytes, bool, float]] = []

        def commit_error(
            reason: str,
            exact: bytes,
            *,
            truncated: bool,
            timeout: float,
        ) -> dict:
            committed.append((reason, exact, truncated, timeout))
            return {"type": "provider_hook_error_capture_attestation_v1"}

        stdin = mock.Mock(buffer=io.BytesIO(b"12345trailing"))
        send = mock.Mock(side_effect=AssertionError("oversize intake must not attest"))
        with mock.patch.object(codex_hook_shim, "MAX_STDIN_BYTES", 4), \
                mock.patch.object(codex_hook_shim.sys, "stdin", stdin):
            code = codex_hook_shim.run_observe(
                timeout=2.0,
                commit_error=commit_error,
                send=send,
            )
        self.assertEqual(code, 1)
        self.assertEqual(committed, [("payload_limit_exceeded", b"1234", True, 2.0)])
        send.assert_not_called()

    def test_error_capture_keeps_equal_oversize_invocations_distinct_and_stores_prefix_once(self) -> None:
        raw = b"same-prefix"
        calls: list[tuple[dict, bytes, dict, bytes, str]] = []

        def commit(
            occurrence: dict,
            exact: bytes,
            gap: dict,
            gap_exact: bytes,
            *,
            pair_id: str,
            timeout: float,
        ) -> dict:
            calls.append((occurrence, exact, gap, gap_exact, pair_id))
            ordinal = len(calls)
            return {
                "occurrence": {
                    "provider_io_id": f"pio-{ordinal}-occurrence",
                    "session_id": "session-1",
                    "agent_run_id": "run-1",
                },
                "gap": {
                    "provider_io_id": f"pio-{ordinal}-gap",
                    "session_id": "session-1",
                    "agent_run_id": "run-1",
                },
                "session_id": "session-1",
                "agent_run_id": "run-1",
            }

        invocation_ids = (mock.Mock(hex="first"), mock.Mock(hex="second"))
        with mock.patch.object(codex_hook_shim.uuid, "uuid4", side_effect=invocation_ids), \
                mock.patch.object(codex_hook_shim, "_commit_provider_pair", side_effect=commit):
            first = codex_hook_shim._commit_error_capture(
                "payload_limit_exceeded", raw, truncated=True, timeout=1.0,
            )
            second = codex_hook_shim._commit_error_capture(
                "payload_limit_exceeded", raw, truncated=True, timeout=1.0,
            )

        first_pair, second_pair = calls
        self.assertNotEqual(first["occurrence_ingress_event_id"], second["occurrence_ingress_event_id"])
        self.assertEqual(first_pair[0]["capture_kind"], "error")
        self.assertEqual(second_pair[0]["capture_kind"], "error")
        self.assertEqual(first_pair[1], raw)
        self.assertEqual(second_pair[1], raw)
        self.assertEqual(first_pair[4], "codex-hook-first")
        self.assertEqual(first_pair[2]["ingress_event_id"], "codex-hook-first:error:gap-after")
        self.assertNotIn(raw, first_pair[3])
        gap_metadata = json.loads(first_pair[3])
        self.assertEqual(gap_metadata["retained_payload_sha256"], hashlib.sha256(raw).hexdigest())
        self.assertEqual(gap_metadata["retained_payload_bytes"], len(raw))
        self.assertTrue(gap_metadata["truncated"])
        self.assertEqual(second_pair[2]["ingress_event_id"], "codex-hook-second:error:gap-after")

    def test_capture_identity_and_transfers_are_stable_within_one_invocation(self) -> None:
        raw = b'{"hook_event_name":"Stop","session_id":"codex-session"}'
        calls: list[tuple[dict, bytes, dict, bytes, str, float]] = []

        def commit(
            occurrence: dict,
            exact: bytes,
            gap: dict,
            gap_exact: bytes,
            *,
            pair_id: str,
            timeout: float,
        ) -> dict:
            calls.append((occurrence, exact, gap, gap_exact, pair_id, timeout))
            return {
                "occurrence": {
                    "provider_io_id": "pio-occurrence",
                    "session_id": "session-1",
                    "agent_run_id": "run-1",
                },
                "gap": {
                    "provider_io_id": "pio-gap",
                    "session_id": "session-1",
                    "agent_run_id": "run-1",
                },
                "session_id": "session-1",
                "agent_run_id": "run-1",
            }

        fixed = mock.Mock(hex="fixed-invocation")
        with mock.patch.object(codex_hook_shim.uuid, "uuid4", return_value=fixed), \
                mock.patch.object(codex_hook_shim, "_commit_provider_pair", side_effect=commit):
            capture = codex_hook_shim._commit_hook_capture(
                "Stop", json.loads(raw), raw, 7.0,
            )

        pair = calls[0]
        self.assertEqual(pair[0]["ingress_event_id"], "codex-hook-fixed-invocation:occurrence")
        self.assertEqual(pair[2]["ingress_event_id"], "codex-hook-fixed-invocation:occurrence:gap-after")
        self.assertEqual(pair[4], "codex-hook-fixed-invocation")
        self.assertEqual(pair[5], 7.0)
        self.assertEqual(capture["occurrence_provider_io_id"], "pio-occurrence")
        self.assertEqual(capture["gap_provider_io_id"], "pio-gap")

    def test_invalid_optional_identity_is_hashed_without_rejecting_exact_bytes(self) -> None:
        raw = b'{"hook_event_name":"Stop","session_id":{"bad":true}}'
        event = validate_provider_event(codex_hook_shim._capture_event(
            "Stop",
            {
                "hook_event_name": "Stop",
                "session_id": {"bad": True},
                "turn_id": "x" * 600,
                "last_assistant_message": "visible",
            },
            raw,
            "codex-hook-test:occurrence",
        ))
        self.assertTrue(event["vendor_session_root_id"].startswith("codex-hook-session-sha256-"))
        self.assertTrue(event["vendor_turn_id"].startswith("codex-hook-turn-sha256-"))
        self.assertEqual(event["display_text"], "visible")

    def test_completed_replay_ack_short_circuits_chunks_but_non_ok_ack_is_rejected(self) -> None:
        raw = b"x" * ((1 << 20) + 1)
        event = codex_hook_shim._capture_event(
            "Stop",
            {"hook_event_name": "Stop", "session_id": "codex-session"},
            raw,
            "codex-hook-replay:occurrence",
        )
        gap, gap_raw = codex_hook_shim._gap_event(event, event["ingress_event_id"])
        occurrence_ack = {
            "status": "OK",
            "type": "provider_io_ack",
            "provider_io_id": "pio-1",
            "session_id": "session-1",
            "agent_run_id": "run-1",
            "payload_sha256": hashlib.sha256(raw).hexdigest(),
            "payload_bytes": len(raw),
            "deduplicated": True,
        }
        gap_ack = {
            **occurrence_ack,
            "provider_io_id": "pio-gap",
            "payload_sha256": hashlib.sha256(gap_raw).hexdigest(),
            "payload_bytes": len(gap_raw),
        }
        ack = {
            "status": "OK",
            "type": "provider_io_pair_ack",
            "pair_id": "codex-hook-replay",
            "session_id": "session-1",
            "agent_run_id": "run-1",
            "occurrence": occurrence_ack,
            "gap": gap_ack,
            "deduplicated": True,
        }
        with mock.patch(
            "kaizen_components.orchestration.supervisor.send_control",
            return_value=ack,
        ) as send:
            result = codex_hook_shim._commit_provider_pair(
                event,
                raw,
                gap,
                gap_raw,
                pair_id="codex-hook-replay",
                timeout=2.0,
            )
        self.assertTrue(result["deduplicated"])
        send.assert_called_once()
        with mock.patch(
            "kaizen_components.orchestration.supervisor.send_control",
            return_value={**ack, "status": "DENIED"},
        ), self.assertRaises(codex_hook_shim.ProviderCaptureUnavailable):
            codex_hook_shim._commit_provider_pair(
                event,
                raw,
                gap,
                gap_raw,
                pair_id="codex-hook-replay",
                timeout=2.0,
            )
