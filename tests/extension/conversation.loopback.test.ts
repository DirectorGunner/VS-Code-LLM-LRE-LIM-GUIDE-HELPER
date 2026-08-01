import assert from "node:assert/strict";
import { test } from "node:test";

import { ConversationController } from "../../extension/src/conversationController";
import type { ThreadRating } from "../../extension/src/webviewProtocol";
import { Backend, chat, EnsureSpy, guardedController, historySession, MemoryMemento, prompts, pruneReceipt } from "./conversationControllerHelpers";

test("rating from a cold history browse ensures the engine, then routes the rating over loopback", async () => {
  const backend = new Backend();
  const ratedRow = (rating: ThreadRating | null) => ({
    session_id: "history-1", controller: "driven", latest_run_id: "history-1-run", latest_run_state: "idle", resumable: false,
    thread_rating: rating, rating_updated_at: rating ? "2026-07-20T12:00:00+00:00" : null,
    runs: [{ id: "history-1-run", engine: "local_llm", terminal: false, turn_state: "idle", profile: { model: "qwen", permission_mode: "plan", auth_mode: "none" } }],
  });
  backend.listResponses.set("driven", { status: "OK", sessions: [ratedRow(null)] });
  const ensure = new EnsureSpy();
  const controller = guardedController(backend, ensure);
  await controller.initialize();
  await controller.handle({ type: "conversationSelect", sessionId: "history-1", agentRunId: "history-1-run" });
  assert.equal(ensure.calls, 0, "attaching a cold browsed conversation must not spawn the engine");

  backend.ratingResponse = { status: "OK", session_id: "history-1", rating: "excellent", rating_updated_at: "resp" };
  backend.listResponse = { status: "OK", sessions: [ratedRow("excellent")] };
  await controller.handle({ type: "threadRating", rating: "excellent" });
  assert.equal(ensure.calls, 1, "the rating mutation ensures the engine before touching loopback");
  assert.deepEqual(backend.ratingRequests, [{ sessionId: "history-1", rating: "excellent" }], "rating routes over loopback after ensure");
  assert.equal(controller.snapshot().conversation?.threadRating, "excellent");
  controller.dispose();
});

test("prune from a cold history browse ensures the engine before its loopback close/prune", async () => {
  const backend = new Backend();
  // Populate the history store from the driven list during initialize (matches the historical-prune tests).
  backend.listResponse = { status: "OK", sessions: [historySession("history-1", "Prunable title", "terminal")] };
  const ensure = new EnsureSpy();
  const controller = new ConversationController(
    new MemoryMemento(), backend.factory, prompts({ confirmPrune: async () => true }), undefined, undefined, ensure.ensure,
  );
  await controller.initialize();
  assert.equal(ensure.calls, 0, "browsing/listing history never spawns the engine");
  backend.pruneResponse = pruneReceipt("history-1");
  backend.listResponse = { status: "OK", sessions: [] };
  await controller.handle({ type: "pruneConversation", sessionId: "history-1" });
  assert.equal(ensure.calls, 1, "prune ensures the engine after confirmation, before the loopback mutation");
  assert.deepEqual(backend.pruneRequests, ["history-1"]);
  controller.dispose();
});

test("a failed ensure surfaces DAEMON_UNREACHABLE and blocks start; loopback is never touched", async () => {
  const backend = new Backend();
  const ensure = new EnsureSpy();
  ensure.result = { ok: false, code: "DAEMON_UNREACHABLE", message: "The on-demand engine is unreachable." };
  const controller = guardedController(backend, ensure);
  await controller.initialize();
  assert.equal(controller.snapshot().banner, undefined, "the unreachable banner appears only after a failed ensure, not at idle");
  await controller.handle({ type: "userPrompt", prompt: "blocked", requestToken: "p-block" });
  assert.equal(ensure.calls, 1);
  assert.equal(backend.starts.length, 0, "a failed ensure blocks the start before any loopback call");
  assert.equal(controller.snapshot().banner?.code, "DAEMON_UNREACHABLE");
  assert.equal(controller.snapshot().pendingPrompt, false);
  assert.equal(controller.snapshot().settledPromptToken, "p-block", "the composer is re-enabled so the send is retryable");
  controller.dispose();
});

test("a failed ensure surfaces DAEMON_SPAWN_FAILED verbatim (interpreter-path message preserved)", async () => {
  const backend = new Backend();
  const ensure = new EnsureSpy();
  ensure.result = { ok: false, code: "DAEMON_SPAWN_FAILED", message: "spawn python ENOENT (interpreter D:/venv/python.exe)" };
  const controller = guardedController(backend, ensure);
  await controller.initialize();
  await controller.handle({ type: "userPrompt", prompt: "spawn fails" });
  assert.equal(backend.starts.length, 0);
  assert.equal(controller.snapshot().banner?.code, "DAEMON_SPAWN_FAILED");
  assert.match(controller.snapshot().banner?.message ?? "", /interpreter D:\/venv\/python\.exe/);
  controller.dispose();
});

test("an ensure that throws is contained as DAEMON_UNREACHABLE and blocks the mutation", async () => {
  const backend = new Backend();
  const ensure = new EnsureSpy();
  ensure.error = new Error("ensure pipe blew up");
  const controller = guardedController(backend, ensure);
  await controller.initialize();
  await controller.handle({ type: "userPrompt", prompt: "throws" });
  assert.equal(backend.starts.length, 0);
  assert.equal(controller.snapshot().banner?.code, "DAEMON_UNREACHABLE");
  assert.match(controller.snapshot().banner?.message ?? "", /ensure pipe blew up/);
  controller.dispose();
});

test("steer, interrupt, and approval resolution each ensure the engine before their loopback op", async () => {
  const backend = new Backend();
  const ensure = new EnsureSpy();
  const controller = guardedController(backend, ensure);
  await controller.initialize();
  await controller.handle({ type: "userPrompt", prompt: "write" }); // ensure #1
  backend.emit([
    chat(1, "user", "write"),
    { sequence_no: 2, event_kind: "approval", marker: "open", correlation_id: "corr-1", summary: "needs approval" },
  ], "running");
  await controller.handle({ type: "steer", instruction: "adjust" }); // ensure #2
  await controller.handle({ type: "approve", correlationId: "corr-1" }); // ensure #3
  await controller.handle({ type: "interrupt" }); // ensure #4
  assert.equal(ensure.calls, 4, "steer/approve/interrupt are turn-starting mutations that ensure the engine");
  assert.deepEqual(backend.approvals.map(([id]) => id), ["corr-1"]);
  assert.deepEqual(backend.interrupts, ["run-1"]);
  controller.dispose();
});
