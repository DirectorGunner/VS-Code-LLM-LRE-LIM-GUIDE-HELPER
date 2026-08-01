import assert from "node:assert/strict";
import test from "node:test";
import * as crypto from "node:crypto";

import {
  assembleModelIoEntry,
  attributeModelIoTranscript,
  ConversationHistoryStore,
  ModelIoWireEntry,
  transcriptFromModelIo,
  verifyModelIoChunk,
  verifyModelIoMetadata,
  verifyModelIoPage,
} from "../../extension/src/conversationHistory";

const CHUNK_BYTES = 192 * 1024;

function record(id: string, boundaryKind: "user_message" | "sdk_message", body: unknown, deliveryState = "committed") {
  const payload = Buffer.from(JSON.stringify(body), "utf-8");
  const entry = {
    id, created_at: "2026-07-18T00:00:00Z", session_id: "session-1", agent_run_id: "run-1", turn_id: "turn-1",
    direction: boundaryKind === "user_message" ? "outbound" : "inbound", boundary_kind: boundaryKind,
    payload_format: "sdk-json-v1", payload_sha256: crypto.createHash("sha256").update(payload).digest("hex"), payload_bytes: payload.byteLength,
    delivery_state: deliveryState,
  };
  return { entry, payload };
}

function chunkResponse(entry: ModelIoWireEntry, payload: Buffer, index: number, overrides: Record<string, unknown> = {}) {
  const count = Math.max(1, Math.ceil(payload.byteLength / CHUNK_BYTES));
  const data = payload.subarray(index * CHUNK_BYTES, Math.min(payload.byteLength, (index + 1) * CHUNK_BYTES));
  return {
    status: "OK", agent_run_id: "run-1", entry,
    chunk: {
      type: "model_io_chunk", transfer_id: entry.id, index, count, payload_bytes: entry.payload_bytes,
      payload_sha256: entry.payload_sha256, data_b64: data.toString("base64"), ...overrides,
    },
  };
}

function verifyRecord(rawEntry: Record<string, unknown>, payload: Buffer) {
  const entry = verifyModelIoMetadata([rawEntry])[0];
  const chunks = Array.from({ length: Math.max(1, Math.ceil(payload.byteLength / CHUNK_BYTES)) }, (_, index) =>
    verifyModelIoChunk(entry, "run-1", index, chunkResponse(entry, payload, index)));
  return assembleModelIoEntry(entry, chunks);
}

test("metadata and contiguous chunks project only committed message boundaries", () => {
  const user = record("io-user", "user_message", { prompt: "hello" });
  const assistant = record("io-assistant", "sdk_message", { role: "assistant", content: [{ type: "text", text: "world" }] });
  const prepared = record("io-prepared", "user_message", { prompt: "hidden" }, "prepared");
  const entries = [verifyRecord(user.entry, user.payload), verifyRecord(assistant.entry, assistant.payload), verifyRecord(prepared.entry, prepared.payload)];
  assert.deepEqual(transcriptFromModelIo(entries).map(({ role, text }) => ({ role, text })), [
    { role: "user", text: "hello" }, { role: "assistant", text: "world" },
  ]);
});

test("model-I/O attribution is applied only to reconstructed assistant replies", () => {
  const messages = attributeModelIoTranscript([
    { role: "user", text: "prompt", source: "driven" },
    { role: "assistant", text: "reply", source: "driven" },
  ], { provider: "claude", model: "claude-opus" });
  assert.deepEqual(messages, [
    { role: "user", text: "prompt", source: "driven" },
    { role: "assistant", text: "reply", source: "driven", provider: "claude", model: "claude-opus" },
  ]);
});

test("metadata pages reject inline payloads and duplicate identities", () => {
  const item = record("io-user", "user_message", { prompt: "hello" });
  assert.throws(() => verifyModelIoMetadata([{ ...item.entry, payload_base64: item.payload.toString("base64") }]), /DENIED_MODEL_IO_INLINE_PAYLOAD/);
  assert.throws(() => verifyModelIoMetadata([item.entry, item.entry]), /DENIED_MODEL_IO_HISTORY_DUPLICATE/);
});

test("metadata page envelopes and every row are bound to the exact session/run", () => {
  const item = record("io-user", "user_message", { prompt: "hello" });
  const page = { status: "OK", agent_run_id: "run-1", entries: [item.entry], after_id: null, next_after_id: "io-user" };
  assert.equal(verifyModelIoPage(page, "session-1", "run-1").entries[0].id, "io-user");
  assert.throws(() => verifyModelIoPage({ ...page, agent_run_id: "run-other" }, "session-1", "run-1"), /DENIED_MODEL_IO_HISTORY_ENVELOPE/);
  assert.throws(() => verifyModelIoPage({ ...page, entries: [{ ...item.entry, session_id: "session-other" }] }, "session-1", "run-1"), /DENIED_MODEL_IO_REPLAY_MISMATCH/);
  assert.throws(() => verifyModelIoPage({ ...page, next_after_id: "io-other" }, "session-1", "run-1"), /DENIED_MODEL_IO_HISTORY_CURSOR/);
  assert.throws(() => verifyModelIoMetadata([{ ...item.entry, session_id: undefined }]), /DENIED_MODEL_IO_HISTORY_INVALID/);
});

test("missing and reordered chunks fail closed", () => {
  const item = record("io-large", "user_message", { prompt: "x".repeat(CHUNK_BYTES) });
  const entry = verifyModelIoMetadata([item.entry])[0];
  const first = verifyModelIoChunk(entry, "run-1", 0, chunkResponse(entry, item.payload, 0));
  assert.throws(() => assembleModelIoEntry(entry, [first]), /DENIED_MODEL_IO_CHUNK_COUNT/);
  assert.throws(() => verifyModelIoChunk(entry, "run-1", 0, chunkResponse(entry, item.payload, 1)), /DENIED_MODEL_IO_CHUNK_ORDER/);
});

test("count, chunk bytes, and whole-payload hash mismatches fail before JSON use", () => {
  const item = record("io-user", "user_message", { prompt: "hello" });
  const entry = verifyModelIoMetadata([item.entry])[0];
  assert.throws(() => verifyModelIoChunk(entry, "run-1", 0, chunkResponse(entry, item.payload, 0, { count: 2 })), /DENIED_MODEL_IO_CHUNK_COUNT/);
  assert.throws(() => verifyModelIoChunk(entry, "run-1", 0, chunkResponse(entry, item.payload, 0, { data_b64: item.payload.subarray(1).toString("base64") })), /DENIED_MODEL_IO_CHUNK_SIZE/);
  const corrupt = Buffer.from(item.payload);
  corrupt[0] ^= 1;
  const chunk = verifyModelIoChunk(entry, "run-1", 0, chunkResponse(entry, corrupt, 0));
  assert.throws(() => assembleModelIoEntry(entry, [chunk]), /DENIED_MODEL_IO_HISTORY_INTEGRITY/);
});

test("exact chunk response shape rejects injected envelope or frame fields", () => {
  const item = record("io-user", "user_message", { prompt: "hello" });
  const entry = verifyModelIoMetadata([item.entry])[0];
  assert.throws(() => verifyModelIoChunk(entry, "run-1", 0, { ...chunkResponse(entry, item.payload, 0), extra: true }), /DENIED_MODEL_IO_CHUNK_FORMAT/);
  assert.throws(() => verifyModelIoChunk(entry, "run-1", 0, chunkResponse(entry, item.payload, 0, { extra: true })), /DENIED_MODEL_IO_CHUNK_FORMAT/);
});

test("last-good legacy history remains visible and stale after failure", () => {
  const store = new ConversationHistoryStore();
  store.updateLegacy({ status: "OK", sessions: [{ session_id: "s", controller: "driven", latest_run_id: "r", title: "Saved", latest_run_state: "idle" }] });
  store.markStale(new Error("transport down"));
  const snapshot = store.snapshot();
  assert.equal(snapshot.entries[0].title, "Saved");
  assert.equal(snapshot.stale, true);
  assert.equal(snapshot.modelIoAuthority, "unavailable");
});
