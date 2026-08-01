import assert from "node:assert/strict";
import { test } from "node:test";

import { ConversationController, RUN_CURSORS_KEY } from "../../extension/src/conversationController";
import { SessionResponseError } from "../../extension/src/sessionClient";
import type { StartResult } from "../../extension/src/sessionClient";
import { Backend, chat, deferred, directTarget, fileContext, localCapability, MemoryMemento, platformCapability, prompts, Renderer, rootEnvironment, settleUntil } from "./conversationControllerHelpers";

test("orphan-sweep finalization renders the daemon-restart RESUMABLE state (owner continuation decision)", async () => {
  const backend = new Backend();
  const controller = new ConversationController(new MemoryMemento(), backend.factory, prompts());
  await controller.initialize();
  await controller.handle({ type: "userPrompt", prompt: "wait" });
  backend.emit([
    {
      sequence_no: 1,
      event_kind: "finalization",
      marker: "close_fail",
      code: "ORPHAN_SWEEP_FINALIZED",
      summary: "orphan-sweep force-finalize: owning daemon dead",
    },
  ], "idle");
  backend.callbacks.at(-1)?.onTerminal?.("failure");
  const snapshot = controller.snapshot();
  assert.equal(snapshot.banner?.code, "DAEMON_RESTART");
  assert.match(snapshot.banner?.message ?? "", /send a message to continue/i);
  assert.equal(snapshot.conversation?.state, "terminal");
  assert.equal(snapshot.conversation?.resumable, true);
  assert.equal(snapshot.conversation?.readOnly, false);
});

test("local adapter terminal code stays actionable and raw exception text remains hidden across the terminal poll", async () => {
  const backend = new Backend();
  const controller = new ConversationController(new MemoryMemento(), backend.factory, prompts());
  await controller.initialize();
  await controller.handle({ type: "userPrompt", prompt: "summarize" });
  backend.emit([{ sequence_no: 1, event_kind: "finalization", marker: "close_fail", code: "failed", body: "DENIED_BACKEND_OFF", summary: "LocalLLMAdapterError: private detail" }], "terminal");
  backend.callbacks.at(-1)?.onTerminal?.("failure");
  const snapshot = controller.snapshot();
  assert.equal(snapshot.conversation?.terminalState, "DENIED_BACKEND_OFF");
  assert.equal(snapshot.conversation?.readOnly, true);
  assert.equal(snapshot.banner?.code, "DENIED_BACKEND_OFF");
  assert.match(snapshot.banner?.message ?? "", /verify Ollama is running/i);
  assert.doesNotMatch(snapshot.banner?.message ?? "", /LocalLLMAdapterError|private detail/);
});

test("any renderer can continue a nonresumable driven terminal through a same-lineage successor", async () => {
  const memory = new MemoryMemento();
  await memory.update(RUN_CURSORS_KEY, { session_id: "failed-session", agent_run_id: "failed-run" });
  const backend = new Backend();
  backend.capabilitiesResponse = { status: "OK", engines: [localCapability({ features: { governed_context: true } })] };
  backend.listResponses.set("driven", {
    status: "OK",
    sessions: [{
      session_id: "failed-session", controller: "driven", engine: "local_llm", latest_run_id: "failed-run",
      resumable: false, latest_run_state: "terminal", latest_terminal_state: "DENIED_BACKEND_OFF",
      runs: [{
        id: "failed-run", engine: "local_llm", terminal: true, terminal_state: "DENIED_BACKEND_OFF", turn_state: "terminal",
        profile: { model: "qwen", permission_mode: "plan", auth_mode: "none" },
      }],
    }],
  });
  backend.startResponse = {
    status: "OK", session_id: "failed-session", agent_run_id: "retry-run", resumed_from: "failed-run",
    engine: "local_llm", profile: { model: "qwen", permission_mode: "plan", auth_mode: "none" },
    profile_hash: "retry-hash", workspace_root: process.cwd(), transcript_seeded: true,
  };
  const controller = new ConversationController(memory, backend.factory, prompts());
  await controller.initialize();
  const current = new Renderer("current-terminal");
  const stale = new Renderer("stale-terminal");
  controller.attach(current);
  controller.attach(stale);
  assert.equal(controller.addContext(fileContext()), true);

  await controller.handle({ type: "userPrompt", prompt: "retry", requestToken: "terminal-retry" }, stale.id);

  const snapshot = stale.snapshot!;
  assert.equal(snapshot.banner, undefined);
  assert.equal(snapshot.conversation?.controller, "driven");
  assert.equal(snapshot.conversation?.agentRunId, "retry-run");
  assert.deepEqual(backend.starts.at(-1)?.continuation, { session_id: "failed-session", agent_run_id: "failed-run" });
  assert.equal(backend.starts.length, 1);
  assert.equal(backend.turns.length, 0);
  controller.dispose();
});

test("an empty terminal poll cannot regress committed success into failure", async () => {
  const backend = new Backend();
  const controller = new ConversationController(new MemoryMemento(), backend.factory, prompts());
  await controller.initialize();
  await controller.handle({ type: "userPrompt", prompt: "summarize" });
  backend.emit([chat(1, "user", "summarize"), { sequence_no: 2, event_kind: "finalization", marker: "close_ok" }], "terminal");
  backend.callbacks.at(-1)?.onTerminal?.(undefined);
  assert.equal(controller.snapshot().conversation?.terminalState, "success");
  assert.equal(controller.snapshot().banner, undefined);
});

test("an intentional local cancellation is not mislabeled as an Ollama backend failure", async () => {
  const backend = new Backend();
  const controller = new ConversationController(new MemoryMemento(), backend.factory, prompts());
  await controller.initialize();
  await controller.handle({ type: "userPrompt", prompt: "summarize" });
  backend.emit([{ sequence_no: 1, event_kind: "finalization", marker: "close_canceled" }], "terminal");
  backend.callbacks.at(-1)?.onTerminal?.("canceled");
  assert.equal(controller.snapshot().banner?.code, "canceled");
  assert.equal(controller.snapshot().banner?.message, "Conversation ended: canceled");
});

test("a rejected approval transport clears pending state and remains retryable", async () => {
  const backend = new Backend();
  const controller = new ConversationController(new MemoryMemento(), backend.factory, prompts());
  await controller.initialize();
  await controller.handle({ type: "userPrompt", prompt: "write", requestToken: "prompt-1" });
  backend.emit([
    chat(1, "user", "write"),
    { sequence_no: 2, event_kind: "approval", marker: "open", correlation_id: "corr-1", summary: "write needs approval" },
  ], "running");
  backend.approveError = new Error("transport down");
  await controller.handle({ type: "approve", correlationId: "corr-1" });
  assert.equal(controller.snapshot().approvals[0]?.pending, false);
  assert.equal(controller.snapshot().banner?.code, "DAEMON_UNREACHABLE");
  backend.approveError = undefined;
  await controller.handle({ type: "approve", correlationId: "corr-1" });
  assert.deepEqual(backend.approvals.map(([id]) => id), ["corr-1", "corr-1"]);
  assert.equal(controller.snapshot().approvals[0]?.pending, true);
});

test("close transport errors are contained and leave the idle conversation recoverable", async () => {
  const backend = new Backend();
  const controller = new ConversationController(new MemoryMemento(), backend.factory, prompts());
  await controller.initialize();
  await controller.handle({ type: "userPrompt", prompt: "hello" });
  backend.emit([chat(1, "user", "hello")]);
  backend.closeError = new Error("close transport down");
  await controller.handle({ type: "close" });
  assert.equal(controller.snapshot().conversation?.state, "idle");
  assert.equal(controller.snapshot().conversation?.readOnly, false);
  assert.equal(controller.snapshot().banner?.code, "DAEMON_UNREACHABLE");
});

test("Stop during a pending start latches until exact run identity and sends one interrupt", async () => {
  const backend = new Backend();
  const gate = deferred<StartResult>();
  backend.startGate = gate.promise;
  const controller = new ConversationController(new MemoryMemento(), backend.factory, prompts());
  await controller.initialize();
  const pending = controller.handle({ type: "userPrompt", prompt: "hello" });
  await settleUntil(() => backend.starts.length === 1);
  await controller.handle({ type: "interrupt" });
  await controller.handle({ type: "interrupt" });
  assert.deepEqual(backend.interrupts, []);
  gate.resolve({ status: "OK", session_id: "session-1", agent_run_id: "run-1", engine: "local_llm", workspace_root: process.cwd() });
  await pending;
  assert.deepEqual(backend.interrupts, ["run-1"]);
  assert.equal(controller.snapshot().turnStop.state, "stopping");
});

test("selected-Service runtime action delegates validated Play and Stop to the shared Fleet ports", async () => {
  const backend = new Backend();
  backend.capabilitiesResponse = {
    status: "OK",
    engines: [platformCapability()],
    provider_targets: [directTarget("ollama", "local_llm", { label: "Ollama" })],
  };
  const starts: string[] = [];
  const stops: string[] = [];
  const environment = {
    ...rootEnvironment("seeded", process.cwd()),
    localRuntimeStates: { ollama: false as const },
    startLocalRuntime: async (platform: "ollama" | "llama.cpp") => {
      starts.push(platform);
      return true;
    },
    stopLocalRuntime: async (platform: "ollama" | "llama.cpp") => {
      stops.push(platform);
      return true;
    },
  };
  const controller = new ConversationController(
    new MemoryMemento(),
    backend.factory,
    prompts(),
    undefined,
    environment,
  );
  await controller.initialize();
  await controller.handle({ type: "composerSelect", control: "service", value: "target:ollama" });
  assert.equal(controller.snapshot().composerControls?.controls.runtime.action, "start");
  await controller.handle({ type: "localRuntimeAction", action: "start", platform: "ollama" });
  assert.deepEqual(starts, ["ollama"]);
  assert.equal(backend.starts.length, 0);

  controller.setEnvironment({
    ...rootEnvironment("seeded", process.cwd()),
    localRuntimeStates: { ollama: "owned" },
    localRuntimeActivity: { platform: "ollama", state: "owned", changedAt: 42 },
  });
  assert.equal(controller.snapshot().composerControls?.controls.runtime.action, "stop");
  await controller.handle({ type: "localRuntimeAction", action: "stop", platform: "ollama" });
  assert.deepEqual(stops, ["ollama"]);
  assert.deepEqual(controller.snapshot().localRuntimeActivity, { platform: "ollama", state: "owned", changedAt: 42 });

  controller.setEnvironment({
    ...rootEnvironment("seeded", process.cwd()),
    localRuntimeStates: { ollama: "external" },
  });
  await controller.handle({ type: "localRuntimeAction", action: "stop", platform: "ollama" });
  assert.deepEqual(stops, ["ollama"], "an unowned external endpoint is never stopped");
  assert.equal(controller.snapshot().banner?.code, "DENIED_LOCAL_RUNTIME_ACTION_STALE");
});

test("Stop during same-leg and resumed-leg turn ACK races claims the proven identity once", async () => {
  for (const acknowledged of [
    { response: { status: "OK", agent_run_id: "run-1" }, runId: "run-1", resumes: 0 },
    { response: { status: "OK", session_id: "session-1", agent_run_id: "run-2" }, runId: "run-2", resumes: 1 },
  ]) {
    const backend = new Backend();
    const controller = new ConversationController(new MemoryMemento(), backend.factory, prompts());
    await controller.initialize();
    await controller.handle({ type: "userPrompt", prompt: "first" });
    backend.emit([chat(1, "user", "first")], "idle");
    const gate = deferred<Record<string, unknown>>();
    backend.turnGate = gate.promise;
    const pending = controller.handle({ type: "userPrompt", prompt: "second" });
    await settleUntil(() => backend.turns.length === 1);
    await controller.handle({ type: "interrupt" });
    await controller.handle({ type: "interrupt" });
    assert.deepEqual(backend.interrupts, []);
    gate.resolve(acknowledged.response);
    await pending;
    assert.deepEqual(backend.interrupts, [acknowledged.runId]);
    assert.equal(backend.resumes.length, acknowledged.resumes);
    controller.dispose();
  }
});

test("steer and interrupt transport errors are contained by the shared control path", async () => {
  const backend = new Backend();
  const controller = new ConversationController(new MemoryMemento(), backend.factory, prompts());
  await controller.initialize();
  await controller.handle({ type: "userPrompt", prompt: "hello" });
  backend.controlError = new Error("control transport down");
  await controller.handle({ type: "steer", instruction: "adjust" });
  assert.equal(controller.snapshot().banner?.code, "DAEMON_UNREACHABLE");
  await controller.handle({ type: "interrupt" });
  assert.match(controller.snapshot().banner?.message ?? "", /interrupt failed/);
});

test("structured stale-run errors clear persisted reattachment and recover to a new conversation", async () => {
  const memory = new MemoryMemento();
  memory.values.set(RUN_CURSORS_KEY, { session_id: "gone-session", agent_run_id: "gone-run", profile_hash: "old" });
  const backend = new Backend();
  backend.listResponses.set("driven", {
    status: "OK",
    sessions: [{ session_id: "gone-session", controller: "driven", latest_run_id: "gone-run", latest_run_state: "idle", runs: [{ id: "gone-run", terminal: false, turn_state: "idle" }] }],
  });
  backend.resumeError = new SessionResponseError({ status: "DENIED", code: "DENIED_AGENT_RUN_NOT_DRIVEN" });
  const controller = new ConversationController(memory, backend.factory, prompts());
  await controller.initialize();
  assert.equal(controller.snapshot().conversation, null);
  assert.equal(controller.snapshot().selectorsLocked, false);
  assert.equal(memory.values.has(RUN_CURSORS_KEY), false);
  assert.equal(backend.clients, 2);
  assert.equal(controller.snapshot().banner?.code, "DENIED_AGENT_RUN_NOT_DRIVEN");
});
