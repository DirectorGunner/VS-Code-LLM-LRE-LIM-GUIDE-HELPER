import assert from "node:assert/strict";
import test from "node:test";

import { capabilityView, claudeProfileDenial, defaultProfile, normalizeProfile, requiredModelDenial } from "../../extension/src/capabilityCatalog";
import type { EngineCapability } from "../../extension/src/sessionClient";
import { snapshotAgeLabel } from "../../extension/src/uiText";
import { effortOptions, profileUsable } from "../../extension/src/webview/profileControls";
import { composerPlaceholder, conversationVisibility } from "../../extension/src/webview/conversationView";
import { uiText } from "../../extension/src/webview/uiText";

function claude(efforts: string[]): EngineCapability {
  return {
    id: "claude", label: "Claude", drivable: true, availability: { state: "available" },
    models: [{ id: "live-model", label: "Live", reasoning_efforts: efforts }], default_model: "live-model",
    auth_modes: ["subscription"], permission_modes: ["plan", "ask", "agent", "full"], warnings: [],
    features: {
      streaming: true, image_attachments: false, governed_context: false, diff_snapshots: false,
      writer_leasing: false, subscription_auth: true, controlled_tools: false, process_execution: false,
      workflows: false, audit_output: false,
    },
    runtime: { kind: "claude-agent-sdk", status: "ready" }, max_turns: { min: 1, default: 8, max: 32 },
  };
}

function local(drivable = true, state = "degraded", models: EngineCapability["models"] = []): EngineCapability {
  return {
    id: "local_llm", label: "Local LLM (Ollama)", drivable, availability: { state: drivable ? state : "unavailable" }, models,
    auth_modes: ["none"], permission_modes: ["plan"], warnings: [],
    features: {
      streaming: true, image_attachments: false, governed_context: true, diff_snapshots: false,
      writer_leasing: false, subscription_auth: false, controlled_tools: false, process_execution: false,
      workflows: false, audit_output: false,
    },
  };
}

function platformLocal(openaiState = "available", openaiModels: EngineCapability["models"] = [{ id: "generic-a", label: "Generic A", reasoning_efforts: [] }]): EngineCapability {
  const ollamaModels = [{ id: "ollama-a", label: "Ollama A", reasoning_efforts: [] }];
  return {
    ...local(true, "available", ollamaModels), label: "Local Model", default_model: "ollama-a", default_platform: "ollama",
    platforms: [
      { id: "ollama", label: "Ollama", protocol: "ollama", availability: { state: "available" }, models: ollamaModels, default_model: "ollama-a" },
      { id: "openai_compatible", label: "OpenAI-compatible server", protocol: "openai_compatible", availability: { state: openaiState, code: openaiState === "available" ? undefined : "DENIED_PLATFORM_UNAVAILABLE", message: openaiState === "available" ? undefined : "Generic catalog unavailable" }, models: openaiModels, default_model: openaiModels[0]?.id },
    ],
  };
}

function profileSnapshot(capability: EngineCapability, model?: string, platform?: "ollama" | "openai_compatible" | "transformers"): Parameters<typeof profileUsable>[0] {
  return {
    root: { available: true, source: "seeded" }, connection: { state: "connected", changedAt: 0 }, view: { screen: "chat" },
    capabilities: [capabilityView(capability)], selectedEngine: capability.id, selectedProfile: { ...(platform ? { platform } : {}), ...(model ? { model } : {}), permission_mode: "plan", auth_mode: capability.id === "claude" ? "subscription" : "none" }, selectorsLocked: false,
    conversation: null, conversations: [], transcript: [], timeline: [], cards: [], approvals: [], followUpQueue: { items: [], paused: false }, observedSessions: [],
    history: { entries: [], truncated: false }, workflows: { available: false, refreshing: false, routes: {}, items: [] }, auditOutput: { available: false, enabled: false, items: [], revisionItems: [], pendingGates: [] },
    contextChips: [], imageChips: [], turnStop: { state: "idle", enabled: false }, pendingPrompt: false,
  };
}

test("a pending first prompt replaces the silent welcome state with the live chat surface", () => {
  const idle = profileSnapshot(local(), "manual-local-model:latest");
  assert.deepEqual(conversationVisibility(idle), { welcome: true, chat: false, composer: true });
  assert.deepEqual(conversationVisibility({ ...idle, pendingPrompt: true }), { welcome: false, chat: true, composer: true });
});

test("empty effort metadata selects Provider default semantics and omits explicit effort", () => {
  const capability = claude([]);
  const profile = normalizeProfile(capability, {
    model: "live-model", max_turns: 8, permission_mode: "plan", auth_mode: "subscription",
  });
  assert.equal(profile.reasoning_effort, undefined);
  assert.equal(claudeProfileDenial(capability, profile), undefined);
  assert.equal(claudeProfileDenial(capability, { ...profile, reasoning_effort: "stale" })?.code, "DENIED_EFFORT_UNSUPPORTED");
});

test("Provider default remains valid with advertised efforts and stale explicit selections fail", () => {
  const capability = claude(["low", "high"]);
  const profile = normalizeProfile(capability, {
    model: "removed-model", reasoning_effort: "high", max_turns: 8, permission_mode: "plan", auth_mode: "subscription",
  });
  assert.equal(claudeProfileDenial(capability, profile)?.code, "DENIED_MODEL_UNAVAILABLE");
  const noEffort = { ...normalizeProfile(capability, {
    model: "live-model", max_turns: 8, permission_mode: "plan", auth_mode: "subscription",
  }), reasoning_effort: undefined };
  assert.equal(claudeProfileDenial(capability, noEffort), undefined);
  const staleEffort = normalizeProfile(capability, {
    model: "live-model", reasoning_effort: "medium", max_turns: 8, permission_mode: "plan", auth_mode: "subscription",
  });
  assert.equal(staleEffort.reasoning_effort, "medium");
  assert.equal(claudeProfileDenial(capability, staleEffort)?.code, "DENIED_EFFORT_UNSUPPORTED");
});

test("absent workflow routes are explicitly unavailable in the projected catalog", () => {
  const projected = capabilityView(claude([]));
  assert.equal(projected.features.workflows, false);
  assert.equal(projected.workflowCapabilities.status.available, false);
  assert.equal(projected.workflowCapabilities.stop.available, false);
  assert.equal(projected.workflowCapabilities.private_transcript_scan.available, false);
  assert.equal(projected.workflowCapabilities.stop.authority, "unavailable");
});

test("snapshotAgeLabel formats a compact validation age and clears for a live entry (UIX-035)", () => {
  const now = Date.parse("2026-07-22T12:00:00+00:00");
  assert.equal(snapshotAgeLabel(undefined, now), undefined, "a live-confirmed entry has no label");
  assert.equal(snapshotAgeLabel("not-a-date", now), undefined, "an unparseable stamp yields no label");
  assert.equal(snapshotAgeLabel("2026-07-22T11:59:30+00:00", now), "validated just now");
  assert.equal(snapshotAgeLabel("2026-07-22T11:30:00+00:00", now), "validated 30m ago");
  assert.equal(snapshotAgeLabel("2026-07-22T09:00:00+00:00", now), "validated 3h ago");
  assert.equal(snapshotAgeLabel("2026-07-20T12:00:00+00:00", now), "validated 2d ago");
});

test("capabilityView surfaces the snapshot staleness label from probed_at (UIX-035)", () => {
  const probed = { ...claude([]), probed_at: new Date(Date.now() - 3600 * 1000).toISOString() };
  assert.match(capabilityView(probed).snapshotLabel ?? "", /validated \d+h ago/);
  // No probed_at (live-confirmed) -> no label (the recorded availability is never altered).
  assert.equal(capabilityView(claude([])).snapshotLabel, undefined);
});

test("direct local targets preserve C11 metadata and gate Send on the per-model check", () => {
  const persistedModel: EngineCapability["models"][number] = {
    id: "owner/chat", label: "Owner Chat", reasoning_efforts: [],
    storage_kind: "huggingface_snapshot", runtime_ids: ["transformers"],
    locations: ["D:/dev/models/hub/models--owner--chat/snapshots/fixture"], source_ref: "owner/chat",
    checked_at: "2026-07-24T00:00:00+00:00", compatibility: "chat",
    availability: { state: "available", code: "MODEL_ASSET_AVAILABLE", message: "snapshot present" },
  };
  const capability = local(true, "available", [persistedModel]);
  const projected = capabilityView(capability);
  assert.deepEqual(projected.models[0]?.locations, persistedModel.locations);
  assert.deepEqual(projected.models[0]?.runtime_ids, ["transformers"]);
  assert.equal(projected.models[0]?.availability?.code, "MODEL_ASSET_AVAILABLE");
  const snapshot = profileSnapshot(capability, persistedModel.id, "transformers");
  snapshot.providerTargets = [{
    id: "transformers", label: "Transformers", engine_id: "local_llm", provider_id: "transformers", transport_id: "transformers",
    detected: true, availability: { state: "available" }, observation: { state: "unavailable" }, drivable: true,
    models: projected.models,
  }];
  snapshot.selectedProviderTargetId = "transformers";
  assert.equal(profileUsable(snapshot), true);

  const unavailable = { ...projected.models[0]!, availability: { state: "unavailable" as const, code: "DENIED_MODEL_ASSET_MISSING", message: "snapshot missing" } };
  const unavailableSnapshot = { ...snapshot, providerTargets: [{ ...snapshot.providerTargets[0]!, models: [unavailable] }] };
  assert.equal(profileUsable(unavailableSnapshot), false);
  assert.equal(requiredModelDenial(capability, snapshot.selectedProfile, { label: "Transformers", models: [{ ...persistedModel, availability: unavailable.availability }] })?.code, "DENIED_MODEL_ASSET_MISSING");
});

test("a C9-selected Ollama target with an attested model enables Send for host revalidation", () => {
  const persistedModel: EngineCapability["models"][number] = {
    id: "hf.co/unsloth/Qwen3.5-9B-GGUF:Q4_K_M", label: "Qwen3.5-9B", reasoning_efforts: [],
    storage_kind: "ollama_manifest", runtime_ids: ["ollama"],
    locations: ["D:/dev/Ollama/models/manifests/hf.co/unsloth/Qwen3.5-9B-GGUF/Q4_K_M"],
    source_ref: "hf.co/unsloth/Qwen3.5-9B-GGUF:Q4_K_M", checked_at: "2026-07-25T03:07:00+00:00",
    compatibility: "chat", availability: { state: "available", code: "MODEL_ASSET_AVAILABLE", message: "manifest present" },
  };
  const capability = local(true, "available", [persistedModel]);
  const snapshot = profileSnapshot(capability, persistedModel.id, "ollama");
  snapshot.providerTargets = [{
    id: "ollama", label: "Ollama (DEVROOT managed)", engine_id: "local_llm", provider_id: "ollama", transport_id: "ollama",
    detected: true, drivable: false,
    availability: { state: "degraded", code: "PROVIDER_RUNTIME_SELECTED", message: "start or revalidate Ollama" },
    observation: { state: "unavailable", code: "DENIED_OBSERVE_NOT_APPLICABLE", message: "local direct transport" },
    models: capabilityView(capability).models,
  }];
  snapshot.selectedProviderTargetId = "ollama";
  assert.equal(profileUsable(snapshot), true, "the webview permits the host's existing live revalidation path");

  const terminallyUnavailable = {
    ...snapshot,
    providerTargets: [{ ...snapshot.providerTargets[0]!, availability: { state: "unavailable" as const, code: "DENIED_PLATFORM_UNAVAILABLE", message: "runtime unavailable" } }],
  };
  assert.equal(profileUsable(terminallyUnavailable), false, "an arbitrary unavailable target remains blocked");
  const unattested = {
    ...snapshot,
    providerTargets: [{ ...snapshot.providerTargets[0]!, models: [{ ...snapshot.providerTargets[0]!.models[0]!, locations: [] }] }],
  };
  assert.equal(profileUsable(unattested), false, "revalidation never bypasses the local model-attestation gate");
});

test("webview always exposes Provider default and accepts omission with advertised efforts", () => {
  const projected = capabilityView(claude(["low", "high"]));
  assert.deepEqual(effortOptions(projected, "live-model"), [
    { value: "", label: "Provider default" }, { value: "low", label: "low" }, { value: "high", label: "high" },
  ]);
  assert.equal(profileUsable({
    root: { available: true, source: "seeded" }, connection: { state: "connected", changedAt: 0 }, view: { screen: "chat" },
    capabilities: [projected], selectedEngine: "claude", selectedProfile: { model: "live-model", max_turns: 8, permission_mode: "plan", auth_mode: "subscription" }, selectorsLocked: false,
    conversation: null, conversations: [], transcript: [], timeline: [], cards: [], approvals: [], followUpQueue: { items: [], paused: false }, observedSessions: [],
    history: { entries: [], truncated: false }, workflows: { available: false, refreshing: false, routes: {}, items: [] }, auditOutput: { available: false, enabled: false, items: [], revisionItems: [], pendingGates: [] },
    contextChips: [], imageChips: [], turnStop: { state: "idle", enabled: false }, pendingPrompt: false,
  }), true);
});

test("required-model gates retain editable degraded Ollama ids but reject blank or unavailable profiles", () => {
  const capability = local();
  assert.equal(requiredModelDenial(capability, { permission_mode: "plan", auth_mode: "none" })?.code, "DENIED_MODEL_REQUIRED");
  assert.equal(profileUsable(profileSnapshot(capability)), false);
  assert.equal(profileUsable(profileSnapshot(capability, "manual-local-model:latest")), true, "degraded local catalogs retain exact editable ids");
  assert.equal(profileUsable(profileSnapshot(local(false), "manual-local-model:latest")), false);
});

test("an explicit Codex provider-default preflight enables send without inventing a model", () => {
  const capability = { ...local(false), id: "codex", label: "Codex", availability: { state: "degraded" } };
  const snapshot = profileSnapshot(capability);
  snapshot.providerTargets = [{
    id: "codex_cli",
    label: "Codex CLI",
    engine_id: "codex",
    provider_id: "codex",
    transport_id: "codex-cli",
    detected: true,
    provider_default_preflight: true,
    availability: { state: "available" },
    observation: { state: "unavailable" },
    drivable: true,
    models: [],
  }];
  snapshot.selectedProviderTargetId = "codex_cli";
  assert.equal(profileUsable(snapshot), true);
  assert.equal(profileUsable({ ...snapshot, providerTargets: [{ ...snapshot.providerTargets[0], provider_default_preflight: undefined }] }), false);
});

test("target-only model effort metadata drives the webview gate without generic catalog leakage", () => {
  const capability = { ...local(false), id: "codex", label: "Codex", models: [{ id: "generic", label: "Generic", reasoning_efforts: ["low"] }] };
  const snapshot = profileSnapshot(capability, "target-only");
  snapshot.providerTargets = [{
    id: "codex_cli",
    label: "Codex CLI",
    engine_id: "codex",
    provider_id: "codex",
    transport_id: "codex-cli",
    detected: true,
    availability: { state: "available" },
    observation: { state: "unavailable" },
    drivable: true,
    models: [{ id: "target-only", label: "Target only", reasoning_efforts: ["high"], supports_adaptive_thinking: false, supports_fast_mode: false }],
  }];
  snapshot.selectedProviderTargetId = "codex_cli";
  snapshot.selectedProfile.reasoning_effort = "high";
  assert.deepEqual(effortOptions(capabilityView(capability), "target-only", undefined, snapshot.providerTargets![0]!.models), [
    { value: "", label: "Provider default" },
    { value: "high", label: "high" },
  ]);
  assert.equal(profileUsable(snapshot), true);
  assert.equal(profileUsable({ ...snapshot, selectedProfile: { ...snapshot.selectedProfile, reasoning_effort: "low" } }), false);
});

test("available Ollama catalogs require one exact advertised id without weakening degraded editable fallback", () => {
  const capability = local(true, "available", [{ id: "installed:latest", label: "Installed", reasoning_efforts: [] }]);
  const stale = { model: "removed:latest", permission_mode: "plan" as const, auth_mode: "none" as const };
  assert.equal(requiredModelDenial(capability, stale)?.code, "DENIED_MODEL_UNAVAILABLE");
  assert.equal(profileUsable(profileSnapshot(capability, stale.model)), false);
  assert.equal(requiredModelDenial(capability, { ...stale, model: "installed:latest" }), undefined);
  assert.equal(profileUsable(profileSnapshot(capability, "installed:latest")), true);
  assert.equal(requiredModelDenial(local(), stale), undefined);
});

test("platform-aware local profiles never mix catalogs and fail closed without weakening legacy local profiles", () => {
  const capability = platformLocal();
  assert.deepEqual(defaultProfile(capability), { platform: "ollama", model: "ollama-a", permission_mode: "plan", auth_mode: "none" });
  assert.deepEqual(normalizeProfile(capability, { platform: "openai_compatible", model: "generic-a", permission_mode: "plan", auth_mode: "none" }), {
    platform: "openai_compatible", model: "generic-a", permission_mode: "plan", auth_mode: "none",
  });
  assert.deepEqual(normalizeProfile(capability, { platform: "openai_compatible", model: "ollama-a", permission_mode: "plan", auth_mode: "none" }), {
    platform: "openai_compatible", permission_mode: "plan", auth_mode: "none",
  }, "a model from another platform is cleared instead of remapped");
  assert.equal(normalizeProfile(claude([]), { platform: "ollama", model: "live-model", max_turns: 8, permission_mode: "plan", auth_mode: "subscription" }).platform, undefined);

  const projected = capabilityView(capability);
  assert.deepEqual(projected.platforms?.map(({ id, models }) => [id, models.map((model) => model.id)]), [
    ["ollama", ["ollama-a"]], ["openai_compatible", ["generic-a"]],
  ]);
  assert.equal(projected.default_platform, "ollama");
  assert.equal(profileUsable(profileSnapshot(capability, "ollama-a", "ollama")), true);
  assert.equal(profileUsable(profileSnapshot(capability, "generic-a", "openai_compatible")), true);
  assert.equal(profileUsable(profileSnapshot(capability, "ollama-a", "openai_compatible")), false);
  assert.equal(profileUsable(profileSnapshot(capability, "ollama-a")), false, "new capability requires one advertised platform id");
  assert.equal(requiredModelDenial(capability, { platform: "openai_compatible", model: "generic-a", permission_mode: "plan", auth_mode: "none" }), undefined);
  assert.equal(requiredModelDenial(capability, { model: "ollama-a", permission_mode: "plan", auth_mode: "none" })?.code, "DENIED_PLATFORM_UNAVAILABLE");
  assert.equal(requiredModelDenial(capability, { platform: "openai_compatible", model: "ollama-a", permission_mode: "plan", auth_mode: "none" })?.code, "DENIED_MODEL_UNAVAILABLE");

  const unavailable = platformLocal("unavailable");
  assert.equal(profileUsable(profileSnapshot(unavailable, "generic-a", "openai_compatible")), false);
  assert.equal(requiredModelDenial(unavailable, { platform: "openai_compatible", model: "generic-a", permission_mode: "plan", auth_mode: "none" })?.code, "DENIED_PLATFORM_UNAVAILABLE");
  assert.equal(profileUsable(profileSnapshot(platformLocal("available", []), "generic-a", "openai_compatible")), false);

  const legacy = local(true, "degraded", []);
  assert.equal(normalizeProfile(legacy, { platform: "openai_compatible", model: "manual:latest", permission_mode: "plan", auth_mode: "none" }).platform, undefined);
  assert.equal(profileUsable(profileSnapshot(legacy, "manual:latest")), true);
});

test("composer placeholders distinguish observed sessions from driven terminal failures", () => {
  assert.equal(composerPlaceholder({ sessionId: "s", agentRunId: "r", engine: "local_llm", controller: "driven", state: "terminal", terminalState: "ERROR_ADAPTER_TURN", readOnly: true }, false), "Conversation ended; start a new conversation");
  assert.equal(composerPlaceholder({ sessionId: "s", agentRunId: "r", engine: "local_llm", controller: "observed", state: "terminal", readOnly: true }, false), "Observed conversations are read-only");
});

test("Codex Observe copy identifies configured shared partial capture without claiming complete reasoning", () => {
  for (const label of ["Codex CLI", "Codex Extension"]) {
    const text = uiText.observe.instruction(label, true);
    assert.match(text, new RegExp(`prompt in ${label}`));
    assert.match(text, /Configured shared hook capture is partial/);
    assert.match(text, /review and trust it in Codex via \/hooks/);
    assert.match(text, /cannot distinguish Codex CLI from Codex Extension/);
    assert.match(text, /may omit transient provider-visible content/);
    assert.doesNotMatch(text, /\b(?:complete|hidden|chain-of-thought)\b/i);
  }
  const generic = uiText.observe.instruction("Claude Code Extension", true);
  assert.match(generic, /Partial capture: some provider-visible content may be unavailable/);
  assert.doesNotMatch(generic, /Codex CLI|\/hooks/);
});
