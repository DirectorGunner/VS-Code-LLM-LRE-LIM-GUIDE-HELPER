import assert from "node:assert/strict";
import { test } from "node:test";

import { ConversationController } from "../../extension/src/conversationController";
import { Backend, chat, MemoryMemento, prompts } from "./conversationControllerHelpers";

test("observed refresh re-lists linked runs, incrementally replays them, and stays display-only while open", async () => {
  const backend = new Backend();
  backend.listResponses.set("observed", {
    status: "OK",
    sessions: [{
      session_id: "observed-1",
      summary: "Observed Claude",
      runs: [{ id: "run-a", terminal: false, turn_state: "open" }],
    }],
  });
  backend.events.set("run-a", [
    chat(1, "user", "one", "observed"),
    { sequence_no: 2, event_kind: "approval", marker: "open", correlation_id: "obs-a", summary: "observed write" },
  ]);
  backend.eventTerminal.set("run-a", { terminal: false, turnState: "open" });
  const controller = new ConversationController(new MemoryMemento(), backend.factory, prompts());
  await controller.initialize();
  await controller.handle({ type: "observedSelect", sessionId: "observed-1" });
  assert.equal(controller.snapshot().conversation?.state, "running");
  assert.equal(controller.snapshot().conversation?.readOnly, true);
  assert.deepEqual(controller.snapshot().approvals.map(({ agentRunId, correlationId, status, displayOnly, pending }) => ({ agentRunId, correlationId, status, displayOnly, pending })), [
    { agentRunId: "run-a", correlationId: "obs-a", status: "pending", displayOnly: true, pending: false },
  ]);

  backend.events.set("run-a", [
    ...(backend.events.get("run-a") ?? []),
    chat(3, "assistant", "answer one", "observed"),
    { sequence_no: 4, event_kind: "approval", marker: "resolved", correlation_id: "obs-a" },
  ]);
  backend.eventTerminal.set("run-a", { terminal: true, terminalState: "success", turnState: "terminal" });
  backend.events.set("run-b", [
    chat(1, "user", "two", "observed"),
    { sequence_no: 2, event_kind: "approval", marker: "open", correlation_id: "obs-b", summary: "observed execute" },
  ]);
  backend.eventTerminal.set("run-b", { terminal: false, turnState: "open" });
  backend.listResponses.set("observed", {
    status: "OK",
    sessions: [{
      session_id: "observed-1",
      summary: "Observed Claude",
      runs: [
        { id: "run-a", terminal: true, terminal_state: "success", turn_state: "terminal" },
        { id: "run-b", terminal: false, turn_state: "open" },
      ],
    }],
  });
  await controller.refreshObserved();
  assert.deepEqual(controller.snapshot().transcript.map((message) => message.text), ["one", "answer one", "two"]);
  assert.equal(controller.snapshot().conversation?.agentRunId, "run-b");
  assert.equal(controller.snapshot().conversation?.state, "running");
  assert.deepEqual(controller.snapshot().approvals.map(({ agentRunId, correlationId, status, displayOnly, pending }) => ({ agentRunId, correlationId, status, displayOnly, pending })), [
    { agentRunId: "run-a", correlationId: "obs-a", status: "approved", displayOnly: true, pending: false },
    { agentRunId: "run-b", correlationId: "obs-b", status: "pending", displayOnly: true, pending: false },
  ]);
  assert.ok(backend.eventCalls.some((call) => call.runId === "run-a" && call.since === 2));
  await controller.handle({ type: "approve", correlationId: "obs-b" });
  assert.equal(backend.approvals.length, 0);
});

test("observed replay validates non-OK responses without rejecting the webview handler", async () => {
  const backend = new Backend();
  backend.listResponses.set("observed", {
    status: "OK",
    sessions: [{ session_id: "observed-1", runs: [{ id: "run-bad", terminal: false }] }],
  });
  backend.eventResponses.set("run-bad", { status: "DENIED", code: "DENIED_AGENT_RUN_NOT_DRIVEN" });
  const controller = new ConversationController(new MemoryMemento(), backend.factory, prompts());
  await controller.initialize();
  await controller.handle({ type: "observedSelect", sessionId: "observed-1" });
  assert.equal(controller.snapshot().conversation?.readOnly, true);
  assert.equal(controller.snapshot().banner?.code, "DENIED_AGENT_RUN_NOT_DRIVEN");
});
