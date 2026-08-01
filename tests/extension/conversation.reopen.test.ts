import assert from "node:assert/strict";
import { test } from "node:test";

import { ConversationController, RUN_CURSORS_KEY, SessionPort } from "../../extension/src/conversationController";
import type { SessionClientCallbacks } from "../../extension/src/sessionClient";
import { Backend, chat, claudeCapability, directTarget, localCapability, MemoryMemento, prompts, Renderer } from "./conversationControllerHelpers";

test("reopened driven conversation stages any advertised profile and starts one lineage-linked successor", async () => {
  const memory = new MemoryMemento();
  await memory.update(RUN_CURSORS_KEY, { session_id: "session-switch", agent_run_id: "run-local" });
  const backend = new Backend();
  backend.capabilitiesResponse = { status: "OK", engines: [localCapability(), claudeCapability()], workspace_targeting: { available: true, workspace_root: process.cwd() } };
  backend.listResponse = {
    status: "OK",
    sessions: [{
      session_id: "session-switch", controller: "driven", engine: "local_llm", latest_run_id: "run-local",
      latest_run_state: "idle", resumable: false,
      runs: [{ id: "run-local", engine: "local_llm", terminal: false, turn_state: "idle", profile: { model: "qwen", permission_mode: "plan", auth_mode: "none" } }],
    }],
  };
  let fullConfirmations = 0;
  backend.startResponse = {
    status: "OK", session_id: "session-switch", agent_run_id: "run-claude", resumed_from: "run-local",
    engine: "claude", profile: { model: "account-model-b", reasoning_effort: "max", max_turns: 16, permission_mode: "full", auth_mode: "subscription" },
    profile_hash: "hash-claude", workspace_root: process.cwd(), transcript_seeded: true,
  };
  const controller = new ConversationController(memory, backend.factory, prompts({ confirmFull: async () => { fullConfirmations += 1; return true; } }));
  await controller.initialize();
  assert.equal(controller.snapshot().selectorsLocked, false);
  await controller.handle({
    type: "profileChange", engine: "claude",
    profile: { model: "account-model-b", reasoning_effort: "max", max_turns: 16, permission_mode: "full", auth_mode: "subscription" },
  });
  await controller.handle({ type: "userPrompt", prompt: "continue with Claude" });
  assert.deepEqual(backend.starts.at(-1)?.continuation, { session_id: "session-switch", agent_run_id: "run-local" });
  assert.equal(backend.starts.at(-1)?.full_opt_in, true);
  assert.equal(fullConfirmations, 1);
  assert.equal(backend.turns.length, 0);
  assert.equal(controller.snapshot().conversation?.sessionId, "session-switch");
  assert.equal(controller.snapshot().conversation?.agentRunId, "run-claude");
  assert.equal(controller.snapshot().conversation?.engine, "claude");
  assert.equal(controller.snapshot().selectedProfile.model, "account-model-b");
  controller.dispose();
});

test("reopened C7 history restores the exact Codex and Claude provider surface from the run profile", async () => {
  const cases = [
    {
      engine: "codex",
      capability: localCapability({ id: "codex", label: "Codex", models: [{ id: "codex-model", label: "Codex model", reasoning_efforts: [] }], default_model: "codex-model" }),
      model: "codex-model",
      authMode: "none",
      selectedTarget: directTarget("codex_extension", "codex", { transport_id: "codex-vscode" }),
      siblingTarget: directTarget("codex_cli", "codex", { transport_id: "codex-cli" }),
    },
    {
      engine: "claude",
      capability: claudeCapability(),
      model: "account-model-a",
      authMode: "subscription",
      selectedTarget: directTarget("claude_code_extension", "claude", { transport_id: "claude-vscode" }),
      siblingTarget: directTarget("claude_cli", "claude", { transport_id: "claude-cli" }),
    },
  ] as const;
  for (const entry of cases) {
    const sessionId = `session-${entry.engine}`;
    const runId = `run-${entry.engine}`;
    const memory = new MemoryMemento();
    await memory.update(RUN_CURSORS_KEY, { session_id: sessionId, agent_run_id: runId });
    const backend = new Backend();
    backend.capabilitiesResponse = {
      status: "OK",
      engines: [entry.capability],
      provider_targets: [entry.siblingTarget, entry.selectedTarget],
      workspace_targeting: { available: true, workspace_root: process.cwd() },
    };
    backend.listResponse = {
      status: "OK",
      sessions: [{
        session_id: sessionId,
        controller: "driven",
        engine: entry.engine,
        latest_run_id: runId,
        latest_run_state: "idle",
        resumable: false,
        runs: [{
          id: runId,
          engine: entry.engine,
          terminal: false,
          turn_state: "idle",
          profile: {
            provider_target_id: entry.selectedTarget.id,
            model: entry.model,
            permission_mode: "plan",
            auth_mode: entry.authMode,
          },
        }],
      }],
    };
    const controller = new ConversationController(memory, backend.factory, prompts());
    await controller.initialize();
    assert.equal(controller.snapshot().selectedProviderTargetId, entry.selectedTarget.id);
    assert.equal(controller.snapshot().conversation?.providerTargetId, entry.selectedTarget.id);
    controller.dispose();
  }
});

test("terminal nonresumable driven history starts a same-profile successor without requiring a selector change", async () => {
  const memory = new MemoryMemento();
  await memory.update(RUN_CURSORS_KEY, { session_id: "session-terminal", agent_run_id: "run-terminal" });
  const backend = new Backend();
  backend.listResponse = {
    status: "OK",
    sessions: [{
      session_id: "session-terminal", controller: "driven", engine: "local_llm", latest_run_id: "run-terminal",
      latest_run_state: "terminal", latest_terminal_state: "failure", resumable: false,
      runs: [{ id: "run-terminal", engine: "local_llm", terminal: true, terminal_state: "failure", turn_state: "terminal", profile: { model: "qwen", permission_mode: "plan", auth_mode: "none" } }],
    }],
  };
  backend.startResponse = {
    status: "OK", session_id: "session-terminal", agent_run_id: "run-successor", resumed_from: "run-terminal",
    engine: "local_llm", profile: { model: "qwen", permission_mode: "plan", auth_mode: "none" },
    profile_hash: "hash-successor", workspace_root: process.cwd(), transcript_seeded: true,
  };
  const controller = new ConversationController(memory, backend.factory, prompts());
  await controller.initialize();
  assert.equal(controller.snapshot().successorRequired, true);
  await controller.handle({ type: "userPrompt", prompt: "continue with the same profile" });
  assert.deepEqual(backend.starts.at(-1)?.continuation, { session_id: "session-terminal", agent_run_id: "run-terminal" });
  assert.equal(backend.turns.length, 0);
  assert.equal(controller.snapshot().conversation?.agentRunId, "run-successor");
  controller.dispose();
});

test("post-record successor startup failure rebinds the failed latest leg so retry cannot target a stale predecessor", async () => {
  const memory = new MemoryMemento();
  await memory.update(RUN_CURSORS_KEY, { session_id: "session-edge", agent_run_id: "run-old" });
  const backend = new Backend();
  backend.listResponse = {
    status: "OK",
    sessions: [{
      session_id: "session-edge", controller: "driven", engine: "local_llm", latest_run_id: "run-old", latest_run_state: "idle", resumable: false,
      runs: [{ id: "run-old", engine: "local_llm", terminal: false, turn_state: "idle", profile: { model: "qwen", permission_mode: "plan", auth_mode: "none" } }],
    }],
  };
  backend.startResponse = {
    status: "ERROR", code: "ERROR_SESSION_START", session_id: "session-edge", agent_run_id: "run-old", resumed_from: "run-old",
    engine: "local_llm", profile_hash: "failed-hash",
  };
  const controller = new ConversationController(memory, backend.factory, prompts());
  await controller.initialize();
  await controller.handle({ type: "profileChange", engine: "local_llm", profile: { model: "qwen", permission_mode: "ask", auth_mode: "none" } });
  await controller.handle({ type: "userPrompt", prompt: "unproven echoed predecessor" });
  assert.equal(controller.snapshot().conversation?.agentRunId, "run-old");
  assert.equal(controller.snapshot().conversation?.state, "idle");
  assert.equal(backend.resumes.length, 1, "the initial history attachment is the only predecessor bind");

  backend.startResponse = {
    status: "ERROR", code: "ERROR_SESSION_START", session_id: "session-edge", agent_run_id: "run-failed", resumed_from: "run-old",
    engine: "local_llm", profile_hash: "failed-hash",
  };
  await controller.handle({ type: "userPrompt", prompt: "first successor attempt" });
  assert.equal(controller.snapshot().conversation?.agentRunId, "run-failed");
  assert.equal(controller.snapshot().conversation?.state, "terminal");
  assert.equal(controller.snapshot().successorRequired, true);
  assert.deepEqual(backend.resumes.at(-1), ["run-failed", "session-edge"]);

  backend.startResponse = {
    status: "OK", session_id: "session-edge", agent_run_id: "run-retry", resumed_from: "run-failed",
    engine: "local_llm", profile: { model: "qwen", permission_mode: "ask", auth_mode: "none" },
    profile_hash: "retry-hash", workspace_root: process.cwd(), transcript_seeded: true,
  };
  await controller.handle({ type: "userPrompt", prompt: "retry latest" });
  assert.deepEqual(backend.starts.at(-1)?.continuation, { session_id: "session-edge", agent_run_id: "run-failed" });
  assert.equal(controller.snapshot().conversation?.agentRunId, "run-retry");
  controller.dispose();
});

test("running profile selection survives a late current-leg profile event and applies only after that turn", async () => {
  const backend = new Backend();
  backend.capabilitiesResponse = { status: "OK", engines: [localCapability(), claudeCapability()], workspace_targeting: { available: true, workspace_root: process.cwd() } };
  const controller = new ConversationController(new MemoryMemento(), backend.factory, prompts());
  await controller.initialize();
  await controller.handle({ type: "userPrompt", prompt: "local in flight" });
  await controller.handle({
    type: "profileChange", engine: "claude",
    profile: { model: "account-model-a", reasoning_effort: "high", max_turns: 8, permission_mode: "plan", auth_mode: "subscription" },
  });
  backend.callbacks.at(-1)?.onEvents?.([{
    sequence_no: 1, event_kind: "profile", marker: "point",
    body: JSON.stringify({ effective: { model: "qwen", permission_mode: "plan", auth_mode: "none" }, profile_hash: "old" }),
  }], 1);
  assert.equal(controller.snapshot().selectedEngine, "claude");
  assert.equal(controller.snapshot().selectedProfile.model, "account-model-a");
  assert.equal(backend.starts.length, 1, "the in-flight local run remains frozen");
  controller.dispose();
});

test("capability refresh never silently retargets a staged provider that disappears", async () => {
  const backend = new Backend();
  backend.capabilitiesResponse = { status: "OK", engines: [localCapability(), claudeCapability()], workspace_targeting: { available: true, workspace_root: process.cwd() } };
  const controller = new ConversationController(new MemoryMemento(), backend.factory, prompts());
  await controller.initialize();
  await controller.handle({ type: "userPrompt", prompt: "local" });
  backend.emit([chat(1, "user", "local")], "idle");
  await controller.handle({
    type: "profileChange", engine: "claude",
    profile: { model: "account-model-b", reasoning_effort: "max", max_turns: 16, permission_mode: "ask", auth_mode: "subscription" },
  });
  backend.capabilitiesResponse = { status: "OK", engines: [localCapability()], workspace_targeting: { available: true, workspace_root: process.cwd() } };
  await controller.handle({ type: "refreshCapabilities" });
  assert.equal(controller.snapshot().selectedEngine, "claude");
  assert.equal(controller.snapshot().selectedProfile.model, "account-model-b");
  const retained = controller.snapshot().capabilities.find((entry) => entry.id === "claude");
  assert.equal(retained?.drivable, false);
  assert.equal(retained?.availability.code, "DENIED_ENGINE_UNAVAILABLE");
  await controller.handle({ type: "userPrompt", prompt: "must fail without closing local" });
  assert.equal(controller.snapshot().banner?.code, "DENIED_ENGINE_UNAVAILABLE");
  assert.equal(backend.starts.length, 1);
  assert.equal(backend.closes, 0);
  controller.dispose();
});

test("degraded restoration (daemon down at activation) heals on the first successful poll", async () => {
  for (const healedState of ["idle", "running"] as const) {
    const backend = new Backend();
    let daemonDown = true;
    backend.listResponses.set("driven", {
      status: "OK",
      sessions: [{
        session_id: `session-${healedState}`,
        engine: "claude",
        controller: "driven",
        latest_run_id: `run-${healedState}`,
        resumable: true,
        latest_run_state: healedState,
        runs: [{
          id: `run-${healedState}`, terminal: false, turn_state: healedState,
          profile: { model: "opus", permission_mode: "ask", auth_mode: "subscription" },
        }],
      }],
    });
    const factory = (callbacks: SessionClientCallbacks): SessionPort => {
      const session = backend.factory(callbacks);
      const live = session.list.bind(session);
      session.list = (args?: { controller?: "driven" | "observed"; limit?: number }) =>
        daemonDown ? Promise.reject(new Error("no control.token (daemon not running?)")) : live(args);
      return session;
    };
    const memento = new MemoryMemento();
    await memento.update(RUN_CURSORS_KEY, { session_id: `session-${healedState}`, agent_run_id: `run-${healedState}` });
    const controller = new ConversationController(memento, factory, prompts());
    await controller.initialize();
    const renderer = new Renderer(healedState);
    controller.attach(renderer);
    assert.notEqual(renderer.snapshot?.conversation?.engine, "claude");
    assert.equal(renderer.snapshot?.conversation?.state, "idle", "degraded restore must not claim a running turn");
    assert.equal(renderer.snapshot?.conversation?.readOnly, true, "degraded restore is fail-closed until metadata heals");

    daemonDown = false;
    await controller.refreshObserved();
    const healed = renderer.snapshot!;
    assert.equal(healed.conversation?.engine, "claude");
    assert.equal(healed.selectedEngine, "claude");
    assert.equal(healed.selectedProfile.model, "opus");
    assert.equal(healed.conversation?.state, healedState);
    assert.equal(healed.conversation?.resumable, true);
    assert.equal(healed.conversation?.readOnly, false);
    controller.dispose();
  }
});

test("continue-previous dropdown lists driven conversations and attaches the selected one", async () => {
  const backend = new Backend();
  backend.listResponses.set("driven", {
    status: "OK",
    sessions: [
      {
        session_id: "session-new", latest_run_id: "run-new", engine: "local_llm", controller: "driven",
        created_at: "2026-07-11T10:00:00+00:00", resumable: true,
        profile: { requested_model: "qwen", permission_mode: "plan", auth_mode: "none" },
        latest_run_state: "terminal", latest_terminal_state: "success",
        runs: [{ id: "run-new", terminal: true, terminal_state: "success", turn_state: "terminal",
                 profile: { model: "qwen", permission_mode: "plan", auth_mode: "none" } }],
      },
      {
        session_id: "session-old", latest_run_id: "run-old", engine: "claude", controller: "driven",
        created_at: "2026-07-11T02:31:00+00:00", resumable: true,
        profile: { requested_model: "opus", permission_mode: "ask", auth_mode: "subscription" },
        latest_run_state: "terminal", latest_terminal_state: "failure",
        runs: [{ id: "run-old", terminal: true, terminal_state: "failure", turn_state: "terminal",
                 profile: { model: "opus", permission_mode: "ask", auth_mode: "subscription" } }],
      },
    ],
  });
  const controller = new ConversationController(new MemoryMemento(), backend.factory, prompts());
  await controller.initialize();
  const renderer = new Renderer("a");
  controller.attach(renderer);
  await controller.refreshObserved();
  const listed = renderer.snapshot!.conversations;
  assert.equal(listed.length, 2);
  assert.match(listed[1].label, /claude · opus · 07-11 02:31/);

  await controller.handle({ type: "conversationSelect", sessionId: "session-old", agentRunId: "run-old" }, "a");
  const attached = renderer.snapshot!;
  assert.equal(attached.conversation?.sessionId, "session-old");
  assert.equal(attached.conversation?.agentRunId, "run-old");
  assert.equal(attached.conversation?.engine, "claude");
  assert.equal(attached.selectedProfile.model, "opus");
  assert.equal(attached.conversation?.resumable, true);
  assert.equal(attached.conversation?.readOnly, false);
  assert.deepEqual(backend.resumes.at(-1), ["run-old", "session-old"]);
  assert.ok(attached.conversations.find((entry) => entry.sessionId === "session-old")?.active);
  controller.dispose();
});

test("exact trimmed workflows opens same-tab diagnostics while prose containing it reaches the provider", async () => {
  const backend = new Backend();
  const controller = new ConversationController(new MemoryMemento(), backend.factory, prompts());
  await controller.initialize();
  const renderer = new Renderer("workflow-tab");
  controller.attach(renderer);

  await controller.handle({ type: "userPrompt", prompt: "  /workflows  ", requestToken: "workflow-token" });
  assert.equal(renderer.snapshot?.view.screen, "workflows");
  assert.equal(renderer.snapshot?.settledPromptToken, "workflow-token");
  assert.equal(renderer.snapshot?.workflows.available, false);
  assert.equal(backend.starts.length, 0);
  assert.equal(backend.turns.length, 0);

  await controller.handle({ type: "userPrompt", prompt: "Please explain /workflows in prose." });
  assert.equal(backend.starts.length, 1);
  assert.equal(backend.starts[0].prompt, "Please explain /workflows in prose.");
  controller.dispose();
});
