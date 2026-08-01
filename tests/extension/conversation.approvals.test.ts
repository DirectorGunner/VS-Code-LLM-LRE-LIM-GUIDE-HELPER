import assert from "node:assert/strict";
import { test } from "node:test";

import { ConversationController } from "../../extension/src/conversationController";
import { canonicalSnapshotSetSha256, NegotiatedDiff } from "../../extension/src/diffModel";
import { Backend, chat, localCapability, MemoryMemento, prompts } from "./conversationControllerHelpers";

/** Build a wire approval body with its matching canonical snapshot digest for the selected revision. */
function diffApprovalBody(revision: number, metadata = false): string {
  const sha256 = "a".repeat(64);
  const side = { artifactRef: `sha256:${sha256}`, sha256, bytes: 4, encoding: metadata ? null : ("utf-8" as const), mediaType: metadata ? "application/octet-stream" : null };
  const diff: NegotiatedDiff = {
    revision,
    expiresAt: "2026-07-12T12:00:00Z",
    snapshotSetSha256: "",
    fileChanges: [{
      changeId: "change-1", path: "src/app.ts", kind: "create", oldPath: null,
      previewMode: metadata ? "metadata" : "text", previewReason: metadata ? "binary" : null,
      before: null, proposed: side,
    }],
    metadataConfirmationRequired: metadata,
  };
  diff.snapshotSetSha256 = canonicalSnapshotSetSha256(diff);
  return JSON.stringify({
    approval_revision: revision,
    expires_at: diff.expiresAt,
    snapshot_set_sha256: diff.snapshotSetSha256,
    file_changes: [{
      change_id: "change-1", path: "src/app.ts", kind: "create", old_path: null,
      preview_mode: metadata ? "metadata" : "text", preview_reason: metadata ? "binary" : null, before: null,
      proposed: { artifact_ref: side.artifactRef, sha256, bytes: 4, encoding: side.encoding, media_type: side.mediaType },
    }],
  });
}

test("approval cards remain visible and pending until a durable resolved event arrives", async () => {
  const backend = new Backend();
  const controller = new ConversationController(new MemoryMemento(), backend.factory, prompts());
  await controller.initialize();
  await controller.handle({ type: "userPrompt", prompt: "write" });
  backend.emit([
    chat(1, "user", "write"),
    { sequence_no: 2, event_kind: "approval", marker: "open", correlation_id: "corr-1", summary: "write needs approval" },
  ], "running");
  await controller.handle({ type: "approve", correlationId: "corr-1" });
  const pending = controller.snapshot().approvals[0];
  assert.deepEqual(
    { run: pending.agentRunId, sequence: pending.sequenceNo, id: pending.correlationId, status: pending.status, pending: pending.pending },
    { run: "run-1", sequence: 2, id: "corr-1", status: "pending", pending: true },
  );
  const timelineKey = pending.timelineKey;
  backend.emit([
    { sequence_no: 3, event_kind: "approval", marker: "resolved", correlation_id: "corr-1", summary: "approved" },
  ], "running");
  const resolved = controller.snapshot().approvals[0];
  assert.equal(controller.snapshot().approvals.length, 1);
  assert.equal(resolved.timelineKey, timelineKey);
  assert.equal(resolved.status, "approved");
  assert.equal(resolved.pending, false);
});

test("free-text approval questions reach the view and exact validated answers reach the daemon", async () => {
  const backend = new Backend();
  const controller = new ConversationController(new MemoryMemento(), backend.factory, prompts());
  await controller.initialize();
  await controller.handle({ type: "userPrompt", prompt: "ask" });
  backend.emit([{
    sequence_no: 1,
    event_kind: "approval",
    marker: "open",
    correlation_id: "input-1",
    summary: "Answer required",
    body: JSON.stringify({
      questions: [{ id: "reason", header: "Decision", question: "Why continue?", options: [], ignored: "drop" }],
      ignored: "drop",
    }),
  }], "running");
  assert.deepEqual(controller.snapshot().approvals[0]?.questions, [
    { id: "reason", header: "Decision", question: "Why continue?", options: [] },
  ]);

  await controller.handle({ type: "approve", correlationId: "input-1", agentRunId: "run-1", answers: { reason: "  exact answer  " } });
  assert.deepEqual(backend.approvalRequests.at(-1), {
    correlationId: "input-1",
    decision: "approve",
    sessionId: "session-1",
    answers: { reason: "  exact answer  " },
  });
});

test("malformed explicit approval-answer maps are denied locally", async () => {
  const invalidAnswers: Array<[string, unknown]> = [
    ["empty object", {}],
    ["array", []],
    ["blank answer", { reason: "   " }],
    ["NUL", { reason: "contains\0nul" }],
    ["oversize", { reason: "x".repeat(64 * 1024 + 1) }],
    ["unpaired surrogate", { reason: "\ud800" }],
    ["non-string", { reason: 7 }],
  ];
  for (const [name, answers] of invalidAnswers) {
    const backend = new Backend();
    const controller = new ConversationController(new MemoryMemento(), backend.factory, prompts());
    await controller.initialize();
    await controller.handle({ type: "userPrompt", prompt: "ask" });
    await controller.handle({ type: "approve", correlationId: "input-1", answers } as never);
    assert.equal(backend.approvalRequests.length, 0, name);
    assert.equal(controller.snapshot().banner?.code, "DENIED_USER_INPUT_ANSWER_INVALID", name);
    controller.dispose();
  }
});

test("negotiated diffs track only the latest revision and Accept sends the exact confirmation tuple", async () => {
  const backend = new Backend();
  backend.capabilitiesResponse = { status: "OK", engines: [localCapability({
    features: { streaming: false, image_attachments: false, governed_context: false, diff_snapshots: true, writer_leasing: false },
  })] };
  const controller = new ConversationController(new MemoryMemento(), backend.factory, prompts());
  await controller.initialize();
  await controller.handle({ type: "userPrompt", prompt: "write" });
  backend.emit([chat(1, "user", "write"), {
    sequence_no: 2, event_kind: "approval", marker: "open", correlation_id: "corr-diff", body: diffApprovalBody(1),
  }], "running");
  const first = controller.snapshot().approvals[0];
  assert.equal(first.diff?.revision, 1);
  assert.equal(first.diff?.files[0].beforeSha256, null);
  assert.equal(first.diff?.files[0].proposedSha256, "a".repeat(64));
  const timelineKey = first.timelineKey;
  await controller.handle({ type: "approve", correlationId: "corr-diff", agentRunId: "run-1" });
  assert.equal(backend.approvalRequests.length, 0, "generic Approve cannot bypass negotiated diff confirmation");

  backend.emit([{
    sequence_no: 3, event_kind: "approval", marker: "open", correlation_id: "corr-diff", body: diffApprovalBody(2),
  }], "running");
  const refreshed = controller.snapshot().approvals[0];
  assert.equal(refreshed.timelineKey, timelineKey, "revision refresh mutates the inline card");
  assert.equal(refreshed.diff?.revision, 2);
  assert.equal((await controller.resolveDiff("run-1", "corr-diff", "approve", false)), true);
  assert.deepEqual(backend.approvalRequests.at(-1), {
    correlationId: "corr-diff",
    decision: "approve",
    sessionId: "session-1",
    confirmation: {
      expected_revision: 2,
      snapshot_set_sha256: refreshed.diff?.snapshotSetSha256,
      metadata_confirmed: false,
    },
  });
});

test("metadata diff acceptance requires host confirmation while Reject carries no tuple", async () => {
  const backend = new Backend();
  backend.capabilitiesResponse = { status: "OK", engines: [localCapability({
    features: { streaming: false, image_attachments: false, governed_context: false, diff_snapshots: true, writer_leasing: false },
  })] };
  const controller = new ConversationController(new MemoryMemento(), backend.factory, prompts());
  await controller.initialize();
  await controller.handle({ type: "userPrompt", prompt: "binary" });
  backend.emit([{
    sequence_no: 1, event_kind: "approval", marker: "open", correlation_id: "meta", body: diffApprovalBody(1, true),
  }], "running");
  assert.equal(await controller.resolveDiff("run-1", "meta", "approve", false), false);
  assert.equal(backend.approvalRequests.length, 0);
  assert.equal(await controller.resolveDiff("run-1", "meta", "approve", true), true);
  assert.equal(backend.approvalRequests.at(-1)?.confirmation?.metadata_confirmed, true);

  backend.emit([{
    sequence_no: 2, event_kind: "approval", marker: "open", correlation_id: "reject", body: diffApprovalBody(1),
  }], "running");
  assert.equal(await controller.resolveDiff("run-1", "reject", "deny"), true);
  assert.equal(backend.approvalRequests.at(-1)?.decision, "deny");
  assert.equal(backend.approvalRequests.at(-1)?.confirmation, undefined);
});

test("malformed negotiated approval metadata is rendered fail-closed", async () => {
  const backend = new Backend();
  backend.capabilitiesResponse = { status: "OK", engines: [localCapability({
    features: { streaming: false, image_attachments: false, governed_context: false, diff_snapshots: true, writer_leasing: false },
  })] };
  const controller = new ConversationController(new MemoryMemento(), backend.factory, prompts());
  await controller.initialize();
  await controller.handle({ type: "userPrompt", prompt: "bad diff" });
  backend.emit([{
    sequence_no: 1, event_kind: "approval", marker: "open", correlation_id: "bad", body: JSON.stringify({ approval_revision: 1, snapshot_set_sha256: "bad", file_changes: [] }),
  }], "running");
  assert.equal(controller.snapshot().approvals[0]?.diffError?.code, "DENIED_APPROVAL_BODY_INVALID");
  await controller.handle({ type: "approve", correlationId: "bad", agentRunId: "run-1" });
  assert.equal(backend.approvalRequests.length, 0);
});
