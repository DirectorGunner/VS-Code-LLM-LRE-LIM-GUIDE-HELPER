/** SessionClient exact-route wire-shape tests: injected RequestFn, no sockets (see sessionClientHelpers.ts). */

import assert from "node:assert/strict";
import { test } from "node:test";
import * as crypto from "node:crypto";

import { DaemonUnreachable } from "../../extension/src/protocol";
import { SessionClient } from "../../extension/src/sessionClient";
import { startOk, startRequest } from "./sessionClientHelpers";

test("start and turn preserve direct provider identity and negotiated attachment/context envelopes", async () => {
  const calls: Array<{ op: string; args: Record<string, unknown> }> = [];
  const client = new SessionClient((op, args) => {
    calls.push({ op, args });
    if (op === "session/start") return Promise.resolve(startOk());
    if (op === "session/events") return Promise.resolve({ status: "OK", events: [], cursor: 0, terminal: true });
    return Promise.resolve({ status: "OK" });
  });
  const image = {
    id: "img-1",
    kind: "image" as const,
    artifact_ref: "sha256/aa",
    sha256: "a".repeat(64),
    bytes: 3,
    media_type: "image/png" as const,
  };
  const context = { id: "ctx-1", kind: "file" as const, source_path: "README.md" };
  const continuation = { session_id: "session-previous", agent_run_id: "run-previous" };
  await client.start({ ...startRequest(), provider_target_id: "ollama", title: "A title", attachments: [image], context_refs: [context], continuation });
  await client.turn("next", { attachments: [image], context_refs: [context] });
  assert.deepEqual(calls.find(({ op }) => op === "session/start")?.args, {
    ...startRequest(),
    provider_target_id: "ollama",
    title: "A title",
    attachments: [image],
    context_refs: [context],
    continuation,
  });
  assert.deepEqual(calls.find(({ op }) => op === "session/turn")?.args, {
    agent_run_id: "run1",
    prompt: "next",
    attachments: [image],
    context_refs: [context],
  });
  client.dispose();
});

test("approval confirmation and explicit answers are approve-only while legacy calls remain unchanged", async () => {
  const calls: Array<{ op: string; args: Record<string, unknown> }> = [];
  const client = new SessionClient((op, args) => {
    calls.push({ op, args });
    return Promise.resolve({ status: "OK" });
  });
  await client.approve("c1", "approve", "s1");
  await client.approve("c2", "approve", "s1", {
    expected_revision: 2,
    snapshot_set_sha256: "b".repeat(64),
    metadata_confirmed: true,
  });
  await client.approve("c3", "deny", "s1", {
    expected_revision: 3,
    snapshot_set_sha256: "c".repeat(64),
    metadata_confirmed: true,
  });
  await client.approve("c4", "approve", "s1", undefined, { reason: "exact answer" });
  await client.approve("c5", "deny", "s1", undefined, { reason: "must not cross the wire" });
  await client.approve("c6", "approve", "s1", undefined, undefined, "revision-1");
  await client.approve("c7", "deny", "s1", undefined, undefined, "must-not-cross");
  assert.deepEqual(calls.map(({ args }) => args), [
    { correlation_id: "c1", session_id: "s1", decision: "approve" },
    { correlation_id: "c2", session_id: "s1", decision: "approve", expected_revision: 2, snapshot_set_sha256: "b".repeat(64), metadata_confirmed: true },
    { correlation_id: "c3", session_id: "s1", decision: "deny" },
    { correlation_id: "c4", session_id: "s1", decision: "approve", answers: { reason: "exact answer" } },
    { correlation_id: "c5", session_id: "s1", decision: "deny" },
    { correlation_id: "c6", session_id: "s1", decision: "approve", source_revision_id: "revision-1" },
    { correlation_id: "c7", session_id: "s1", decision: "deny" },
  ]);
});

test("model-I/O, Audit Output, and workflow helpers keep authoritative ids on exact routes", async () => {
  const calls: Array<{ op: string; args: Record<string, unknown> }> = [];
  const client = new SessionClient((op, args) => {
    calls.push({ op, args });
    if (op === "session/events") return Promise.resolve({ status: "OK", events: [], cursor: 0, terminal: true });
    return Promise.resolve({ status: "OK" });
  });
  client.resume("run-1", "session-1");
  await client.modelIo("run-1", "model-io-1", 25);
  await client.modelIoChunk("run-1", "model-io-1", 2);
  await client.auditMode(true);
  await client.revise({ revises_model_io_id: "model-io-1", edited_payload: { path: "safe.txt" }, reason: "reviewed", correlation_id: "approval-1" });
  await client.workflowList({ include_external: true, agent_run_id: "attacker-run" });
  await client.workflowControl("workflow-1", "stop", { expected_state: "running", agent_run_id: "attacker-run" });
  await client.workflowRevise("workflow-1", "steps: []", "reviewed", "save");
  await client.workflowDiscover({ root: "D:\\explicit-transcripts", agent_run_id: "attacker-run", session_id: "attacker-session" });
  assert.deepEqual(calls.filter(({ op }) => op !== "session/events"), [
    { op: "session/model-io", args: { agent_run_id: "run-1", after_id: "model-io-1", limit: 25 } },
    { op: "session/model-io", args: { agent_run_id: "run-1", model_io_id: "model-io-1", index: 2 } },
    { op: "session/audit-mode", args: { agent_run_id: "run-1", enabled: true } },
    { op: "session/revise", args: { agent_run_id: "run-1", revises_model_io_id: "model-io-1", edited_payload: { path: "safe.txt" }, reason: "reviewed", correlation_id: "approval-1" } },
    { op: "workflow/list", args: { agent_run_id: "run-1", include_external: true } },
    { op: "workflow/control", args: { agent_run_id: "run-1", workflow_id: "workflow-1", action: "stop", expected_state: "running" } },
    { op: "workflow/revise", args: { agent_run_id: "run-1", workflow_id: "workflow-1", source: "steps: []", reason: "reviewed", revision_route: "save", expected_source_revision_id: null } },
    { op: "workflow/discover", args: { root: "D:\\explicit-transcripts", agent_run_id: "run-1", session_id: "session-1" } },
  ]);
  client.dispose();
});

test("Audit reasons and Workflow source are rejected by UTF-8 byte size without truncation or transport", async () => {
  const calls: string[] = [];
  const client = new SessionClient(async (op) => {
    calls.push(op);
    if (op === "session/events") return { status: "OK", agent_run_id: "run-1", events: [], cursor: 0, terminal: true };
    return { status: "OK" };
  });
  client.resume("run-1", "session-1");
  assert.equal((await client.revise({ revises_model_io_id: "original-1", edited_payload: {}, reason: "é".repeat(2_049) })).code, "DENIED_REVISION_REASON");
  assert.equal((await client.workflowRevise("workflow-1", "x".repeat(4 * 1024 * 1024 + 1), "Reviewed", "save")).code, "DENIED_WORKFLOW_SOURCE_TOO_LARGE");
  assert.deepEqual(calls.filter((op) => op === "session/revise" || op === "workflow/revise"), []);
  client.dispose();
});

test("large Audit Output revisions use ordered 192 KiB chunks and retry only the identical unacknowledged frame", async () => {
  const frames: Array<Record<string, unknown>> = [];
  let loseAck = true;
  const client = new SessionClient(async (op, args) => {
    if (op === "session/events") return { status: "OK", events: [], cursor: 0, terminal: true };
    assert.equal(op, "session/revise");
    frames.push(structuredClone(args));
    if (args.index === 1 && loseAck) {
      loseAck = false;
      throw new DaemonUnreachable("lost chunk ACK");
    }
    const complete = (args.index as number) + 1 === args.count;
    return {
      status: "OK", transfer_id: args.transfer_id, next_index: (args.index as number) + 1, complete,
      ...(complete ? { revision_id: "revision-large", payload_sha256: args.payload_sha256, payload_bytes: args.payload_bytes, delivery_state: "recorded" } : {}),
    };
  });
  client.resume("run-1", "session-1");
  const response = await client.revise({
    revises_model_io_id: "original-1", edited_payload: { z: "x".repeat(1_100_000), a: true }, reason: "Reviewed", correlation_id: "approval-1",
  });
  assert.equal(response.revision_id, "revision-large");
  assert.deepEqual(frames.map((frame) => frame.index), [0, 1, 1, 2, 3, 4, 5]);
  assert.deepEqual(frames[1], frames[2], "a transport failure retries the exact prior frame");
  const unique = frames.filter((_, index) => index !== 2);
  const metadata = unique.map(({ agent_run_id, revises_model_io_id, reason, transfer_id, count, payload_bytes, payload_sha256, correlation_id }) => ({ agent_run_id, revises_model_io_id, reason, transfer_id, count, payload_bytes, payload_sha256, correlation_id }));
  assert.ok(metadata.every((item) => assert.deepEqual(item, metadata[0]) === undefined));
  const payload = Buffer.concat(unique.map((frame) => Buffer.from(frame.data_b64 as string, "base64")));
  assert.equal(payload.byteLength, metadata[0].payload_bytes);
  assert.equal(crypto.createHash("sha256").update(payload).digest("hex"), metadata[0].payload_sha256);
  assert.match(payload.toString("utf-8", 0, 32), /^\{"a":true,"z":"x+/);
  assert.ok(unique.every((frame) => Buffer.from(frame.data_b64 as string, "base64").byteLength <= 192 * 1024));
  assert.ok(unique.every((frame) => !("edited_payload" in frame)));
  client.dispose();
});

test("large revision upload propagates corrupt, hash, and order denials without advancing", async () => {
  for (const code of ["DENIED_MODEL_IO_CHUNK_FORMAT", "DENIED_MODEL_IO_PAYLOAD_HASH", "DENIED_MODEL_IO_CHUNK_ORDER"]) {
    const frames: Array<Record<string, unknown>> = [];
    const client = new SessionClient(async (op, args) => {
      if (op === "session/events") return { status: "OK", events: [], cursor: 0, terminal: true };
      frames.push(args);
      return { status: "DENIED", code };
    });
    client.resume("run-1", "session-1");
    const response = await client.revise({ revises_model_io_id: "original-1", edited_payload: { value: "x".repeat(1_100_000) }, reason: "Reviewed" });
    assert.equal(response.code, code);
    assert.deepEqual(frames.map((frame) => frame.index), [0]);
    client.dispose();
  }
});

test("large revision upload fails closed on a mismatched ACK", async () => {
  let frames = 0;
  const client = new SessionClient(async (op, args) => {
    if (op === "session/events") return { status: "OK", events: [], cursor: 0, terminal: true };
    frames += 1;
    return { status: "OK", transfer_id: args.transfer_id, next_index: 0, complete: false };
  });
  client.resume("run-1", "session-1");
  const response = await client.revise({ revises_model_io_id: "original-1", edited_payload: { value: "x".repeat(1_100_000) }, reason: "Reviewed" });
  assert.equal(response.code, "DENIED_MODEL_IO_ACK_MISMATCH");
  assert.equal(frames, 1);
  client.dispose();
});

test("events delta cursor and old-daemon list metadata stay additive", async () => {
  const calls: Array<{ op: string; args: Record<string, unknown> }> = [];
  const client = new SessionClient((op, args) => {
    calls.push({ op, args });
    if (op === "session/list") {
      return Promise.resolve({ status: "OK", sessions: [{ session_id: "legacy" }] });
    }
    return Promise.resolve({ status: "OK", events: [], deltas: [], delta_cursor: 7, delta_dropped: false });
  });
  const listed = await client.list();
  const events = await client.eventsOnce("run-1", 2, 10, 6);
  assert.deepEqual(listed.sessions, [{ session_id: "legacy", title: null, snippet: null }]);
  assert.equal(events.delta_cursor, 7);
  assert.deepEqual(calls.find(({ op }) => op === "session/events")?.args, {
    agent_run_id: "run-1",
    since: 2,
    wait: 0,
    limit: 10,
    delta_since: 6,
  });
});

test("rating sends the exact session-bound set and clear shapes without run fields", async () => {
  const calls: Array<{ op: string; args: Record<string, unknown>; timeout?: number }> = [];
  const client = new SessionClient((op, args, timeout) => {
    calls.push({ op, args, timeout });
    return Promise.resolve({ status: "OK", session_id: args.session_id, rating: args.rating, rating_updated_at: args.rating ? "2026-07-20T12:00:00+00:00" : null });
  });
  await client.rating("as_exact_thread", "excellent");
  await client.rating("as_exact_thread", null);
  assert.deepEqual(calls.map(({ op, args }) => ({ op, args })), [
    { op: "session/rating", args: { session_id: "as_exact_thread", rating: "excellent" } },
    { op: "session/rating", args: { session_id: "as_exact_thread", rating: null } },
  ]);
  assert.ok(calls.every(({ timeout }) => timeout === 10_000));
  client.dispose();
});

test("prune sends only the exact session identity and accepts a complete matching commit receipt", async () => {
  const calls: Array<{ op: string; args: Record<string, unknown>; timeout?: number }> = [];
  const deleted = {
    eval_scores: 1, trace_events: 2, model_io_entries: 3, agent_events: 4, agent_runs: 1,
    user_instructions: 0, goals: 1, approval_requests: 2, agent_sessions: 1,
  };
  const client = new SessionClient((op, args, timeout) => {
    calls.push({ op, args, timeout });
    return Promise.resolve({ status: "OK", session_id: args.session_id, deleted });
  });
  const result = await client.prune("as_exact_thread");
  assert.deepEqual(calls, [{ op: "session/prune", args: { session_id: "as_exact_thread" }, timeout: 10_000 }]);
  assert.deepEqual(result, { status: "OK", session_id: "as_exact_thread", deleted });
  client.dispose();
});

test("prune fails closed on incomplete, mismatched, or impossible commit receipts", async () => {
  const complete = {
    eval_scores: 0, trace_events: 0, model_io_entries: 0, agent_events: 0, agent_runs: 0,
    user_instructions: 0, goals: 0, approval_requests: 0, agent_sessions: 1,
  };
  const responses = [
    { status: "OK", session_id: "other", deleted: complete },
    { status: "OK", session_id: "as_exact_thread", deleted: { ...complete, goals: undefined } },
    { status: "OK", session_id: "as_exact_thread", deleted: { ...complete, agent_sessions: 0 } },
    { status: "OK", session_id: "as_exact_thread", deleted: { ...complete, unrelated_rows: 0 } },
  ];
  const client = new SessionClient(() => Promise.resolve(responses.shift()!));
  for (let index = 0; index < 4; index += 1) {
    const result = await client.prune("as_exact_thread");
    assert.equal(result.status, "DENIED");
    assert.equal(result.code, "DENIED_SESSION_PRUNE_RESPONSE_INVALID");
  }
  client.dispose();
});
