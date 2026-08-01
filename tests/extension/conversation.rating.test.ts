import assert from "node:assert/strict";
import { test } from "node:test";

import { ConversationController, PersistedRun, RUN_CURSORS_KEY } from "../../extension/src/conversationController";
import type { ThreadRating } from "../../extension/src/webviewProtocol";
import { Backend, chat, historySession, MemoryMemento, prompts, pruneReceipt } from "./conversationControllerHelpers";

test("thread rating renders only refreshed daemon truth and preserves it across denial and transport failure", async () => {
  const backend = new Backend();
  const controller = new ConversationController(new MemoryMemento(), backend.factory, prompts());
  await controller.initialize();
  await controller.handle({ type: "userPrompt", prompt: "rate this thread" });
  const ratedRow = (threadRating: ThreadRating | null, ratingUpdatedAt: string | null) => ({
    session_id: "session-1", controller: "driven", latest_run_id: "run-1", latest_run_state: "running", resumable: false,
    thread_rating: threadRating, rating_updated_at: ratingUpdatedAt,
    runs: [{ id: "run-1", engine: "local_llm", terminal: false, turn_state: "running", profile: { model: "qwen", permission_mode: "plan", auth_mode: "none" } }],
  });

  backend.ratingResponse = { status: "OK", session_id: "session-1", rating: "excellent", rating_updated_at: "response-must-not-drive-ui" };
  backend.listResponse = { status: "OK", sessions: [ratedRow("acceptable", "2026-07-20T12:00:00+00:00")] };
  await controller.handle({ type: "threadRating", rating: "excellent" });
  assert.deepEqual(backend.ratingRequests, [{ sessionId: "session-1", rating: "excellent" }]);
  assert.equal(controller.snapshot().conversation?.threadRating, "acceptable", "the refreshed list outranks the mutation response");
  assert.equal(controller.snapshot().conversation?.ratingUpdatedAt, "2026-07-20T12:00:00+00:00");
  assert.equal(controller.snapshot().history.entries[0]?.threadRating, "acceptable");

  backend.ratingResponse = { status: "DENIED", code: "DENIED_SESSION_RATING_INVALID", message: "Rating denied" };
  backend.listResponse = { status: "OK", sessions: [ratedRow("poor", "2026-07-20T13:00:00+00:00")] };
  await controller.handle({ type: "threadRating", rating: "poor" });
  assert.equal(controller.snapshot().conversation?.threadRating, "acceptable");
  assert.equal(controller.snapshot().history.entries[0]?.threadRating, "acceptable");
  assert.equal(controller.snapshot().banner?.code, "DENIED_SESSION_RATING_INVALID");

  backend.ratingResponse = new Error("rating pipe unavailable");
  await controller.handle({ type: "threadRating", rating: null });
  assert.equal(controller.snapshot().conversation?.threadRating, "acceptable");
  assert.equal(controller.snapshot().banner?.code, "DAEMON_UNREACHABLE");

  backend.ratingResponse = { status: "OK" };
  backend.listResponse = { status: "OK", sessions: [ratedRow(null, null)] };
  await controller.handle({ type: "threadRating", rating: null });
  assert.equal(controller.snapshot().conversation?.threadRating, undefined);
  assert.equal(controller.snapshot().conversation?.ratingUpdatedAt, undefined);
  assert.equal(controller.snapshot().history.entries[0]?.threadRating, undefined);
  assert.equal(controller.snapshot().banner, undefined);
  controller.dispose();
});

test("thread rating rejects an unbound chat without contacting the daemon", async () => {
  const backend = new Backend();
  const controller = new ConversationController(new MemoryMemento(), backend.factory, prompts());
  await controller.initialize();
  await controller.handle({ type: "threadRating", rating: "excellent" });
  assert.deepEqual(backend.ratingRequests, []);
  assert.equal(controller.snapshot().banner?.code, "DENIED_SESSION_REQUIRED");
  controller.dispose();
});

test("conversation prune cancel preserves the complete controller snapshot and never contacts the daemon", async () => {
  const backend = new Backend();
  backend.listResponse = { status: "OK", sessions: [historySession("history-1", "Exact historical title", "terminal")] };
  let target: { sessionId: string; title?: string; active: boolean } | undefined;
  const controller = new ConversationController(new MemoryMemento(), backend.factory, prompts({
    confirmPrune: async (value) => { target = value; return false; },
  }));
  await controller.initialize();
  const before = structuredClone(controller.snapshot());
  await controller.handle({ type: "pruneConversation", sessionId: "history-1" });
  assert.deepEqual(target, { sessionId: "history-1", title: "Exact historical title", active: false });
  assert.deepEqual(backend.pruneRequests, []);
  assert.deepEqual(controller.snapshot(), before);
  controller.dispose();
});

test("conversation prune rejects an identity outside the active conversation and current history", async () => {
  const backend = new Backend();
  let confirmations = 0;
  const controller = new ConversationController(new MemoryMemento(), backend.factory, prompts({
    confirmPrune: async () => { confirmations += 1; return true; },
  }));
  await controller.initialize();
  await controller.handle({ type: "pruneConversation", sessionId: "not-current" });
  assert.equal(confirmations, 0);
  assert.deepEqual(backend.pruneRequests, []);
  assert.equal(controller.snapshot().banner?.code, "DENIED_SESSION_IDENTITY_MISMATCH");
  controller.dispose();
});

test("conversation prune rejects a running active target before confirmation or transport", async () => {
  const backend = new Backend();
  let confirmations = 0;
  const controller = new ConversationController(new MemoryMemento(), backend.factory, prompts({
    confirmPrune: async () => { confirmations += 1; return true; },
  }));
  await controller.initialize();
  await controller.handle({ type: "userPrompt", prompt: "still running" });
  await controller.handle({ type: "pruneConversation", sessionId: "session-1" });
  assert.equal(confirmations, 0);
  assert.deepEqual(backend.pruneRequests, []);
  assert.equal(controller.snapshot().conversation?.sessionId, "session-1");
  assert.equal(controller.snapshot().banner?.code, "DENIED_TURN_IN_PROGRESS");
  controller.dispose();
});

test("historical conversation prune refreshes history without changing another active conversation", async () => {
  const backend = new Backend();
  backend.listResponse = { status: "OK", sessions: [historySession("history-1", "Exact historical title", "terminal")] };
  let target: { sessionId: string; title?: string; active: boolean } | undefined;
  const memory = new MemoryMemento();
  const controller = new ConversationController(memory, backend.factory, prompts({
    confirmPrune: async (value) => { target = value; return true; },
  }));
  await controller.initialize();
  await controller.handle({ type: "userPrompt", prompt: "keep active" });
  backend.emit([chat(1, "user", "keep active"), chat(2, "assistant", "kept")], "idle");
  const activeBefore = structuredClone(controller.snapshot().conversation);
  const transcriptBefore = structuredClone(controller.snapshot().transcript);
  backend.pruneResponse = pruneReceipt("history-1");
  backend.listResponse = { status: "OK", sessions: [historySession("session-1", "Active title", "idle")] };
  await controller.handle({ type: "pruneConversation", sessionId: "history-1" });
  assert.deepEqual(target, { sessionId: "history-1", title: "Exact historical title", active: false });
  assert.equal(backend.closes, 0, "historical terminal pruning must not close another active thread");
  assert.deepEqual(backend.pruneRequests, ["history-1"]);
  assert.deepEqual(controller.snapshot().conversation, activeBefore);
  assert.deepEqual(controller.snapshot().transcript, transcriptBefore);
  assert.equal(controller.snapshot().history.entries.some(({ sessionId }) => sessionId === "history-1"), false);
  assert.equal((memory.get<PersistedRun>(RUN_CURSORS_KEY))?.session_id, "session-1");
  controller.dispose();
});

test("active conversation prune clears its binding, transcript, and persisted cursor only after committed success", async () => {
  const backend = new Backend();
  backend.listResponse = { status: "OK", sessions: [historySession("session-1", "Exact active title")] };
  const memory = new MemoryMemento();
  let target: { sessionId: string; title?: string; active: boolean } | undefined;
  const controller = new ConversationController(memory, backend.factory, prompts({
    confirmPrune: async (value) => { target = value; return true; },
  }));
  await controller.initialize();
  await controller.handle({ type: "userPrompt", prompt: "delete me" });
  backend.emit([chat(1, "user", "delete me"), chat(2, "assistant", "answer")], "idle");
  assert.ok(controller.snapshot().transcript.length > 0);
  assert.equal((memory.get<PersistedRun>(RUN_CURSORS_KEY))?.session_id, "session-1");
  backend.pruneResponse = pruneReceipt("session-1");
  backend.listResponse = { status: "OK", sessions: [] };
  await controller.handle({ type: "pruneConversation", sessionId: "session-1" });
  assert.deepEqual(target, { sessionId: "session-1", title: "Exact active title", active: true });
  assert.equal(backend.closes, 1);
  assert.deepEqual(backend.pruneRequests, ["session-1"]);
  assert.equal(controller.snapshot().conversation, null);
  assert.deepEqual(controller.snapshot().transcript, []);
  assert.deepEqual(controller.snapshot().timeline, []);
  assert.equal(memory.get(RUN_CURSORS_KEY), undefined);
  assert.equal(controller.snapshot().history.entries.length, 0);
  controller.dispose();
});

test("active prune close denial or failure blocks prune and preserves the idle thread", async () => {
  const backend = new Backend();
  const memory = new MemoryMemento();
  const controller = new ConversationController(memory, backend.factory, prompts());
  await controller.initialize();
  await controller.handle({ type: "userPrompt", prompt: "do not close" });
  backend.emit([chat(1, "user", "do not close"), chat(2, "assistant", "preserved")], "idle");
  const conversation = structuredClone(controller.snapshot().conversation);
  const transcript = structuredClone(controller.snapshot().transcript);

  backend.closeResponse = { status: "DENIED", code: "DENIED_SESSION_CLOSE", message: "close denied" };
  await controller.handle({ type: "pruneConversation", sessionId: "session-1" });
  assert.deepEqual(controller.snapshot().conversation, conversation);
  assert.deepEqual(controller.snapshot().transcript, transcript);
  assert.deepEqual(backend.pruneRequests, []);
  assert.equal(controller.snapshot().banner?.code, "DENIED_SESSION_CLOSE");

  backend.closeResponse = { status: "OK" };
  backend.closeError = new Error("close pipe unavailable");
  await controller.handle({ type: "pruneConversation", sessionId: "session-1" });
  assert.deepEqual(controller.snapshot().conversation, conversation);
  assert.deepEqual(controller.snapshot().transcript, transcript);
  assert.deepEqual(backend.pruneRequests, []);
  assert.equal((memory.get<PersistedRun>(RUN_CURSORS_KEY))?.session_id, "session-1");
  assert.equal(controller.snapshot().banner?.code, "DAEMON_UNREACHABLE");
  controller.dispose();
});

test("prune denial, identity mismatch, and transport failure preserve the truthfully closed active thread", async () => {
  const backend = new Backend();
  const memory = new MemoryMemento();
  const controller = new ConversationController(memory, backend.factory, prompts());
  await controller.initialize();
  await controller.handle({ type: "userPrompt", prompt: "preserve me" });
  backend.emit([chat(1, "user", "preserve me"), chat(2, "assistant", "preserved")], "idle");
  const transcript = structuredClone(controller.snapshot().transcript);

  backend.pruneResponse = { status: "DENIED", code: "DENIED_SESSION_NONTERMINAL", message: "denied" };
  await controller.handle({ type: "pruneConversation", sessionId: "session-1" });
  const closed = structuredClone(controller.snapshot().conversation);
  assert.equal(closed?.sessionId, "session-1");
  assert.equal(closed?.state, "terminal");
  assert.equal(closed?.readOnly, true);
  assert.deepEqual(controller.snapshot().transcript, transcript);
  assert.equal(controller.snapshot().banner?.code, "DENIED_SESSION_NONTERMINAL");

  backend.pruneResponse = pruneReceipt("other-session");
  await controller.handle({ type: "pruneConversation", sessionId: "session-1" });
  assert.deepEqual(controller.snapshot().conversation, closed);
  assert.deepEqual(controller.snapshot().transcript, transcript);
  assert.equal(controller.snapshot().banner?.code, "DENIED_SESSION_PRUNE_RESPONSE_INVALID");

  backend.pruneResponse = new Error("prune pipe unavailable");
  await controller.handle({ type: "pruneConversation", sessionId: "session-1" });
  assert.deepEqual(controller.snapshot().conversation, closed);
  assert.deepEqual(controller.snapshot().transcript, transcript);
  assert.equal((memory.get<PersistedRun>(RUN_CURSORS_KEY))?.session_id, "session-1");
  assert.equal(controller.snapshot().banner?.code, "DAEMON_UNREACHABLE");
  assert.equal(backend.closes, 1, "a terminal thread must not be closed again on prune retry");
  controller.dispose();
});
