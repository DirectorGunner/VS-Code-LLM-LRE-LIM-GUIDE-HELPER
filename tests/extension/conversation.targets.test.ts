import assert from "node:assert/strict";
import { test } from "node:test";

import { ConversationController } from "../../extension/src/conversationController";
import type { EngineCapability, ProviderTargetCapability } from "../../extension/src/sessionClient";
import { Backend, claudeCapability, directTarget, localCapability, MemoryMemento, platformCapability, prompts } from "./conversationControllerHelpers";

test("direct provider targets remain seven separate surface choices without implicit selection", async () => {
  const backend = new Backend();
  const local = platformCapability();
  const codex = localCapability({ id: "codex", label: "Codex", models: [{ id: "codex-model", label: "Codex model", reasoning_efforts: [] }], default_model: "codex-model" });
  const claude = claudeCapability();
  backend.capabilitiesResponse = {
    status: "OK",
    engines: [codex, claude, local],
    provider_targets: [
      directTarget("codex_extension", "codex", { label: "Codex Extension", transport_id: "codex-vscode", models: [], default_model: undefined, drivable: false }),
      directTarget("claude_code_extension", "claude", { label: "Claude Code Extension", transport_id: "claude-vscode", models: [], default_model: undefined, drivable: false }),
      directTarget("codex_cli", "codex", { label: "Codex CLI", transport_id: "codex-cli", models: codex.models, default_model: "codex-model" }),
      directTarget("claude_cli", "claude", { label: "Claude CLI", transport_id: "claude-cli", models: claude.models, default_model: claude.models[0]?.id }),
      directTarget("ollama", "local_llm", { label: "Ollama", transport_id: "ollama", models: local.platforms?.[0]?.models ?? [], default_model: undefined }),
      directTarget("llama_cpp", "local_llm", { label: "llama.cpp", transport_id: "llama-cpp", models: local.platforms?.[1]?.models ?? [], default_model: undefined }),
      directTarget("transformers", "local_llm", { label: "Transformers", transport_id: "transformers", models: [], default_model: undefined, drivable: false, availability: { state: "unavailable" } }),
    ],
  };
  const controller = new ConversationController(new MemoryMemento(), backend.factory, prompts());
  await controller.initialize();
  assert.deepEqual(controller.snapshot().providerTargets?.map((target) => target.id), [
    "codex_extension", "claude_code_extension", "codex_cli", "claude_cli", "ollama", "llama_cpp", "transformers",
  ]);
  assert.equal(controller.snapshot().selectedProviderTargetId, undefined, "producer order never becomes selection authority");
  assert.equal(controller.snapshot().selectedProfile.model, undefined);
  assert.deepEqual(new Set(controller.snapshot().composerControls?.controls.service.options.map((option) => option.value)), new Set([
    "target:codex_extension", "target:claude_code_extension", "target:codex_cli", "target:claude_cli",
    "target:ollama", "target:llama_cpp", "target:transformers",
  ]));
  assert.equal(controller.snapshot().composerControls?.controls.service.enabled, true);
  controller.dispose();
});

test("unavailable persisted models route only validated recovery metadata to the host", async () => {
  const backend = new Backend();
  const capability = platformCapability();
  const model = {
    id: "owner/chat", label: "owner/chat", reasoning_efforts: [],
    storage_kind: "huggingface_snapshot" as const, runtime_ids: ["transformers" as const],
    locations: ["D:/dev/models/hub/models--owner--chat/snapshots/fixture"], source_ref: "owner/chat",
    checked_at: "2026-07-24T00:00:00+00:00", compatibility: "chat" as const,
    availability: { state: "unavailable" as const, code: "DENIED_MODEL_ASSET_MISSING", message: "snapshot missing" },
  };
  backend.capabilitiesResponse = {
    status: "OK", engines: [capability],
    provider_targets: [directTarget("transformers", "local_llm", {
      label: "Transformers", transport_id: "transformers", availability: { state: "unavailable" },
      observation: { state: "unavailable" }, drivable: false, models: [model], default_model: undefined,
    })],
  };
  const recovered: unknown[] = [];
  const controller = new ConversationController(
    new MemoryMemento(), backend.factory, prompts(), undefined,
    {
      root: { available: true, source: "seeded", workspaceRoot: process.cwd() },
      connection: { state: "stopped", changedAt: 0 },
      recoverModel: async (request) => { recovered.push(request); return false; },
    },
  );
  await controller.initialize();
  await controller.handle({
    type: "profileChange", engine: "local_llm", targetId: "transformers",
    profile: { platform: "transformers", model: model.id, permission_mode: "plan", auth_mode: "none" },
  });
  await controller.handle({ type: "modelRecovery", action: "relink", targetId: "transformers", modelId: model.id });
  assert.equal(recovered.length, 1);
  assert.deepEqual(JSON.parse(JSON.stringify(recovered[0])), { action: "relink", targetId: "transformers", model });
  await controller.handle({ type: "modelRecovery", action: "delete", targetId: "transformers", modelId: "invented" });
  assert.equal(recovered.length, 1, "fabricated model ids never reach the native host callback");
  assert.equal(controller.snapshot().banner?.code, "DENIED_MODEL_RECOVERY_TARGET");
  controller.dispose();
});

test("selected direct target reaches initial and successor starts as provider_target_id", async () => {
  const backend = new Backend();
  const codex = localCapability({ id: "codex", label: "Codex", models: [{ id: "codex-model", label: "Codex model", reasoning_efforts: [] }], default_model: "codex-model" });
  const targets = [
    directTarget("codex_cli", "codex", { label: "Codex CLI", transport_id: "codex-cli", models: codex.models, default_model: "codex-model" }),
    directTarget("codex_extension", "codex", { label: "Codex Extension", transport_id: "codex-vscode", models: codex.models, default_model: "codex-model" }),
  ];
  backend.capabilitiesResponse = { status: "OK", engines: [codex], provider_targets: targets, workspace_targeting: { available: true, workspace_root: process.cwd() } };
  const controller = new ConversationController(new MemoryMemento(), backend.factory, prompts());
  await controller.initialize();
  await controller.handle({ type: "profileChange", engine: "codex", targetId: "codex_cli", profile: { model: "codex-model", permission_mode: "plan", auth_mode: "none" } });
  await controller.handle({ type: "userPrompt", prompt: "first" });
  assert.equal(backend.starts[0]?.provider_target_id, "codex_cli");
  assert.equal(controller.snapshot().conversation?.providerTargetId, "codex_cli");

  backend.callbacks.at(-1)?.onTerminal?.("success");
  await controller.handle({ type: "profileChange", engine: "codex", targetId: "codex_extension", profile: { model: "codex-model", permission_mode: "plan", auth_mode: "none" } });
  backend.startResponse = {
    status: "OK",
    session_id: "session-1",
    agent_run_id: "run-2",
    resumed_from: "run-1",
    engine: "codex",
    provider_target_id: "codex_extension",
    profile: { model: "codex-model", permission_mode: "plan", auth_mode: "none" },
    profile_hash: "hash-2",
    workspace_root: process.cwd(),
  };
  await controller.handle({ type: "userPrompt", prompt: "successor" });
  assert.equal(backend.starts[1]?.provider_target_id, "codex_extension");
  assert.deepEqual(backend.starts[1]?.continuation, { session_id: "session-1", agent_run_id: "run-1" });
  assert.equal(controller.snapshot().conversation?.providerTargetId, "codex_extension");
  controller.dispose();
});

test("target-only Codex models and Claude aliases pass host preflight without generic catalog leakage", async () => {
  const cases: Array<{
    capability: EngineCapability;
    target: ProviderTargetCapability;
    engine: string;
    profile: { model: string; max_turns?: number; permission_mode: "plan"; auth_mode: "none" | "subscription" };
  }> = [
    {
      capability: localCapability({
        id: "codex",
        label: "Codex",
        models: [{ id: "generic-codex", label: "Generic Codex", reasoning_efforts: [] }],
        default_model: "generic-codex",
      }),
      target: directTarget("codex_cli", "codex", {
        label: "Codex CLI",
        transport_id: "codex-cli",
        models: [{ id: "target-codex", label: "Target Codex", reasoning_efforts: ["high"] }],
        default_model: "target-codex",
      }),
      engine: "codex",
      profile: { model: "target-codex", permission_mode: "plan", auth_mode: "none" },
    },
    {
      capability: claudeCapability({
        drivable: false,
        availability: { state: "unavailable" },
        runtime: { kind: "claude-agent-sdk", status: "unavailable" },
      }),
      target: directTarget("claude_cli", "claude", {
        label: "Claude CLI",
        transport_id: "claude-cli",
        models: [{ id: "sonnet", label: "sonnet", reasoning_efforts: [] }],
        default_model: "sonnet",
      }),
      engine: "claude",
      profile: { model: "sonnet", max_turns: 8, permission_mode: "plan", auth_mode: "subscription" },
    },
  ];

  for (const entry of cases) {
    const backend = new Backend();
    backend.capabilitiesResponse = {
      status: "OK",
      engines: [entry.capability],
      provider_targets: [entry.target],
      workspace_targeting: { available: true, workspace_root: process.cwd() },
    };
    const controller = new ConversationController(new MemoryMemento(), backend.factory, prompts());
    await controller.initialize();
    await controller.handle({ type: "profileChange", engine: entry.engine, targetId: entry.target.id, profile: entry.profile });
    assert.notEqual(controller.snapshot().banner?.code, "DENIED_MODEL_UNAVAILABLE");
    await controller.handle({ type: "userPrompt", prompt: `start ${entry.target.id}` });
    assert.equal(backend.starts.length, 1);
    assert.equal(backend.starts[0]?.provider_target_id, entry.target.id);
    assert.equal(backend.starts[0]?.profile.model, entry.profile.model);
    controller.dispose();
  }
});

test("Codex provider-default preflight omits the requested model and hydrates the attested effective model", async () => {
  const backend = new Backend();
  const codex = localCapability({
    id: "codex",
    label: "Codex",
    drivable: false,
    availability: { state: "degraded" },
    models: [],
    default_model: undefined,
  });
  backend.capabilitiesResponse = {
    status: "OK",
    engines: [codex],
    provider_targets: [directTarget("codex_cli", "codex", {
      label: "Codex CLI",
      transport_id: "codex-cli",
      provider_default_preflight: true,
      models: [],
      default_model: undefined,
    })],
    workspace_targeting: { available: true, workspace_root: process.cwd() },
  };
  backend.startResponse = {
    status: "OK",
    session_id: "session-codex-default",
    agent_run_id: "run-codex-default",
    engine: "codex",
    provider_target_id: "codex_cli",
    profile: { model: "gpt-effective", permission_mode: "plan", auth_mode: "none" },
    profile_hash: "hash-codex-default",
    workspace_root: process.cwd(),
  };
  const controller = new ConversationController(new MemoryMemento(), backend.factory, prompts());
  await controller.initialize();
  await controller.handle({ type: "profileChange", engine: "codex", targetId: "codex_cli", profile: { permission_mode: "plan", auth_mode: "none" } });
  await controller.handle({ type: "userPrompt", prompt: "resolve before prompt" });
  assert.equal(backend.starts[0]?.provider_target_id, "codex_cli");
  assert.equal(backend.starts[0]?.profile.model, undefined);
  assert.equal(controller.snapshot().selectedProfile.model, "gpt-effective");
  controller.dispose();
});

test("Observe selection settles locally before engine ensure or session start and retains the draft token", async () => {
  const backend = new Backend();
  const claude = claudeCapability();
  backend.capabilitiesResponse = {
    status: "OK",
    engines: [claude],
    provider_targets: [directTarget("claude_code_extension", "claude", {
      label: "Claude Code Extension",
      transport_id: "claude-vscode",
      availability: { state: "unavailable", code: "DENIED_DIRECT_CONTROL_UNAVAILABLE" },
      observation: { state: "partial", message: "Provider-visible capture is available" },
      drivable: false,
      models: [],
      default_model: undefined,
    })],
  };
  let ensureCalls = 0;
  const controller = new ConversationController(
    new MemoryMemento(),
    backend.factory,
    prompts(),
    undefined,
    undefined,
    async () => { ensureCalls += 1; return { ok: true }; },
  );
  await controller.initialize();
  await controller.handle({
    type: "profileChange",
    engine: "claude",
    targetId: "claude_code_extension",
    profile: { permission_mode: "plan", auth_mode: "subscription" },
  });
  await controller.handle({ type: "userPrompt", prompt: "keep this draft", requestToken: "observe-draft" });
  assert.equal(ensureCalls, 0);
  assert.equal(backend.starts.length, 0);
  assert.equal(controller.snapshot().banner?.code, "DENIED_PROVIDER_OBSERVE_ONLY");
  assert.equal(controller.snapshot().settledPromptToken, "observe-draft");
  assert.equal(controller.snapshot().acceptedPromptToken, undefined);
  assert.equal(controller.snapshot().queuedPromptToken, undefined);
  controller.dispose();
});

test("streaming reply attribution stays bound to the active run when a successor profile is staged", async () => {
  const backend = new Backend();
  const capability = platformCapability();
  capability.features = { ...capability.features, streaming: true };
  backend.capabilitiesResponse = { status: "OK", engines: [capability], workspace_targeting: { available: true, workspace_root: process.cwd() } };
  const controller = new ConversationController(new MemoryMemento(), backend.factory, prompts());
  await controller.initialize();
  await controller.handle({ type: "profileChange", engine: "local_llm", profile: { platform: "ollama", model: "ollama-a", permission_mode: "plan", auth_mode: "none" } });
  await controller.handle({ type: "userPrompt", prompt: "stream" });
  backend.callbacks.at(-1)?.onDeltas?.([{ seq: 1, turn_id: "turn-1", text: "partial" }], 1, false);
  await controller.handle({ type: "profileChange", engine: "local_llm", profile: { platform: "openai_compatible", model: "generic-a", permission_mode: "plan", auth_mode: "none" } });
  assert.deepEqual(controller.snapshot().streamingBubble, { turnId: "turn-1", text: "partial", provider: "ollama", model: "ollama-a" });
  assert.equal(controller.snapshot().selectedProfile.platform, "openai_compatible");
  assert.equal(controller.snapshot().selectedProfile.model, "generic-a");
  controller.dispose();
});
