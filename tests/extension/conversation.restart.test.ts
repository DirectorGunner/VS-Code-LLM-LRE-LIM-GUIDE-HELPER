import assert from "node:assert/strict";
import { test } from "node:test";

import { ConversationController, RUN_CURSORS_KEY, SessionPort } from "../../extension/src/conversationController";
import type { SessionClientCallbacks } from "../../extension/src/sessionClient";
import { Backend, chat, MemoryMemento, prompts, Renderer } from "./conversationControllerHelpers";

test("legacy/null H2 metadata remains immutable while current selectors start a linked successor", async () => {
  const memory = new MemoryMemento();
  memory.values.set(RUN_CURSORS_KEY, { session_id: "legacy-session", agent_run_id: "legacy-run" });
  const backend = new Backend();
  backend.listResponses.set("driven", {
    status: "OK",
    sessions: [{
      session_id: "legacy-session",
      controller: "driven",
      latest_run_id: "legacy-run",
      engine: "local_llm",
      profile: { permission_mode: null, auth_mode: null },
      latest_run_state: "terminal",
      latest_terminal_state: "success",
      runs: [{
        id: "legacy-run",
        engine: "local_llm",
        terminal: true,
        terminal_state: "success",
        turn_state: "terminal",
        profile: { permission_mode: null, auth_mode: null },
      }],
    }],
  });
  backend.startResponse = {
    status: "OK", session_id: "legacy-session", agent_run_id: "legacy-successor", resumed_from: "legacy-run",
    engine: "local_llm", profile: { model: "qwen", permission_mode: "plan", auth_mode: "none" },
    profile_hash: "legacy-successor-hash", workspace_root: process.cwd(), transcript_seeded: true,
  };
  const controller = new ConversationController(memory, backend.factory, prompts());
  await controller.initialize();
  assert.equal(controller.snapshot().conversation?.profileLegacy, true);
  assert.equal(controller.snapshot().conversation?.state, "terminal");
  assert.equal(controller.snapshot().conversation?.readOnly, true);
  assert.equal(controller.snapshot().conversation?.terminalState, "success");
  assert.equal(controller.snapshot().selectorsLocked, false);
  assert.equal(controller.snapshot().successorRequired, true);
  await controller.handle({ type: "userPrompt", prompt: "continue legacy with current defaults" });
  assert.deepEqual(backend.starts.at(-1)?.continuation, { session_id: "legacy-session", agent_run_id: "legacy-run" });
  assert.equal(controller.snapshot().conversation?.agentRunId, "legacy-successor");
});

test("daemon coming up auto-reloads capabilities on the observed poll (no manual refresh)", async () => {
  const backend = new Backend();
  let daemonDown = true;
  const factory = (callbacks: SessionClientCallbacks): SessionPort => {
    const session = backend.factory(callbacks);
    const live = session.capabilities.bind(session);
    session.capabilities = () =>
      daemonDown ? Promise.reject(new Error("no control.token (daemon not running?)")) : live();
    return session;
  };
  const controller = new ConversationController(new MemoryMemento(), factory, prompts());
  await controller.initialize();
  const renderer = new Renderer("a");
  controller.attach(renderer);
  assert.equal(renderer.snapshot?.banner?.code, "DAEMON_UNREACHABLE");
  assert.equal(renderer.snapshot?.capabilities.length, 0);

  daemonDown = false; // the user clicked Start Daemon; the daemon now answers
  await controller.refreshObserved(); // the extension's poll tick
  assert.equal(renderer.snapshot?.banner, undefined);
  assert.ok((renderer.snapshot?.capabilities.length ?? 0) > 0, "selectors fill themselves after recovery");
  controller.dispose();
});

test("daemon-restart continuation: banner + composer stay usable, the turn rebinds to the new linked leg", async () => {
  const backend = new Backend();
  let turnResponse: Record<string, unknown> = { status: "OK" };
  const factory = (callbacks: SessionClientCallbacks): SessionPort => {
    const session = backend.factory(callbacks);
    session.turn = (prompt: string) => {
      backend.turns.push(prompt);
      return Promise.resolve(turnResponse);
    };
    return session;
  };
  const controller = new ConversationController(new MemoryMemento(), factory, prompts());
  await controller.initialize();
  const renderer = new Renderer("a");
  controller.attach(renderer);
  await controller.handle({ type: "userPrompt", prompt: "first" }, "a");
  backend.emit([chat(1, "user", "first"), chat(2, "assistant", "one")], "idle");

  // The daemon dies; on reconnect the pump replays the orphan-sweep finalization.
  backend.emit(
    [{ sequence_no: 3, event_kind: "finalization", marker: "close_fail",
       code: "ORPHAN_SWEEP_FINALIZED", summary: "unrelated terminal summary" }],
    "terminal",
  );
  const restarted = renderer.snapshot!;
  assert.equal(restarted.banner?.code, "DAEMON_RESTART");
  assert.match(restarted.banner?.message ?? "", /send a message to continue/i);
  assert.equal(restarted.conversation?.state, "terminal");
  assert.equal(restarted.conversation?.resumable, true);
  assert.equal(restarted.conversation?.readOnly, false, "composer must stay usable");
  const oldRunId = restarted.conversation!.agentRunId;
  const clientsBefore = backend.clients;

  // The next send resumes: the daemon answers with a NEW linked leg id; the controller rebinds.
  turnResponse = { status: "OK", session_id: "session-1", agent_run_id: "run-2-resumed", resumed_from: oldRunId, turn_state: "running" };
  await controller.handle({ type: "userPrompt", prompt: "again" }, "a");
  const resumed = renderer.snapshot!;
  assert.equal(resumed.conversation?.agentRunId, "run-2-resumed");
  assert.equal(resumed.conversation?.state, "running");
  assert.ok(!resumed.conversation?.resumable);
  assert.notEqual(resumed.banner?.code, "DAEMON_RESTART");
  assert.equal(backend.clients, clientsBefore + 1, "a fresh client binds the new leg");
  assert.deepEqual(backend.resumes.at(-1), ["run-2-resumed", "session-1"]);
  // Leg-1 transcript is retained in the live view across the rebind.
  assert.deepEqual(
    resumed.transcript.map((entry) => [entry.role, entry.text]),
    [["user", "first"], ["assistant", "one"]],
  );
  controller.dispose();
});

test("legacy row: the daemon's resumable=false verdict beats the event heuristic (no false continue invite)", async () => {
  const backend = new Backend();
  backend.listResponses.set("driven", {
    status: "OK",
    sessions: [{
      session_id: "session-legacy",
      engine: "claude",
      controller: "driven",
      latest_run_id: "run-legacy",
      resumable: false,
      latest_run_state: "terminal",
      latest_terminal_state: "failure",
      runs: [{
        id: "run-legacy", terminal: true, terminal_state: "failure", turn_state: "terminal",
        profile: { model: "opus", permission_mode: "ask", auth_mode: "subscription" },
      }],
    }],
  });
  const memento = new MemoryMemento();
  await memento.update(RUN_CURSORS_KEY, { session_id: "session-legacy", agent_run_id: "run-legacy" });
  const controller = new ConversationController(memento, backend.factory, prompts());
  await controller.initialize();
  const renderer = new Renderer("a");
  controller.attach(renderer);
  const restored = renderer.snapshot!;
  assert.equal(restored.conversation?.engine, "claude", "engine restores from daemon metadata");
  assert.equal(restored.conversation?.resumable, false);
  assert.equal(restored.conversation?.readOnly, true);
  // Legacy prose alone is not an orphan-sweep signal and must not flip resumability back on.
  backend.emit(
    [{ sequence_no: 1, event_kind: "finalization", marker: "close_fail",
       summary: "orphan-sweep force-finalize: owning daemon dead" }],
    "terminal",
  );
  const after = renderer.snapshot!;
  assert.equal(after.conversation?.resumable, false);
  assert.equal(after.conversation?.readOnly, true);
  assert.notEqual(after.banner?.code, "DAEMON_RESTART");
  controller.dispose();
});
