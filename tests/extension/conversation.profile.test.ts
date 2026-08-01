import assert from "node:assert/strict";
import { test } from "node:test";

import { ConversationController, RUN_CURSORS_KEY } from "../../extension/src/conversationController";
import { Backend, chat, claudeCapability, directTarget, fileContext, localCapability, MemoryMemento, platformCapability, prompts } from "./conversationControllerHelpers";

test("New Conversation is denied while running and closes an idle run before resetting", async () => {
  const backend = new Backend();
  backend.capabilitiesResponse = {
    status: "OK",
    engines: [localCapability()],
    provider_targets: [directTarget("ollama", "local_llm", { label: "Ollama", transport_id: "ollama" })],
  };
  let confirmations = 0;
  const controller = new ConversationController(
    new MemoryMemento(),
    backend.factory,
    prompts({ confirmNewConversation: async () => (confirmations += 1) > 0 }),
  );
  await controller.initialize();
  await controller.handle({
    type: "profileChange", engine: "local_llm", targetId: "ollama",
    profile: { platform: "ollama", model: "qwen", permission_mode: "plan", auth_mode: "none" },
  });
  assert.equal(controller.snapshot().selectedProviderTargetId, "ollama");
  await controller.handle({ type: "userPrompt", prompt: "first" });
  await controller.handle({ type: "newConversation" });
  assert.equal(backend.closes, 0);
  assert.equal(confirmations, 0);

  backend.emit([chat(1, "user", "first")]);
  await controller.handle({ type: "newConversation" });
  assert.equal(backend.closes, 1);
  assert.equal(confirmations, 1);
  assert.equal(controller.snapshot().conversation, null);
  assert.equal(backend.clients, 2);
  assert.equal(controller.snapshot().selectedProviderTargetId, undefined, "a new conversation requires a fresh explicit Service choice");
  assert.equal(controller.snapshot().composerControls?.controls.service.selectedValue, undefined);
  assert.equal(controller.snapshot().composerControls?.controls.model.enabled, false, "Model remains disabled until Service is selected");
  assert.equal(controller.snapshot().composerControls?.selectionSummary.text, "Selected:");
});

test("Full mode gets a fresh host confirmation and is never persisted", async () => {
  const memory = new MemoryMemento();
  const backend = new Backend();
  let confirmations = 0;
  const controller = new ConversationController(
    memory,
    backend.factory,
    prompts({ confirmFull: async () => (confirmations += 1) > 0 }),
  );
  await controller.initialize();
  await controller.handle({
    type: "profileChange",
    engine: "local_llm",
    profile: { model: "qwen", permission_mode: "full", auth_mode: "none" },
  });
  await controller.handle({ type: "userPrompt", prompt: "go" });

  assert.equal(confirmations, 1);
  assert.equal(backend.starts[0].full_opt_in, true);
  const persisted = memory.values.get(RUN_CURSORS_KEY) as Record<string, unknown>;
  assert.equal(Object.hasOwn(persisted, "full"), false);

  backend.emit([chat(1, "user", "go")]);
  await controller.handle({ type: "newConversation" });
  await controller.handle({
    type: "profileChange",
    engine: "local_llm",
    profile: { model: "qwen", permission_mode: "full", auth_mode: "none" },
  });
  await controller.handle({ type: "userPrompt", prompt: "go again" });
  assert.equal(confirmations, 2);
  assert.equal(backend.starts.length, 2);
  assert.equal(backend.starts[1].full_opt_in, true);
});

test("blank local model is denied before start and preserves the complete composer envelope", async () => {
  const backend = new Backend();
  backend.capabilitiesResponse = { status: "OK", engines: [localCapability({ models: [], default_model: undefined, availability: { state: "degraded" }, features: { governed_context: true } })] };
  const controller = new ConversationController(new MemoryMemento(), backend.factory, prompts());
  await controller.initialize();
  assert.equal(controller.addContext(fileContext()), true);
  await controller.handle({ type: "userPrompt", prompt: "summarize this file", requestToken: "missing-model" });
  const snapshot = controller.snapshot();
  assert.equal(backend.starts.length, 0);
  assert.equal(snapshot.banner?.code, "DENIED_MODEL_REQUIRED");
  assert.match(snapshot.banner?.message ?? "", /select or enter a model/i);
  assert.equal(snapshot.settledPromptToken, "missing-model");
  assert.equal(snapshot.acceptedPromptToken, undefined);
  assert.equal(snapshot.contextChips.length, 1, "denial preserves staged context");
  assert.equal(snapshot.conversation, null);
});

test("removed local model is denied against an available catalog before start without consuming context", async () => {
  const backend = new Backend();
  backend.capabilitiesResponse = { status: "OK", engines: [localCapability({ default_model: "installed", models: [{ id: "installed", label: "Installed", reasoning_efforts: [] }], features: { governed_context: true } })] };
  const controller = new ConversationController(new MemoryMemento(), backend.factory, prompts());
  await controller.initialize();
  await controller.handle({ type: "profileChange", engine: "local_llm", profile: { model: "removed", permission_mode: "plan", auth_mode: "none" } });
  assert.equal(controller.addContext(fileContext()), true);
  await controller.handle({ type: "userPrompt", prompt: "summarize this file", requestToken: "stale-local-model" });
  const snapshot = controller.snapshot();
  assert.equal(backend.starts.length, 0);
  assert.equal(snapshot.banner?.code, "DENIED_MODEL_UNAVAILABLE");
  assert.match(snapshot.banner?.message ?? "", /Detect Services/i);
  assert.equal(snapshot.acceptedPromptToken, undefined);
  assert.equal(snapshot.settledPromptToken, "stale-local-model");
  assert.equal(snapshot.contextChips.length, 1);
});

test("platform-aware local starts send only one advertised platform catalog while legacy starts omit platform", async () => {
  const backend = new Backend();
  backend.capabilitiesResponse = { status: "OK", engines: [platformCapability()], workspace_targeting: { available: true, workspace_root: process.cwd() } };
  const controller = new ConversationController(new MemoryMemento(), backend.factory, prompts());
  await controller.initialize();
  assert.deepEqual(controller.snapshot().selectedProfile, { platform: "ollama", permission_mode: "plan", auth_mode: "none" });
  await controller.handle({ type: "profileChange", engine: "local_llm", profile: { platform: "openai_compatible", model: "generic-a", permission_mode: "plan", auth_mode: "none" } });
  assert.deepEqual(controller.snapshot().selectedProfile, { platform: "openai_compatible", model: "generic-a", permission_mode: "plan", auth_mode: "none" });
  await controller.handle({ type: "userPrompt", prompt: "use configured generic local server" });
  assert.deepEqual(backend.starts[0].profile, { platform: "openai_compatible", model: "generic-a", permission_mode: "plan", auth_mode: "none" });
  controller.dispose();

  const legacyBackend = new Backend();
  const legacy = new ConversationController(new MemoryMemento(), legacyBackend.factory, prompts());
  await legacy.initialize();
  await legacy.handle({ type: "profileChange", engine: "local_llm", profile: { platform: "openai_compatible", model: "qwen", permission_mode: "plan", auth_mode: "none" } });
  await legacy.handle({ type: "userPrompt", prompt: "legacy Ollama profile" });
  assert.deepEqual(legacyBackend.starts[0].profile, { model: "qwen", permission_mode: "plan", auth_mode: "none" });
  legacy.dispose();
});

test("durable local platform metadata restores the immutable platform identity", async () => {
  const backend = new Backend();
  backend.capabilitiesResponse = { status: "OK", engines: [platformCapability()] };
  backend.listResponses.set("driven", {
    status: "OK",
    sessions: [{
      session_id: "platform-session", engine: "local_llm", controller: "driven", latest_run_id: "platform-run", resumable: true, latest_run_state: "idle",
      runs: [{ id: "platform-run", terminal: false, turn_state: "idle", profile: { platform: "openai_compatible", model: "generic-a", permission_mode: "plan", auth_mode: "none" } }],
    }],
  });
  backend.eventTerminal.set("platform-run", { terminal: false, turnState: "idle" });
  const memory = new MemoryMemento();
  await memory.update(RUN_CURSORS_KEY, { session_id: "platform-session", agent_run_id: "platform-run" });
  const controller = new ConversationController(memory, backend.factory, prompts());
  await controller.initialize();
  assert.equal(controller.snapshot().selectedEngine, "local_llm");
  assert.deepEqual(controller.snapshot().selectedProfile, { platform: "openai_compatible", model: "generic-a", permission_mode: "plan", auth_mode: "none" });
  assert.equal(controller.snapshot().selectorsLocked, false);
  controller.dispose();
});

test("Profile transfer action stays host-native and replaces controller state only with the returned encrypted-store state", async () => {
  const backend = new Backend();
  backend.capabilitiesResponse = { status: "OK", engines: [claudeCapability()] };
  const original = {
    version: 1 as const,
    mru: { services: ["engine:claude"], modelsByService: {} },
    profiles: [{ id: "profile:work", serviceValue: "engine:claude", name: "Work", authMode: "subscription" as const }],
    selectedProfileByService: { "engine:claude": "profile:work" },
  };
  const imported = {
    ...original,
    profiles: [...original.profiles, { id: "profile:client", serviceValue: "engine:claude", name: "Client", authMode: "subscription" as const }],
  };
  let transferred: unknown;
  let pickedControl: string | undefined;
  let pickedItems: string[] = [];
  const controller = new ConversationController(
    new MemoryMemento(),
    backend.factory,
    prompts(),
    undefined,
    {
      root: { available: true, source: "seeded", kaizenRoot: process.cwd(), workspaceRoot: process.cwd() },
      connection: { state: "connected", changedAt: 1 },
      loadComposerState: async () => original,
      manageComposerProfileTransfer: async (state) => { transferred = state; return imported; },
      pickComposerChoice: async (request) => {
        pickedControl = request.control;
        pickedItems = request.items.map((entry) => entry.value);
        return "profile:client";
      },
    },
  );
  await controller.initialize();
  await controller.handle({
    type: "profileChange",
    engine: "claude",
    profile: { model: "account-model-a", permission_mode: "plan", auth_mode: "subscription" },
  });
  assert.equal(controller.snapshot().composerControls?.controls.profile.actions.some((action) => action.id === "transfer-profiles"), true);
  await controller.handle({ type: "composerAction", action: "transfer-profiles" });
  assert.equal((transferred as typeof original).profiles.length, 1);
  assert.deepEqual(controller.snapshot().composerControls?.controls.profile.options.map((entry) => entry.label), ["Work", "Client"]);
  await controller.handle({ type: "composerMore", control: "profile" });
  assert.equal(pickedControl, "profile");
  assert.deepEqual(pickedItems, ["profile:work", "profile:client"]);
  assert.equal(controller.snapshot().composerControls?.controls.profile.selectedValue, "profile:client", "same-auth Profile identity still becomes current");
  assert.equal(controller.snapshot().composerControls?.controls.profile.selectedLabel, "Client");
  controller.dispose();
});
