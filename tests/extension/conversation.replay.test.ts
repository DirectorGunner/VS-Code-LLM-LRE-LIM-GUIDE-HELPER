import assert from "node:assert/strict";
import { test } from "node:test";

import { ConversationController } from "../../extension/src/conversationController";
import { Backend, chat, MemoryMemento, prompts } from "./conversationControllerHelpers";

test("observed linked runs replay in order and remain strictly read-only", async () => {
  const backend = new Backend();
  backend.listResponse = {
    status: "OK",
    sessions: [
      {
        engine: "codex",
        session: { id: "observed-1", title: "Repository migration" },
        runs: [{ id: "run-a" }, { id: "run-b" }],
      },
    ],
  };
  backend.events.set("run-a", [chat(1, "user", "one", "observed")]);
  backend.events.set("run-b", [chat(1, "assistant", "two", "observed")]);
  const controller = new ConversationController(new MemoryMemento(), backend.factory, prompts());
  await controller.initialize();
  assert.deepEqual(controller.snapshot().observedSessions, [{ sessionId: "observed-1", label: "Repository migration" }]);
  await controller.handle({ type: "observedSelect", sessionId: "observed-1" });

  const snapshot = controller.snapshot();
  assert.equal(snapshot.conversation?.engine, "codex");
  assert.equal(snapshot.conversation?.readOnly, true);
  assert.deepEqual(snapshot.transcript.map((message) => message.text), ["one", "two"]);
  await controller.handle({ type: "userPrompt", prompt: "must not send" });
  await controller.handle({ type: "approve", correlationId: "display-only" });
  assert.equal(controller.snapshot().banner?.code, "DENIED_SESSION_READ_ONLY");
  assert.match(controller.snapshot().banner?.message ?? "", /observed conversations are read-only/i);
  assert.equal(backend.starts.length, 0);
  assert.equal(backend.turns.length, 0);
  assert.equal(backend.approvals.length, 0);
});

test("prior-leg replay drains more than one 500-event page", async () => {
  const backend = new Backend();
  backend.listResponses.set("driven", {
    status: "OK",
    sessions: [{
      session_id: "driven-many",
      controller: "driven",
      latest_run_id: "run-current",
      runs: [{ id: "run-many" }, { id: "run-current" }],
    }],
  });
  const all = Array.from({ length: 501 }, (_, index) => chat(index + 1, "assistant", `message-${index + 1}`));
  backend.events.set("run-many", all);
  const controller = new ConversationController(new MemoryMemento(), backend.factory, prompts());
  await controller.initialize();
  await controller.openHistoryConversation("driven-many", "run-current", "driven");
  assert.equal(controller.snapshot().transcript.length, all.length);
  assert.deepEqual(
    backend.eventCalls.filter(({ runId }) => runId === "run-many").map(({ since, limit }) => [since, limit]),
    [[0, 500], [500, 500], [501, 500]],
  );
  controller.dispose();
});

test("prior-leg replay rejects mismatched response identity and cursor before transcript mutation", async () => {
  for (const replay of [
    { status: "OK", agent_run_id: "run-other", events: [chat(1, "assistant", "must not fold")], cursor: 1 },
    { status: "OK", agent_run_id: "run-old", events: [chat(1, "assistant", "must not fold")], cursor: 2 },
  ]) {
    const backend = new Backend();
    backend.listResponses.set("driven", {
      status: "OK",
      sessions: [{ session_id: "session-1", controller: "driven", latest_run_id: "run-current", runs: [{ id: "run-old" }, { id: "run-current" }] }],
    });
    backend.eventResponses.set("run-old", replay);
    const controller = new ConversationController(new MemoryMemento(), backend.factory, prompts());
    await controller.initialize();
    await controller.openHistoryConversation("session-1", "run-current", "driven");
    assert.deepEqual(controller.snapshot().transcript, []);
    assert.equal(controller.snapshot().conversation?.continuationNotice?.mode, "reduced");
    controller.dispose();
  }
});

test("linked run replay and model-I/O projection are globally bounded with omission truth", async () => {
  const backend = new Backend();
  const runs = Array.from({ length: 65 }, (_, index) => ({ id: `run-${index}` }));
  backend.listResponses.set("driven", {
    status: "OK",
    sessions: [{ session_id: "session-1", controller: "driven", latest_run_id: "run-64", runs }],
  });
  const controller = new ConversationController(new MemoryMemento(), backend.factory, prompts());
  await controller.initialize();
  await controller.openHistoryConversation("session-1", "run-64", "driven");
  const replayed = backend.eventCalls.map(({ runId }) => runId);
  assert.equal(replayed.length, 63);
  assert.equal(replayed.includes("run-0"), false);
  assert.equal(controller.snapshot().conversation?.continuationNotice?.runsOmitted, 1);
  assert.equal(controller.snapshot().history.modelIoOmittedRuns, 1);
  controller.dispose();
});
