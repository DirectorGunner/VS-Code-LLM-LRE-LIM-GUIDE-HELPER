import assert from "node:assert/strict";
import { test } from "node:test";

import { ConversationController } from "../../extension/src/conversationController";
import { Backend, chat, EnsureSpy, guardedController, MemoryMemento, prompts } from "./conversationControllerHelpers";

// --- F5 extension side: the stop latch never burns, drops, or wedges the single claim ----------------

test("a failed engine ensure on Stop releases the claim so a retry can dispatch (UIX-014/027)", async () => {
  const backend = new Backend();
  const ensure = new EnsureSpy();
  const controller = guardedController(backend, ensure);
  await controller.initialize();
  await controller.handle({ type: "userPrompt", prompt: "run" });
  backend.emit([chat(1, "user", "run")], "running");
  ensure.result = { ok: false, code: "DAEMON_SPAWN_FAILED" };
  await controller.handle({ type: "interrupt" });
  assert.deepEqual(backend.interrupts, [], "a false guard dispatches nothing");
  assert.equal(controller.snapshot().turnStop.state, "idle", "the undispatched claim is released, not burned");
  assert.equal(controller.snapshot().turnStop.enabled, true, "Stop is immediately retryable");
  assert.equal(controller.snapshot().banner?.code, "DAEMON_SPAWN_FAILED", "the ensure failure explains the miss");
  ensure.result = { ok: true };
  await controller.handle({ type: "interrupt" });
  assert.deepEqual(backend.interrupts, ["run-1"], "the retry claims and dispatches a fresh interrupt");
  assert.equal(controller.snapshot().turnStop.state, "stopping");
  controller.dispose();
});

test("a non-OK interrupt carrying interrupted:true counts as delivered and settles at the terminal boundary (UIX-027)", async () => {
  const backend = new Backend();
  const controller = new ConversationController(new MemoryMemento(), backend.factory, prompts());
  await controller.initialize();
  await controller.handle({ type: "userPrompt", prompt: "reasoning" });
  backend.emit([chat(1, "user", "reasoning")], "running");
  backend.interruptResponse = { status: "ERROR", code: "DENIED_TOOL_CANCEL_UNPROVEN", interrupted: true };
  await controller.handle({ type: "interrupt" });
  assert.deepEqual(backend.interrupts, ["run-1"]);
  assert.equal(controller.snapshot().turnStop.state, "stopping", "a delivered interrupt remains stopping");
  assert.equal(controller.snapshot().banner, undefined, "no untruthful denial banner for a delivered interrupt");
  // The engine cancels at its next poll point; the durable terminal boundary settles the latch.
  backend.callbacks.at(-1)?.onTurnState?.("terminal", true);
  assert.equal(controller.snapshot().turnStop.state, "idle", "no stuck stopping after the terminal event");
  controller.dispose();
});

test("interrupt denials that prove no running turn resolve the latch truthfully (UIX-014/027)", async () => {
  for (const denial of [
    { status: "DENIED", code: "DENIED_SESSION_NOT_IDLE" }, // stop raced turn completion daemon-side
    { status: "ERROR", code: "NO_ACTIVE_RUN" },            // sessionClient synthetic: no bound run
  ]) {
    const backend = new Backend();
    const controller = new ConversationController(new MemoryMemento(), backend.factory, prompts());
    await controller.initialize();
    await controller.handle({ type: "userPrompt", prompt: "race" });
    backend.emit([chat(1, "user", "race")], "running");
    backend.interruptResponse = denial;
    await controller.handle({ type: "interrupt" });
    assert.deepEqual(backend.interrupts, ["run-1"], `${denial.code}: the claimed interrupt was dispatched`);
    assert.equal(controller.snapshot().turnStop.state, "idle", `${denial.code} resolves the latch instead of wedging`);
    assert.equal(controller.snapshot().banner?.code, denial.code, `${denial.code} stays visible`);
    controller.dispose();
  }
});
