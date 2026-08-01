"""Static test mixins for provider_io."""

from __future__ import annotations

from tests._provider_io_target_support import (
    KaizenDenied,
    PROVIDER_CHUNK_BYTES,
    ProviderChunkAssembler,
    ProviderPairAssembler,
    _event,
    _hook_pair,
    base64,
    hashlib,
    provider_capture_pair_frames,
    validate_inline_payload,
    validate_provider_event,
)
class ProviderIOProtocolTestPart1:
    def test_inline_and_multichunk_payloads_are_exact(self):
        payload = b"x" * (PROVIDER_CHUNK_BYTES + 17)
        digest = hashlib.sha256(payload).hexdigest()
        inline = {
            "payload_format": "provider-event-bytes-v1",
            "payload_b64": base64.b64encode(payload).decode("ascii"),
            "payload_bytes": len(payload),
            "payload_sha256": digest,
        }
        self.assertEqual(validate_inline_payload(inline), payload)
        assembler = ProviderChunkAssembler()
        event = _event("ingress-chunk", "source-chunk")
        chunks = [payload[:PROVIDER_CHUNK_BYTES], payload[PROVIDER_CHUNK_BYTES:]]
        result = None
        for index, chunk in enumerate(chunks):
            result, next_index = assembler.accept(event, {
                "type": "provider_io_chunk", "transfer_id": "transfer-1",
                "index": index, "count": 2, "payload_bytes": len(payload),
                "payload_sha256": digest, "data_b64": base64.b64encode(chunk).decode("ascii"),
            })
            self.assertEqual(next_index, index + 1)
        self.assertEqual(result, payload)

    def test_transport_provider_and_gap_visibility_are_strict(self):
        hook = validate_provider_event({
            "type": "provider-event-v1", "ingress_event_id": "hook-1",
            "provider": "claude", "transport_id": "claude-hook",
            "vendor_session_root_id": "claude-session", "capture_kind": "status",
            "visibility": "displayed_to_user",
        })
        self.assertEqual(hook["transport_id"], "claude-hook")
        codex_hook = validate_provider_event({
            "type": "provider-event-v1", "ingress_event_id": "hook-2",
            "provider": "codex", "transport_id": "codex-hook",
            "vendor_session_root_id": "codex-session", "capture_kind": "status",
            "visibility": "displayed_to_user",
        })
        self.assertEqual(codex_hook["transport_id"], "codex-hook")
        with self.assertRaises(KaizenDenied) as mismatch:
            validate_provider_event({
                **_event("ingress-a", "source-a"), "provider": "claude",
            })
        self.assertEqual(mismatch.exception.code, "DENIED_PROVIDER_EVENT_TRANSPORT")
        with self.assertRaises(KaizenDenied) as gap:
            validate_provider_event({
                **_event("ingress-b", "source-b", kind="gap"), "visibility": "displayed_to_user",
            })
        self.assertEqual(gap.exception.code, "DENIED_PROVIDER_EVENT_VISIBILITY")

    def test_atomic_pair_frames_are_bounded_ordered_and_clear_after_rejection(self):
        occurrence_payload = b"x" * (PROVIDER_CHUNK_BYTES + 17)
        pair, _unused, gap_payload = _hook_pair(
            "pair-one",
            occurrence_payload=occurrence_payload,
        )
        frames = provider_capture_pair_frames(
            pair["occurrence_event"],
            occurrence_payload,
            pair["gap_event"],
            gap_payload,
            str(pair["pair_id"]),
        )
        self.assertGreater(len(frames), 2)
        assembler = ProviderPairAssembler()
        completed = None
        for frame in frames:
            completed, _next_member, _next_index = assembler.accept(frame)
        self.assertEqual(completed, (occurrence_payload, gap_payload))

        assembler.accept(frames[0])
        other_pair, other_occurrence, other_gap = _hook_pair("pair-two")
        other_frames = provider_capture_pair_frames(
            other_pair["occurrence_event"],
            other_occurrence,
            other_pair["gap_event"],
            other_gap,
            str(other_pair["pair_id"]),
        )
        with self.assertRaises(KaizenDenied) as rejected:
            assembler.accept(other_frames[0])
        self.assertEqual(rejected.exception.code, "DENIED_PROVIDER_IO_REPLAY_MISMATCH")
        completed = None
        for frame in other_frames:
            completed, _next_member, _next_index = assembler.accept(frame)
        self.assertEqual(completed, (other_occurrence, other_gap))
