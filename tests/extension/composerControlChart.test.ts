import assert from "node:assert/strict";
import { test } from "node:test";

import {
  COMPOSER_PROFILE_OTHER_LIMIT,
  COMPOSER_SHORT_LIST_LIMIT,
  addComposerNamedProfile,
  buildComposerControlChart,
  composerFullChoices,
  normalizeComposerState,
  resolveComposerSelection,
  sanitizeComposerProfileName,
} from "../../extension/src/composerControlChart";
import type { CapabilityModelView, EngineCapabilityView } from "../../extension/src/webviewProtocol";

function model(id: string, efforts: string[] = []): CapabilityModelView {
  return {
    id,
    label: id.toUpperCase(),
    reasoning_efforts: efforts,
    supports_adaptive_thinking: false,
    supports_fast_mode: false,
  };
}

function capability(id: string, models: CapabilityModelView[], auth_modes: EngineCapabilityView["auth_modes"]): EngineCapabilityView {
  return {
    id,
    label: id.toUpperCase(),
    drivable: true,
    availability: { state: "available" },
    models,
    default_model: models[0]?.id,
    auth_modes,
    permission_modes: ["plan", "agent"],
    warnings: [],
    features: {
      streaming: true,
      image_attachments: false,
      diff_snapshots: false,
      writer_leasing: false,
      subscription_auth: auth_modes.includes("subscription"),
      controlled_tools: false,
      process_execution: false,
      workflows: false,
      audit_output: false,
    },
    workflowCapabilities: {},
  };
}

test("composer chart is host-owned, current-first, MRU-then-catalog, and bounded to seven", () => {
  const models = Array.from({ length: 10 }, (_, index) => model(`m${index + 1}`, index === 4 ? ["low", "high"] : []));
  const online = capability("online", models, ["subscription", "api-key"]);
  const state = normalizeComposerState({
    mru: { services: ["engine:other", "engine:online"], modelsByService: { "engine:online": ["m9", "m3", "m5", "m2"] } },
    profiles: [{ id: "profile:work", serviceValue: "engine:online", name: "Work", authMode: "subscription" }],
    selectedProfileByService: { "engine:online": "profile:work" },
  });
  const chart = buildComposerControlChart({
    capabilities: [capability("other", [model("other")], ["subscription"]), online],
    providerTargets: [],
    selectedEngine: "online",
    selectedProfile: { model: "m5", reasoning_effort: "high", permission_mode: "plan", auth_mode: "subscription" },
    selectorsLocked: false,
    state,
  });
  assert.deepEqual(chart.rows.primary, ["profile", "service", "runtime", "model", "effort", "files"]);
  assert.deepEqual(chart.rows.secondaryActions, ["permission", "send"]);
  assert.equal(chart.shortListLimit, COMPOSER_SHORT_LIST_LIMIT);
  assert.deepEqual(chart.controls.model.options.map((entry) => entry.value), ["m5", "m9", "m3", "m2", "m1", "m4", "m6"]);
  assert.equal(chart.controls.model.options.length, 7);
  assert.equal(chart.controls.model.hasMore, true);
  assert.equal(chart.controls.service.options[0]?.value, "engine:online");
  assert.equal(chart.controls.profile.applicable, true);
  assert.equal(chart.controls.profile.selectedLabel, "Work");
  assert.deepEqual(chart.selectionSummary.parts, ["Work", "ONLINE", "M5"]);
  assert.equal(chart.selectionSummary.text, "Selected: Work - ONLINE - M5");
  assert.equal(composerFullChoices({
    capabilities: [online], providerTargets: [], selectedEngine: "online",
    selectedProfile: { model: "m5", permission_mode: "plan", auth_mode: "subscription" }, selectorsLocked: false, state,
  }, "model").length, 10);
});

test("direct provider catalogs require an explicit Service without disabling the Service menu", () => {
  const local = capability("local_llm", [model("qwen")], ["none"]);
  const chart = buildComposerControlChart({
    capabilities: [local],
    providerTargets: [{
      id: "ollama", label: "Ollama", engine_id: "local_llm", provider_id: "ollama", transport_id: "ollama",
      detected: true, drivable: true, availability: { state: "available" }, observation: { state: "unavailable" },
      models: [model("qwen")], default_model: "qwen",
    }],
    selectedEngine: "local_llm",
    selectedProfile: { platform: "ollama", model: "qwen", permission_mode: "plan", auth_mode: "none" },
    selectorsLocked: false,
  });
  assert.equal(chart.controls.service.enabled, true, "the Service drop-up remains interactive after discovery");
  assert.equal(chart.controls.service.selectedValue, undefined, "catalog order cannot silently select Ollama");
  assert.equal(chart.controls.model.enabled, false, "Model waits for an explicit Service choice");
  assert.equal(chart.selectionSummary.text, "Selected:");
  assert.deepEqual(chart.selectionSummary.parts, []);
});

test("Model choices come only from the explicitly selected Service", () => {
  const local = capability("local_llm", [model("engine-fallback")], ["none"]);
  const chart = buildComposerControlChart({
    capabilities: [local],
    providerTargets: [
      {
        id: "ollama", label: "Ollama", engine_id: "local_llm", provider_id: "ollama", transport_id: "ollama",
        detected: true, drivable: true, availability: { state: "available" }, observation: { state: "unavailable" },
        models: [model("qwen"), model("vision")], default_model: "qwen",
      },
      {
        id: "llama_cpp", label: "llama.cpp", engine_id: "local_llm", provider_id: "llama_cpp", transport_id: "llama_cpp",
        detected: true, drivable: true, availability: { state: "available" }, observation: { state: "unavailable" },
        models: [model("gguf-only")], default_model: "gguf-only",
      },
    ],
    selectedEngine: "local_llm",
    selectedProviderTargetId: "ollama",
    selectedProfile: { platform: "ollama", model: "qwen", permission_mode: "plan", auth_mode: "none" },
    selectorsLocked: false,
    localRuntimeStates: { ollama: false },
  });
  assert.equal(chart.controls.model.enabled, true);
  assert.deepEqual(chart.controls.model.options.map((entry) => entry.value), ["qwen", "vision"]);
  assert.equal(chart.controls.model.options.some((entry) => entry.value === "gguf-only" || entry.value === "target:llama_cpp"), false);
  assert.equal(chart.selectionSummary.text, "Selected: Local: Ollama - QWEN");
  assert.deepEqual(
    { applicable: chart.controls.runtime.applicable, enabled: chart.controls.runtime.enabled, action: chart.controls.runtime.action, state: chart.controls.runtime.state, platform: chart.controls.runtime.platform },
    { applicable: true, enabled: true, action: "start", state: "stopped", platform: "ollama" },
  );
});

test("selected Service runtime control mirrors Fleet ownership and never offers an unsafe external Stop", () => {
  const local = capability("local_llm", [model("qwen")], ["none"]);
  const base: Parameters<typeof buildComposerControlChart>[0] = {
    capabilities: [local],
    providerTargets: [{
      id: "ollama", label: "Ollama", engine_id: "local_llm", provider_id: "ollama", transport_id: "ollama",
      detected: true, drivable: true, availability: { state: "available" }, observation: { state: "unavailable" },
      models: [model("qwen")], default_model: "qwen",
    }],
    selectedEngine: "local_llm",
    selectedProviderTargetId: "ollama",
    selectedProfile: { platform: "ollama" as const, model: "qwen", permission_mode: "plan" as const, auth_mode: "none" as const },
    selectorsLocked: false,
  };
  const owned = buildComposerControlChart({ ...base, localRuntimeStates: { ollama: "owned" } });
  assert.equal(owned.controls.runtime.action, "stop");
  assert.equal(owned.controls.runtime.enabled, true);
  assert.match(owned.controls.runtime.title, /stop only the runtime terminal it owns/i);

  const external = buildComposerControlChart({ ...base, localRuntimeStates: { ollama: "external" } });
  assert.equal(external.controls.runtime.action, "stop");
  assert.equal(external.controls.runtime.enabled, false);
  assert.match(external.controls.runtime.title, /external endpoint.*will not stop/i);

  const starting = buildComposerControlChart({
    ...base,
    localRuntimeStates: { ollama: false },
    localRuntimeActivity: { platform: "ollama", state: "starting", changedAt: 10 },
  });
  assert.equal(starting.controls.runtime.action, "start");
  assert.equal(starting.controls.runtime.enabled, false);
  assert.equal(starting.controls.runtime.state, "starting");
});

test("Selected status keeps full authority while focusing its compact text on the local Service and model name", () => {
  const modelId = "hf.co/unsloth/Qwen3.5-9B-GGUF:Q4_K_M";
  const selectedModel = { ...model(modelId), label: modelId };
  const local = capability("local_llm", [selectedModel], ["none"]);
  const chart = buildComposerControlChart({
    capabilities: [local],
    providerTargets: [{
      id: "ollama", label: "Ollama (DEVROOT managed)", engine_id: "local_llm", provider_id: "ollama", transport_id: "ollama",
      detected: true, drivable: true, availability: { state: "available" }, observation: { state: "unavailable" },
      models: [selectedModel], default_model: modelId,
    }],
    selectedEngine: "local_llm",
    selectedProviderTargetId: "ollama",
    selectedProfile: { platform: "ollama", model: modelId, permission_mode: "plan", auth_mode: "none" },
    selectorsLocked: false,
  });
  assert.deepEqual(chart.selectionSummary.parts, ["Local: Ollama", "Qwen3.5-9B:Q4_K_M"]);
  assert.equal(chart.selectionSummary.text, "Selected: Local: Ollama - Qwen3.5-9B:Q4_K_M");
  assert.equal(chart.selectionSummary.title, `Selected: Local: Ollama (DEVROOT managed) - ${modelId}`);
});

test("Profile is enabled only for API-key or subscription Services and names are sanitized", () => {
  assert.equal(sanitizeComposerProfileName("  \u202e Work\u0000   Account  "), "Work Account");
  assert.equal(Array.from(sanitizeComposerProfileName("x".repeat(80))).length, 48);
  const empty = normalizeComposerState(undefined);
  const added = addComposerNamedProfile(empty, {
    id: "profile:a",
    serviceValue: "engine:online",
    name: "  Personal   API  ",
    authMode: "api-key",
  });
  assert.equal(added.profile?.name, "Personal API");
  const duplicate = addComposerNamedProfile(added.state, {
    id: "profile:b",
    serviceValue: "engine:online",
    name: "personal api",
    authMode: "api-key",
  });
  assert.equal(duplicate.error, "duplicate");
  const local = capability("local_llm", [model("local")], ["none"]);
  const chart = buildComposerControlChart({
    capabilities: [local], providerTargets: [], selectedEngine: "local_llm",
    selectedProfile: { model: "local", permission_mode: "plan", auth_mode: "none" }, selectorsLocked: false,
  });
  assert.equal(chart.controls.profile.applicable, false);
  assert.equal(chart.controls.profile.enabled, false);
  assert.match(chart.controls.profile.disabledReason ?? "", /does not use API-key or subscription/);
});

test("Profile drop-up keeps the current Profile plus five recent others before More and transfer actions", () => {
  const online = capability("online", [model("m")], ["subscription", "api-key"]);
  const profiles = Array.from({ length: 8 }, (_, index) => ({
    id: `profile:${index + 1}`,
    serviceValue: "engine:online",
    name: `Profile ${index + 1}`,
    authMode: "subscription" as const,
    createdAt: 100 + index,
    updatedAt: 200 + index,
    lastUsedAt: 1_000 + index,
  }));
  const state = normalizeComposerState({
    profiles,
    selectedProfileByService: { "engine:online": "profile:3" },
  });
  const input = {
    capabilities: [online], providerTargets: [], selectedEngine: "online",
    selectedProfile: { model: "m", permission_mode: "plan" as const, auth_mode: "subscription" as const },
    selectorsLocked: false, state,
  };
  const chart = buildComposerControlChart(input);
  assert.equal(chart.controls.profile.options.length, COMPOSER_PROFILE_OTHER_LIMIT + 1);
  assert.deepEqual(chart.controls.profile.options.map((entry) => entry.value), [
    "profile:3", "profile:8", "profile:7", "profile:6", "profile:5", "profile:4",
  ]);
  assert.equal(chart.controls.profile.hasMore, true);
  assert.deepEqual(chart.controls.profile.actions.map((entry) => [entry.id, entry.label]), [
    ["create-profile", "New Profile..."],
    ["transfer-profiles", "Import or Export..."],
  ]);
  const full = composerFullChoices(input, "profile");
  assert.equal(full.length, 8);
  assert.equal(full[0]?.value, "profile:3");
});

test("chart selection resolves complete capability-backed mutations without webview profile synthesis", () => {
  const online = capability("online", [model("first"), model("reasoned", ["low", "high"])], ["subscription", "api-key"]);
  const state = normalizeComposerState({
    profiles: [{ id: "profile:api", serviceValue: "engine:online", name: "API Client", authMode: "api-key" }],
    selectedProfileByService: { "engine:online": "profile:api" },
  });
  const input = {
    capabilities: [online], providerTargets: [], selectedEngine: "online",
    selectedProfile: { model: "first", permission_mode: "plan" as const, auth_mode: "subscription" as const },
    selectorsLocked: false, state,
  };
  const selectedModel = resolveComposerSelection(input, "model", "reasoned");
  assert.deepEqual(selectedModel?.profile, { model: "reasoned", permission_mode: "plan", auth_mode: "api-key" });
  const effort = resolveComposerSelection({ ...input, selectedProfile: selectedModel!.profile }, "effort", "high");
  assert.equal(effort?.profile.reasoning_effort, "high");
  const profile = resolveComposerSelection(input, "profile", "profile:api");
  assert.equal(profile?.profile.auth_mode, "api-key");
  assert.equal(profile?.namedProfileId, "profile:api");
  assert.equal(resolveComposerSelection(input, "model", "fabricated"), undefined);
});
