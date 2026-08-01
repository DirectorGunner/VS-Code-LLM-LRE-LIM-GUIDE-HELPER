import assert from "node:assert/strict";
import { test } from "node:test";

import { ConversationController } from "../../extension/src/conversationController";
import { Backend, chat, MemoryMemento, prompts, settleUntil } from "./conversationControllerHelpers";

test("prompt tokens settle on rejection and acknowledge only after the durable user event", async () => {
  const backend = new Backend();
  let confirmations = 0;
  const controller = new ConversationController(
    new MemoryMemento(),
    backend.factory,
    prompts({ confirmFull: async () => (++confirmations === 1 ? false : true) }),
  );
  await controller.initialize();
  await controller.handle({
    type: "profileChange",
    engine: "local_llm",
    profile: { model: "qwen", permission_mode: "full", auth_mode: "none" },
  });
  await controller.handle({ type: "userPrompt", prompt: "first", requestToken: "rejected-token" });
  assert.equal(controller.snapshot().settledPromptToken, "rejected-token");
  assert.equal(controller.snapshot().acceptedPromptToken, undefined);
  assert.equal(controller.snapshot().pendingPrompt, false);
  assert.equal(backend.starts.length, 0);

  await controller.handle({ type: "userPrompt", prompt: "second", requestToken: "accepted-token" });
  assert.equal(controller.snapshot().pendingPromptToken, "accepted-token");
  assert.equal(controller.snapshot().acceptedPromptToken, undefined);
  backend.emit([chat(1, "user", "second")], "running");
  assert.equal(controller.snapshot().settledPromptToken, "accepted-token");
  assert.equal(controller.snapshot().acceptedPromptToken, "accepted-token");
  assert.equal(controller.snapshot().pendingPrompt, false);
  assert.equal(confirmations, 2);
});

test("a second prompt racing the pending request is accepted into the ephemeral FIFO", async () => {
  const backend = new Backend();
  const controller = new ConversationController(new MemoryMemento(), backend.factory, prompts());
  await controller.initialize();
  await controller.handle({ type: "userPrompt", prompt: "first", requestToken: "sidebar-1" });
  await controller.handle({ type: "userPrompt", prompt: "duplicate", requestToken: "popout-1" });
  assert.equal(controller.snapshot().pendingPromptToken, "sidebar-1");
  assert.equal(controller.snapshot().settledPromptToken, "popout-1");
  assert.equal(controller.snapshot().queuedPromptToken, "popout-1");
  assert.deepEqual(controller.snapshot().followUpQueue.items.map((item) => item.preview), ["duplicate"]);
  assert.equal(backend.starts.length, 1);
  backend.emit([chat(1, "user", "first")], "running");
  assert.equal(controller.snapshot().acceptedPromptToken, "sidebar-1");
  assert.equal(controller.snapshot().settledPromptToken, "sidebar-1");
  assert.equal(controller.snapshot().followUpQueue.items.length, 1);
});

test("queued follow-ups drain FIFO one-at-a-time only after durable normal completion", async () => {
  const backend = new Backend();
  const controller = new ConversationController(new MemoryMemento(), backend.factory, prompts());
  await controller.initialize();
  await controller.handle({ type: "userPrompt", prompt: "first", requestToken: "first-token" });
  backend.emit([chat(1, "user", "first")], "running");

  await controller.handle({ type: "userPrompt", prompt: "second", requestToken: "second-token" });
  await controller.handle({ type: "userPrompt", prompt: "third", requestToken: "third-token" });
  assert.deepEqual(controller.snapshot().followUpQueue.items.map((item) => item.preview), ["second", "third"]);
  assert.deepEqual(backend.turns, []);
  backend.emit([chat(1, "user", "first")], "running");
  assert.equal(controller.snapshot().followUpQueue.items.length, 2, "replayed user events never acknowledge a queued head");

  backend.emit([
    chat(2, "assistant", "first answer"),
    { sequence_no: 3, event_kind: "turn", marker: "close_ok", body: JSON.stringify({ status: "completed" }) },
  ], "idle");
  await settleUntil(() => backend.turns.length === 1);
  assert.deepEqual(backend.turns, ["second"]);
  assert.equal(controller.snapshot().followUpQueue.items[0].dispatching, true);
  assert.equal(controller.snapshot().followUpQueue.items.length, 2, "head stays until its durable user event");

  backend.emit([chat(4, "user", "second")], "running");
  assert.deepEqual(controller.snapshot().followUpQueue.items.map((item) => item.preview), ["third"]);
  backend.emit([
    chat(5, "assistant", "second answer"),
    { sequence_no: 6, event_kind: "turn", marker: "close_ok", body: JSON.stringify({ status: "completed" }) },
  ], "idle");
  await settleUntil(() => backend.turns.length === 2);
  assert.deepEqual(backend.turns, ["second", "third"]);
  backend.emit([chat(7, "user", "third")], "running");
  assert.equal(controller.snapshot().followUpQueue.items.length, 0);
});

test("failure, approval timeout, writer conflict, interrupt, kill, and uncertain transport pause with head intact", async () => {
  async function queuedController() {
    const backend = new Backend();
    const controller = new ConversationController(new MemoryMemento(), backend.factory, prompts());
    await controller.initialize();
    await controller.handle({ type: "userPrompt", prompt: "first" });
    backend.emit([chat(1, "user", "first")], "running");
    await controller.handle({ type: "userPrompt", prompt: "keep me" });
    return { backend, controller };
  }

  {
    const { backend, controller } = await queuedController();
    backend.emit([{ sequence_no: 2, event_kind: "turn", marker: "close_fail", code: "BACKEND_ERROR" }], "idle");
    assert.deepEqual({ reason: controller.snapshot().followUpQueue.pauseReason, size: controller.snapshot().followUpQueue.items.length }, { reason: "failure", size: 1 });
  }
  {
    const { backend, controller } = await queuedController();
    backend.emit([{ sequence_no: 2, event_kind: "approval", marker: "timed_out", correlation_id: "a", code: "DENIED_APPROVAL_TIMEOUT" }], "running");
    assert.deepEqual({ reason: controller.snapshot().followUpQueue.pauseReason, size: controller.snapshot().followUpQueue.items.length }, { reason: "approval_timeout", size: 1 });
  }
  {
    const { backend, controller } = await queuedController();
    backend.emit([{ sequence_no: 2, event_kind: "tool_call", marker: "close_fail", correlation_id: "w", code: "DENIED_WORKSPACE_WRITER_BUSY" }], "idle");
    assert.deepEqual({ reason: controller.snapshot().followUpQueue.pauseReason, size: controller.snapshot().followUpQueue.items.length }, { reason: "lease_conflict", size: 1 });
  }
  {
    const { controller } = await queuedController();
    await controller.handle({ type: "interrupt" });
    assert.deepEqual({ reason: controller.snapshot().followUpQueue.pauseReason, size: controller.snapshot().followUpQueue.items.length }, { reason: "interrupt", size: 1 });
  }
  {
    const { controller } = await queuedController();
    await controller.handle({ type: "kill" });
    assert.deepEqual({ reason: controller.snapshot().followUpQueue.pauseReason, size: controller.snapshot().followUpQueue.items.length }, { reason: "kill", size: 1 });
  }
  {
    const { backend, controller } = await queuedController();
    backend.emit([{
      sequence_no: 2,
      event_kind: "verification",
      marker: "point",
      agent_run_id: "run-1",
      body: JSON.stringify({
        schema: "workflow_projection_v1", workflow_id: "workflow-terminal", session_id: "session-1", agent_run_id: "run-1",
        source: "kaizen", authority: "owned", event_marker: "task_updated", state: "completed", control_confidence: "owning_query",
        controls: { restart: true, rerun: true }, provider_run_id: "wf_terminal-run",
      }),
    }], "idle");
    assert.equal(controller.snapshot().workflows.items[0]?.controlConfidence, "owning_query");
    backend.callbacks.at(-1)?.onError?.(new Error("transport uncertain"));
    assert.deepEqual({ reason: controller.snapshot().followUpQueue.pauseReason, size: controller.snapshot().followUpQueue.items.length }, { reason: "uncertain_transport", size: 1 });
    assert.equal(controller.snapshot().workflows.items[0]?.state, "completed");
    assert.equal(controller.snapshot().workflows.items[0]?.controlConfidence, "lost");
    assert.deepEqual(controller.snapshot().workflows.items[0]?.controls, {});
  }
});

test("controller enforces the queue cap and keeps the eleventh composer token rejected", async () => {
  const backend = new Backend();
  const controller = new ConversationController(new MemoryMemento(), backend.factory, prompts());
  await controller.initialize();
  await controller.handle({ type: "userPrompt", prompt: "first" });
  backend.emit([chat(1, "user", "first")], "running");
  for (let index = 1; index <= 10; index += 1) {
    await controller.handle({ type: "userPrompt", prompt: `queued ${index}`, requestToken: `queue-${index}` });
  }
  await controller.handle({ type: "userPrompt", prompt: "must remain in composer", requestToken: "queue-11" });
  const snapshot = controller.snapshot();
  assert.equal(snapshot.followUpQueue.items.length, 10);
  assert.equal(snapshot.banner?.code, "DENIED_FOLLOW_UP_QUEUE_FULL");
  assert.equal(snapshot.settledPromptToken, "queue-11");
  assert.notEqual(snapshot.queuedPromptToken, "queue-11");
});

test("canceling the ephemeral-loss modal preserves the paused queue and conversation", async () => {
  const backend = new Backend();
  let allowLoss = false;
  const confirmations: Array<{ hasDraft: boolean; queuedCount: number; contextCount: number; imageCount: number }> = [];
  const controller = new ConversationController(
    new MemoryMemento(),
    backend.factory,
    prompts({
      confirmEphemeralLoss: async (state) => {
        confirmations.push(state);
        return allowLoss;
      },
    }),
  );
  await controller.initialize();
  await controller.handle({ type: "userPrompt", prompt: "first" });
  backend.emit([chat(1, "user", "first")], "running");
  await controller.handle({ type: "userPrompt", prompt: "preserve" });
  backend.emit([{ sequence_no: 2, event_kind: "turn", marker: "close_fail", code: "BACKEND_ERROR" }], "idle");
  await controller.handle({ type: "newConversation", hasDraft: true });
  assert.deepEqual(confirmations, [{ hasDraft: true, queuedCount: 1, contextCount: 0, imageCount: 0 }]);
  assert.equal(controller.snapshot().conversation?.sessionId, "session-1");
  assert.equal(controller.snapshot().followUpQueue.items.length, 1);

  allowLoss = true;
  await controller.handle({ type: "newConversation", hasDraft: true });
  assert.equal(controller.snapshot().conversation, null);
  assert.equal(controller.snapshot().followUpQueue.items.length, 0);
});
