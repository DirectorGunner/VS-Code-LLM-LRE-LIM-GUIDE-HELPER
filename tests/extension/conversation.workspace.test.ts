import assert from "node:assert/strict";
import { test } from "node:test";
import * as path from "node:path";

import { ConversationController, RUN_CURSORS_KEY } from "../../extension/src/conversationController";
import type { StartResult } from "../../extension/src/sessionClient";
import { Backend, chat, fileContext, localCapability, MemoryMemento, prompts, Renderer, rootEnvironment, stagedImage } from "./conversationControllerHelpers";

test("sidebar and popout share one client, reducer, and identical snapshots; detaching one leaves the run alive", async () => {
  const backend = new Backend();
  const controller = new ConversationController(new MemoryMemento(), backend.factory, prompts());
  await controller.initialize();
  const sidebar = new Renderer("sidebar");
  const popout = new Renderer("popout");
  controller.attach(sidebar);
  controller.attach(popout);

  await controller.handle({ type: "userPrompt", prompt: "first" });
  assert.equal(backend.starts.length, 1);
  assert.equal(backend.clients, 1);
  assert.deepEqual(sidebar.snapshot, popout.snapshot);

  backend.emit([chat(1, "user", "first"), chat(2, "assistant", "answer")]);
  assert.deepEqual(sidebar.snapshot?.transcript, popout.snapshot?.transcript);
  assert.equal(sidebar.snapshot?.conversation?.state, "idle");

  const sidebarCount = sidebar.messages.length;
  controller.detach("sidebar");
  await controller.handle({ type: "userPrompt", prompt: "second" });
  assert.deepEqual(backend.turns, ["second"]);
  assert.equal(sidebar.messages.length, sidebarCount);
  assert.ok(popout.messages.length > sidebarCount);
});

test("configured-master blocks legacy or stale daemon bindings before start and preserves composer context", async () => {
  const workspaceRoot = path.join(process.cwd(), "AI", "work", "configured-target");
  for (const workspaceTargeting of [undefined, { available: true as const, workspace_root: path.join(process.cwd(), "AI", "work", "other-target") }]) {
    const backend = new Backend();
    backend.capabilitiesResponse = { status: "OK", engines: [localCapability({ features: { governed_context: true } })], ...(workspaceTargeting ? { workspace_targeting: workspaceTargeting } : {}) };
    const controller = new ConversationController(new MemoryMemento(), backend.factory, prompts(), undefined, rootEnvironment("configured-master", workspaceRoot));
    await controller.initialize();
    assert.equal(controller.addContext(fileContext()), true);
    await controller.handle({ type: "userPrompt", prompt: "inspect", requestToken: "workspace-denial" });
    assert.equal(backend.starts.length, 0);
    assert.equal(controller.snapshot().banner?.code, workspaceTargeting ? "DENIED_WORKSPACE_BINDING_MISMATCH" : "DENIED_WORKSPACE_TARGETING_UNSUPPORTED");
    assert.equal(controller.snapshot().contextChips.length, 1);
    assert.equal(controller.snapshot().pendingPrompt, false);
    controller.dispose();
  }
});

test("configured-master sends only the immutable host workspace and requires its successful echo", async () => {
  const workspaceRoot = path.join(process.cwd(), "AI", "work", "configured-target");
  const backend = new Backend();
  backend.capabilitiesResponse = { status: "OK", engines: [localCapability()], workspace_targeting: { available: true, workspace_root: workspaceRoot } };
  const controller = new ConversationController(new MemoryMemento(), backend.factory, prompts(), undefined, rootEnvironment("configured-master", workspaceRoot));
  await controller.initialize();
  await controller.handle({ type: "userPrompt", prompt: "bound", workspace_root: path.parse(workspaceRoot).root } as unknown as Parameters<ConversationController["handle"]>[0]);
  assert.equal(backend.starts[0].workspace_root, workspaceRoot);
  assert.equal(controller.snapshot().conversation?.sessionId, "session-1");
  controller.dispose();

  const denialCases: Array<{ label: string; response: StartResult; code: string }> = [
    { label: "missing", response: { status: "OK", session_id: "session-missing", agent_run_id: "run-missing" }, code: "DENIED_WORKSPACE_TARGETING_UNSUPPORTED" },
    { label: "mismatch", response: { status: "OK", session_id: "session-mismatch", agent_run_id: "run-mismatch", workspace_root: path.join(process.cwd(), "AI", "work", "other-target") }, code: "DENIED_WORKSPACE_BINDING_MISMATCH" },
  ];
  for (const denialCase of denialCases) {
    const deniedBackend = new Backend();
    deniedBackend.startResponse = denialCase.response;
    deniedBackend.capabilitiesResponse = { status: "OK", engines: [localCapability({ features: { governed_context: true, image_attachments: true } })], workspace_targeting: { available: true, workspace_root: workspaceRoot } };
    const denied = new ConversationController(new MemoryMemento(), deniedBackend.factory, prompts(), undefined, rootEnvironment("configured-master", workspaceRoot));
    const renderer = new Renderer(`configured-${denialCase.label}`);
    await denied.initialize();
    denied.attach(renderer);
    assert.equal(denied.addContext(fileContext()), true);
    assert.equal(denied.addImage(stagedImage()), true);
    const token = `workspace-echo-${denialCase.label}`;
    await denied.handle({ type: "userPrompt", prompt: "must remain retryable", requestToken: token });
    const deniedSnapshot = denied.snapshot();
    assert.deepEqual(deniedBackend.starts[0].context_refs, [fileContext().ref]);
    assert.deepEqual(deniedBackend.starts[0].attachments, [stagedImage().ref]);
    assert.equal(deniedSnapshot.conversation, null);
    assert.equal(deniedSnapshot.banner?.code, denialCase.code);
    assert.equal(deniedSnapshot.contextChips.length, 1);
    assert.equal(deniedSnapshot.imageChips.length, 1);
    assert.equal(deniedSnapshot.pendingPrompt, false);
    assert.equal(deniedSnapshot.settledPromptToken, token);
    assert.equal(deniedSnapshot.acceptedPromptToken, undefined);
    assert.equal(deniedSnapshot.queuedPromptToken, undefined);
    assert.equal(renderer.snapshot?.settledPromptToken, token, "settled-only token re-enables the webview while reconcilePrompt retains its draft");
    assert.equal(deniedBackend.boundStarts, 0);
    assert.deepEqual(deniedBackend.eventCalls, []);
    assert.deepEqual(deniedBackend.resumes, []);
    assert.deepEqual(deniedBackend.turns, []);
    denied.dispose();
  }
});

test("seeded same-root retains the explicit old-daemon start compatibility path", async () => {
  const backend = new Backend();
  backend.echoWorkspaceRoot = false;
  backend.capabilitiesResponse = { status: "OK", engines: [localCapability()] };
  const controller = new ConversationController(new MemoryMemento(), backend.factory, prompts(), undefined, rootEnvironment("seeded", process.cwd()));
  await controller.initialize();
  await controller.handle({ type: "userPrompt", prompt: "legacy seeded" });
  assert.equal(backend.starts[0].workspace_root, process.cwd());
  assert.equal(controller.snapshot().conversation?.sessionId, "session-1");
  controller.dispose();
});

test("reload persists only identifiers/profile hash and replays through one resumed pump", async () => {
  const memory = new MemoryMemento();
  memory.values.set(RUN_CURSORS_KEY, {
    session_id: "session-kept",
    agent_run_id: "run-kept",
    profile_hash: "hash-kept",
  });
  const backend = new Backend();
  backend.listResponses.set("driven", {
    status: "OK",
    sessions: [{ session_id: "session-kept", controller: "driven", latest_run_id: "run-kept", latest_run_state: "idle", runs: [{ id: "run-kept", terminal: false, turn_state: "idle" }] }],
  });
  const controller = new ConversationController(memory, backend.factory, prompts());
  await controller.initialize();
  const renderer = new Renderer("sidebar");
  controller.attach(renderer);

  assert.deepEqual(backend.resumes, [["run-kept", "session-kept"]]);
  assert.equal(renderer.snapshot?.selectorsLocked, false);
  assert.deepEqual(memory.values.get(RUN_CURSORS_KEY), {
    session_id: "session-kept",
    agent_run_id: "run-kept",
    profile_hash: "hash-kept",
  });
  const persisted = memory.values.get(RUN_CURSORS_KEY) as Record<string, unknown>;
  assert.equal(Object.hasOwn(persisted, "transcript"), false);
});
