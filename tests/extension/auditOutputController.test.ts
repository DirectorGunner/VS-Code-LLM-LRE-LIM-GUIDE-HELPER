import assert from "node:assert/strict";
import test from "node:test";

import { AuditOutputController } from "../../extension/src/auditOutputController";
import type { ModelIoWireEntry, VerifiedModelIoEntry } from "../../extension/src/conversationHistory";

function entry(overrides: Partial<VerifiedModelIoEntry> = {}): VerifiedModelIoEntry {
  return {
    id: "original-1", created_at: "2026-07-18T00:00:00Z", session_id: "session-a", agent_run_id: "run-a", direction: "inbound", boundary_kind: "callback_input",
    payload_format: "sdk-json-v1", payload: new Uint8Array(), payload_sha256: "a".repeat(64), payload_bytes: 2,
    delivery_state: "committed", json: { tool: "read", path: "<script>boom()</script>" }, ...overrides,
  };
}

function metadata(value: VerifiedModelIoEntry): ModelIoWireEntry {
  const { payload: _payload, json: _json, ...result } = value;
  return result;
}

test("Audit Output retains metadata only until exact originals and revisions are selected", () => {
  const controller = new AuditOutputController();
  controller.configure(true);
  const original = entry();
  const revision = entry({
    id: "revision-1", direction: "internal", boundary_kind: "revision", payload_format: "revision-json-v1",
    delivery_state: "recorded", payload_sha256: "b".repeat(64),
    json: { revises_model_io_id: "original-1", edited_payload: { tool: "read", path: "safe.txt" }, reason: "Correct path" },
  });
  controller.ingestMetadata([metadata(original), metadata(revision)]);
  assert.equal(controller.snapshot("session-1").items[0].loaded, false);
  assert.equal(controller.snapshot("session-1").items[0].payload, undefined);
  assert.equal(controller.select({ ...original, agent_run_id: "run-other" }), false);
  assert.equal(controller.select(original), true);
  assert.equal(controller.select(revision), true);
  assert.equal(controller.setEnabled("session-1", true), true);
  const snapshot = controller.snapshot("session-1");
  assert.equal(snapshot.enabled, true);
  assert.equal(snapshot.items[0].origin, "provider-original");
  assert.match(snapshot.items[0].payload ?? "", /<script>/);
  assert.equal(snapshot.items[0].revisions[0].reason, "Correct path");
  assert.match(snapshot.items[0].revisions[0].payload ?? "", /safe\.txt/);
  assert.equal(snapshot.revisionItems[0].loaded, true);
  assert.equal(controller.selectedRevisionFor("original-1"), "revision-1");
  controller.ingestMetadata([metadata(original), metadata({ ...revision, payload_sha256: "c".repeat(64) })]);
  assert.equal(controller.selectedRevisionFor("original-1"), undefined, "changed metadata invalidates the exact selected revision proof");
});

test("Audit Output denies absent routes and requires a selected exact original before revision", async () => {
  const controller = new AuditOutputController();
  assert.equal((await controller.revise({}, "missing", {}, "reason")).code, "DENIED_AUDIT_OUTPUT_UNAVAILABLE");
  controller.configure(true);
  const original = entry();
  controller.ingestMetadata([metadata(original)]);
  assert.equal((await controller.revise({ revise: async () => ({ status: "OK" }) }, "original-1", {}, "Reviewed")).code, "DENIED_MODEL_IO_NOT_FOUND");
  controller.select(original);
  const calls: unknown[] = [];
  const response = await controller.revise({ revise: async (args) => { calls.push(args); return { status: "OK", revision_id: "revision-1" }; } }, "original-1", { safe: true }, "Reviewed");
  assert.equal(response.status, "OK");
  assert.deepEqual(calls, [{ revises_model_io_id: "original-1", edited_payload: { safe: true }, reason: "Reviewed" }]);
  assert.equal(controller.selectedRevisionFor("original-1"), undefined, "an ACK is metadata only until the exact revision payload is selected");
  const oversized = await controller.revise({ revise: async () => { throw new Error("must not send"); } }, "original-1", {}, "é".repeat(2_049));
  assert.equal(oversized.code, "DENIED_REVISION_REASON");
  assert.equal((await controller.revise({ revise: async () => ({ status: "OK" }) }, "unknown", {}, "Reviewed")).code, "DENIED_MODEL_IO_NOT_FOUND");
});

test("Audit Output mode and pending gates remain isolated by conversation identity", () => {
  const controller = new AuditOutputController();
  controller.configure(true);
  const original = entry();
  controller.ingestMetadata([metadata(original)]);
  assert.equal(controller.setEnabled("session-a", true), true);
  const approval = {
    timelineKey: "run-a:1", agentRunId: "run-a", sequenceNo: 1, correlationId: "approval-a", summary: "review read",
    status: "pending" as const, displayOnly: false, pending: false,
    audit: { enabled: true as const, tool: "read", callId: "call-a", originalModelIoId: "original-1" },
  };
  assert.deepEqual(controller.snapshot("session-a", [approval]).pendingGates, [{
    correlationId: "approval-a", agentRunId: "run-a", summary: "review read", originalId: "original-1", payloadLoaded: false,
  }]);
  controller.select(original);
  assert.equal(controller.snapshot("session-a", [approval]).pendingGates[0].payloadLoaded, true);
  assert.equal(controller.snapshot("session-b", [approval]).enabled, false);
  assert.deepEqual(controller.snapshot("session-b", [approval]).pendingGates, []);
});

test("Audit Output fails a missing or non-callback original closed without hiding Reject", () => {
  const controller = new AuditOutputController();
  controller.configure(true);
  controller.ingestMetadata([metadata(entry({ id: "assistant-1", boundary_kind: "sdk_message" }))]);
  controller.setEnabled("session-a", true);
  const approval = {
    timelineKey: "run-a:1", agentRunId: "run-a", sequenceNo: 1, correlationId: "approval-a", summary: "review tool",
    status: "pending" as const, displayOnly: false, pending: false,
    audit: { enabled: true as const, tool: "read", callId: "call-a", originalModelIoId: "assistant-1" },
  };
  const [gate] = controller.snapshot("session-a", [approval]).pendingGates;
  assert.equal(gate.originalId, undefined);
  assert.match(gate.unavailableReason ?? "", /approval remains blocked/);
});
