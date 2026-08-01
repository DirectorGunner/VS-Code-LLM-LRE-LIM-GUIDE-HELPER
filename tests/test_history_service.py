from __future__ import annotations

import base64
import hashlib
import json
import unittest

from kaizen_components.denials import KaizenDenied
from kaizen_components.orchestration.history_service import HistoryService
from kaizen_components.orchestration import loopback


class _Store:
    def __init__(self) -> None:
        self.revision: dict[str, object] | None = None
        self.revision_count = 0
        original_payload = {
            "callback": "tool",
            "name": "ReadFile",
            "input": {"path": "README.md"},
            "call_id": "call-1",
        }
        self.entries: dict[str, dict[str, object]] = {
            "audit-original": {
                "id": "audit-original",
                "session_id": "session-1",
                "agent_run_id": "run-1",
                "direction": "inbound",
                "boundary_kind": "callback_input",
                "payload_format": "sdk-json-v1",
                "delivery_state": "committed",
                "payload": json.dumps(original_payload, sort_keys=True, separators=(",", ":")).encode(),
            },
            "audit-revision": {
                "id": "audit-revision",
                "session_id": "session-1",
                "agent_run_id": "run-1",
                "direction": "internal",
                "boundary_kind": "revision",
                "payload_format": "revision-json-v1",
                "delivery_state": "recorded",
                "payload": json.dumps({
                    "edited_payload": {**original_payload, "input": {"path": "AGENTS.md"}},
                    "reason": "Read the project contract first",
                    "revises_model_io_id": "audit-original",
                }, sort_keys=True, separators=(",", ":")).encode(),
            },
        }

    def list_entry_metadata(self, agent_run_id: str, *, after_id: str | None, limit: int) -> list[dict[str, object]]:
        self.list_call = (agent_run_id, after_id, limit)
        return [{
            "id": "mio-1",
            "agent_run_id": agent_run_id,
            "session_id": "session-1",
            "payload_sha256": "a" * 64,
            "payload_bytes": 14,
        }]

    def read_payload_chunk(self, agent_run_id: str, model_io_id: str, index: int) -> dict[str, object]:
        self.chunk_call = (agent_run_id, model_io_id, index)
        payload = b"x" * (192 * 1024) if model_io_id == "mio-large" else b'{"exact":true}'
        return {
            "entry": {
                "id": model_io_id,
                "agent_run_id": agent_run_id,
                "session_id": "session-1",
                "payload_sha256": hashlib.sha256(payload).hexdigest() if model_io_id == "mio-large" else "a" * 64,
                "payload_bytes": len(payload),
            },
            "index": index,
            "count": 1,
            "payload": payload,
        }

    def get(self, model_io_id: str) -> dict[str, object] | None:
        if model_io_id == "mio-1":
            return {"id": model_io_id, "session_id": "session-1"}
        return self.entries.get(model_io_id)

    def record_revision(self, **kwargs: object) -> dict[str, object]:
        self.revision_count += 1
        self.revision = kwargs
        return {
            "model_io_id": "revision-1",
            "payload_sha256": "b" * 64,
            "payload_bytes": len(kwargs["payload"]),
            "delivery_state": "recorded",
        }


class HistoryServiceTest(unittest.TestCase):
    def setUp(self) -> None:
        self.store = _Store()
        self.service = HistoryService(self.store)  # type: ignore[arg-type]

    def test_history_returns_metadata_then_one_bounded_exact_chunk(self) -> None:
        result = self.service.list_model_io({"agent_run_id": "run-1", "limit": 10})
        self.assertEqual(self.store.list_call, ("run-1", None, 10))
        self.assertNotIn("payload", result["entries"][0])
        self.assertNotIn("payload_base64", result["entries"][0])
        self.assertEqual(result["next_after_id"], "mio-1")
        chunked = self.service.list_model_io({"agent_run_id": "run-1", "model_io_id": "mio-1", "index": 0})
        self.assertEqual(self.store.chunk_call, ("run-1", "mio-1", 0))
        self.assertEqual(chunked["chunk"], {
            "type": "model_io_chunk",
            "transfer_id": "mio-1",
            "index": 0,
            "count": 1,
            "payload_bytes": 14,
            "payload_sha256": "a" * 64,
            "data_b64": "eyJleGFjdCI6dHJ1ZX0=",
        })

    def test_history_modes_reject_ambiguous_arguments(self) -> None:
        with self.assertRaises(KaizenDenied):
            self.service.list_model_io({"agent_run_id": "run-1", "model_io_id": "mio-1"})
        with self.assertRaises(KaizenDenied):
            self.service.list_model_io({"agent_run_id": "run-1", "unexpected": True})

    def test_maximum_history_chunk_fits_the_public_loopback_frame(self) -> None:
        response = self.service.list_model_io({"agent_run_id": "run-1", "model_io_id": "mio-large", "index": 0})
        encoded = loopback._encode_response(response)
        self.assertLessEqual(len(encoded), loopback.MAX_LINE_BYTES)
        self.assertEqual(json.loads(encoded)["status"], "OK")

    def test_revision_is_canonical_and_correlated(self) -> None:
        result = self.service.revise({
            "agent_run_id": "run-1",
            "correlation_id": "edit-request-1",
            "revises_model_io_id": "mio-1",
            "edited_payload": {"z": 1, "a": 2},
            "reason": "Use the corrected copy",
        })
        self.assertEqual(result["revision_id"], "revision-1")
        assert self.store.revision is not None
        self.assertEqual(self.store.revision["session_id"], "session-1")
        self.assertEqual(self.store.revision["source_event_id"], "edit-request-1")
        self.assertEqual(json.loads(self.store.revision["payload"]), {
            "edited_payload": {"a": 2, "z": 1},
            "reason": "Use the corrected copy",
            "revises_model_io_id": "mio-1",
        })

    def test_revision_requires_original_reason_and_payload(self) -> None:
        with self.assertRaises(KaizenDenied):
            self.service.revise({"agent_run_id": "run-1", "revises_model_io_id": "missing", "edited_payload": {}, "reason": "x"})
        with self.assertRaises(KaizenDenied):
            self.service.revise({"agent_run_id": "run-1", "revises_model_io_id": "mio-1", "edited_payload": {}, "reason": ""})
        with self.assertRaises(KaizenDenied):
            self.service.revise({"agent_run_id": "run-1", "revises_model_io_id": "mio-1", "reason": "x"})

    def test_large_revision_upload_is_chunked_bounded_and_final_ack_retry_is_idempotent(self) -> None:
        edited_bytes = json.dumps({"text": "x" * (1024 * 1024 + 17)}, separators=(",", ":")).encode()
        digest = hashlib.sha256(edited_bytes).hexdigest()
        chunk_bytes = 192 * 1024
        count = (len(edited_bytes) + chunk_bytes - 1) // chunk_bytes
        final_request: dict[str, object] | None = None
        final_result: dict[str, object] | None = None
        for index in range(count):
            part = edited_bytes[index * chunk_bytes:(index + 1) * chunk_bytes]
            request = {
                "agent_run_id": "run-1",
                "revises_model_io_id": "mio-1",
                "reason": "Review the complete large input",
                "transfer_id": "transfer-large",
                "index": index,
                "count": count,
                "payload_bytes": len(edited_bytes),
                "payload_sha256": digest,
                "data_b64": base64.b64encode(part).decode("ascii"),
            }
            self.assertLess(len(json.dumps(request).encode()), 1 << 20)
            final_request = request
            final_result = self.service.revise(request)
        assert final_request is not None and final_result is not None
        self.assertTrue(final_result["complete"])
        self.assertEqual(final_result["revision_id"], "revision-1")
        self.assertEqual(self.store.revision_count, 1)
        self.assertEqual(self.service.revise(final_request), final_result)
        self.assertEqual(self.store.revision_count, 1)
        assert self.store.revision is not None
        envelope = json.loads(self.store.revision["payload"])
        self.assertEqual(envelope["edited_payload"]["text"], "x" * (1024 * 1024 + 17))

    def test_revision_upload_rejects_nonzero_start_and_bad_final_hash(self) -> None:
        payload = b'{}'
        common = {
            "agent_run_id": "run-1",
            "revises_model_io_id": "mio-1",
            "reason": "Correct it",
            "count": 1,
            "payload_bytes": len(payload),
            "payload_sha256": "0" * 64,
            "data_b64": base64.b64encode(payload).decode("ascii"),
        }
        with self.assertRaises(KaizenDenied) as order:
            self.service.revise({**common, "transfer_id": "bad-order", "index": 1})
        self.assertEqual(order.exception.code, "DENIED_MODEL_IO_CHUNK_ORDER")
        with self.assertRaises(KaizenDenied) as digest:
            self.service.revise({**common, "transfer_id": "bad-hash", "index": 0})
        self.assertEqual(digest.exception.code, "DENIED_MODEL_IO_PAYLOAD_HASH")

    def test_audit_revision_selects_only_the_edited_input(self) -> None:
        selected = self.service.select_audit_revision(
            agent_run_id="run-1",
            original_model_io_id="audit-original",
            source_revision_id="audit-revision",
            tool="ReadFile",
            call_id="call-1",
        )
        self.assertEqual(selected, {
            "source_revision_id": "audit-revision",
            "input": {"path": "AGENTS.md"},
            "original_model_io_id": "audit-original",
        })

    def test_audit_revision_rejects_cross_run_and_identity_changes(self) -> None:
        with self.assertRaises(KaizenDenied):
            self.service.audit_original(
                agent_run_id="run-2",
                original_model_io_id="audit-original",
                tool="ReadFile",
                call_id="call-1",
            )
        revision = self.store.entries["audit-revision"]
        payload = json.loads(revision["payload"])
        payload["edited_payload"]["call_id"] = "other-call"
        revision["payload"] = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
        with self.assertRaises(KaizenDenied):
            self.service.select_audit_revision(
                agent_run_id="run-1",
                original_model_io_id="audit-original",
                source_revision_id="audit-revision",
                tool="ReadFile",
                call_id="call-1",
            )


if __name__ == "__main__":
    unittest.main()
