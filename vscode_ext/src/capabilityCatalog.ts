/** Dynamic provider catalog selection and webview projection with fail-closed drift handling. */

import { normalizeWorkflowCapabilities } from "./sessionClient";
import type {
  CapabilityModel,
  ConversationProfile,
  EngineCapability,
  ProviderTargetCapability,
} from "./sessionTypes";
import { snapshotAgeLabel } from "./uiText";
import type { CapabilityModelView, EngineCapabilityView, ProfileSelection } from "./webviewProtocol";

/** Collapse the retained legacy Claude alias without changing unrelated engine identifiers. */
export function canonicalEngine(engine: string): string { return engine === "claude_cli" ? "claude" : engine; }

/** Prefer canonical capability rows over legacy aliases and preserve producer order otherwise. */
export function canonicalCapabilities(capabilities: readonly EngineCapability[]): EngineCapability[] {
  const aliases = new Map<string, EngineCapability>();
  const canonical = new Map<string, EngineCapability>();
  for (const capability of capabilities) {
    const id = canonicalEngine(capability.id);
    const normalized = { ...capability, id };
    if (capability.id === id) canonical.set(id, normalized);
    else if (!aliases.has(id)) aliases.set(id, normalized);
  }
  for (const [id, capability] of aliases) if (!canonical.has(id)) canonical.set(id, capability);
  return [...canonical.values()];
}

/** Normalize a user selection against only the selected model's advertised catalog metadata. */
export function normalizeProfile(
  capability: EngineCapability,
  profile: ProfileSelection,
  modelCatalogOverride?: readonly CapabilityModel[],
): ConversationProfile {
  const requestedModel = clean(profile.model);
  const requestedPlatform = clean(profile.platform);
  const platformAware = capability.id === "local_llm" && (capability.platforms?.length ?? 0) > 0;
  const platform = platformAware
    ? capability.platforms?.find((entry) => entry.id === (requestedPlatform ?? capability.default_platform))
    : undefined;
  const modelCatalog = modelCatalogOverride ?? platform?.models ?? capability.models ?? [];
  const model = platformAware
    ? requestedModel && modelCatalog.some((entry) => entry.id === requestedModel) ? requestedModel : undefined
    : requestedModel;
  const isClaude = capability.id === "claude";
  const selectedModel = modelCatalog.find((entry) => entry.id === (model ?? (platform?.default_model ?? capability.default_model)));
  const requestedEffort = clean(profile.reasoning_effort);
  const allowedEfforts = selectedModel?.reasoning_efforts ?? [];
  const defaultEffort = clean(selectedModel?.default_effort ?? capability.default_reasoning_effort);
  const effort = isClaude
    ? requestedEffort
    : requestedEffort && allowedEfforts.includes(requestedEffort)
      ? requestedEffort
      : defaultEffort && allowedEfforts.includes(defaultEffort)
        ? defaultEffort
        : undefined;
  const permissionMode = capability.permission_modes.includes(profile.permission_mode)
    ? profile.permission_mode
    : capability.permission_modes.includes("plan") ? "plan" : capability.permission_modes[0] ?? "plan";
  const authMode = isClaude
    ? capability.auth_modes.includes("subscription") ? "subscription" : "none"
    : capability.auth_modes.includes(profile.auth_mode) ? profile.auth_mode : capability.auth_modes[0] ?? "none";
  const bounds = capability.max_turns;
  const requestedMaxTurns = profile.max_turns;
  const maxTurns = bounds && typeof requestedMaxTurns === "number" && Number.isSafeInteger(requestedMaxTurns)
    && requestedMaxTurns >= bounds.min && requestedMaxTurns <= bounds.max ? requestedMaxTurns : bounds?.default;
  return {
    ...(platform ? { platform: platform.id } : {}),
    ...(model ? { model } : {}),
    ...(effort ? { reasoning_effort: effort } : {}),
    ...(isClaude && maxTurns !== undefined ? { max_turns: maxTurns } : {}),
    permission_mode: permissionMode,
    auth_mode: authMode,
  };
}

/** Build the first catalog-backed selection without inventing a model or effort alias. */
export function defaultProfile(capability: EngineCapability): ConversationProfile {
  const platform = capability.id === "local_llm"
    ? capability.platforms?.find((entry) => entry.id === capability.default_platform)
    : undefined;
  const defaultModel = platform ? platform.default_model : capability.default_model;
  return normalizeProfile(capability, {
    ...(platform ? { platform: platform.id } : {}),
    ...(defaultModel ? { model: defaultModel } : {}),
    permission_mode: capability.permission_modes.includes("plan") ? "plan" : capability.permission_modes[0] ?? "plan",
    auth_mode: capability.auth_modes[0] ?? "none",
  });
}

/** Reject a missing required model before any provider boundary while retaining editable local model identifiers. */
export function requiredModelDenial(
  capability: EngineCapability,
  profile: ConversationProfile,
  target?: Pick<ProviderTargetCapability, "label" | "models">,
): { message: string; code: string } | undefined {
  const model = clean(profile.model);
  if (target) {
    if (!model) return { message: `Select a model for ${target.label} before sending`, code: "DENIED_MODEL_REQUIRED" };
    const selected = target.models.find((entry) => entry.id === model);
    if (!selected) {
      return { message: `The selected ${target.label} model is unavailable; use Detect Services and select an advertised model`, code: "DENIED_MODEL_UNAVAILABLE" };
    }
    return catalogModelDenial(selected, target.label);
  }
  if (capability.id === "local_llm" && (capability.platforms?.length ?? 0) > 0) {
    const platform = capability.platforms?.find((entry) => entry.id === profile.platform);
    if (!platform) return { message: "Select an available local platform before sending", code: "DENIED_PLATFORM_UNAVAILABLE" };
    if (platform.availability.state !== "available") {
      return { message: platform.availability.message ?? `${platform.label} is unavailable; use Detect Services`, code: platform.availability.code ?? "DENIED_PLATFORM_UNAVAILABLE" };
    }
    if (!model) return { message: `Select a model for ${platform.label} before sending`, code: "DENIED_MODEL_REQUIRED" };
    const selected = platform.models.find((entry) => entry.id === model);
    if (!selected) {
      return { message: `The selected ${platform.label} model is unavailable; use Detect Services and select an advertised model`, code: "DENIED_MODEL_UNAVAILABLE" };
    }
    return catalogModelDenial(selected, platform.label);
  }
  if (!model) return { message: `Select or enter a model for ${capability.label} before sending`, code: "DENIED_MODEL_REQUIRED" };
  if (capability.id === "local_llm" && capability.availability.state === "available") {
    const selected = capability.models.find((entry) => entry.id === model);
    if (!selected) return { message: "The selected local model is unavailable; use Detect Services and select an installed model", code: "DENIED_MODEL_UNAVAILABLE" };
    return catalogModelDenial(selected, capability.label);
  }
  if (capability.id === "codex" && capability.models.length > 0 && !capability.models.some((entry) => entry.id === model)) {
    return { message: "The selected Codex model is unavailable; use Detect Services and select an advertised model", code: "DENIED_MODEL_UNAVAILABLE" };
  }
  return undefined;
}

/** Return a pre-provider Claude denial for stale catalog, effort, authentication, or bound failures. */
export function claudeProfileDenial(
  capability: EngineCapability,
  profile: ConversationProfile,
  target?: Pick<ProviderTargetCapability, "models">,
): { message: string; code: string } | undefined {
  if (capability.id !== "claude") return undefined;
  if (!target && capability.runtime && capability.runtime.status !== "ready") {
    return capability.runtime.status === "auth_required"
      ? { message: "Claude subscription authentication is required outside Kaizen", code: "DENIED_AUTH_UNAVAILABLE" }
      : { message: "Claude subscription runtime is unavailable", code: "DENIED_SDK_UNAVAILABLE" };
  }
  const selectedModel = (target?.models ?? capability.models).find((model) => model.id === profile.model);
  if (!selectedModel) return { message: "Select an available Claude model", code: "DENIED_MODEL_UNAVAILABLE" };
  const efforts = selectedModel.reasoning_efforts ?? [];
  const effortInvalid = profile.reasoning_effort !== undefined && !efforts.includes(profile.reasoning_effort);
  if (effortInvalid) return { message: "Select an effort advertised for this Claude model", code: "DENIED_EFFORT_UNSUPPORTED" };
  if (profile.auth_mode !== "subscription" || !capability.auth_modes.includes("subscription")) {
    return { message: "Claude requires existing subscription authentication", code: "DENIED_AUTH_MODE_MISMATCH" };
  }
  if (capability.runtime && (!capability.max_turns || profile.max_turns === undefined)) {
    return { message: "Claude workload bounds are unavailable", code: "MODEL_CALL_BUDGET_EXHAUSTED" };
  }
  return undefined;
}

/** Project a strict capability view while materializing unavailable workflow routes. */
export function capabilityView(capability: EngineCapability): EngineCapabilityView {
  return {
    id: capability.id,
    label: capability.label,
    drivable: capability.drivable,
    availability: { ...capability.availability },
    models: (capability.models ?? []).map(capabilityModelView),
    ...(capability.default_model ? { default_model: capability.default_model } : {}),
    ...(capability.platforms && capability.default_platform ? {
      platforms: capability.platforms.map((platform) => ({
        id: platform.id,
        label: platform.label,
        protocol: platform.protocol,
        availability: { ...platform.availability },
        models: platform.models.map(capabilityModelView),
        ...(platform.default_model ? { default_model: platform.default_model } : {}),
      })),
      default_platform: capability.default_platform,
    } : {}),
    ...(capability.default_reasoning_effort ? { default_reasoning_effort: capability.default_reasoning_effort } : {}),
    auth_modes: capability.auth_modes ?? [],
    permission_modes: capability.permission_modes ?? [],
    warnings: capability.warnings ?? [],
    features: {
      streaming: capability.features.streaming === true,
      image_attachments: capability.features.image_attachments === true,
      // Tri-state: absent metadata stays absent so the webview treats it as stageable, never explicit false.
      ...(capability.features.governed_context === undefined ? {} : { governed_context: capability.features.governed_context === true }),
      diff_snapshots: capability.features.diff_snapshots === true,
      writer_leasing: capability.features.writer_leasing === true,
      subscription_auth: capability.features.subscription_auth === true,
      controlled_tools: capability.features.controlled_tools === true,
      process_execution: capability.features.process_execution === true,
      workflows: capability.features.workflows === true,
      audit_output: capability.features.audit_output === true,
    },
    workflowCapabilities: normalizeWorkflowCapabilities(capability.workflow_capabilities),
    ...(capability.runtime ? { runtime: { ...capability.runtime } } : {}),
    ...(capability.max_turns ? { maxTurns: { ...capability.max_turns } } : {}),
    // Label snapshot-hydrated entries with their validation age; a live pass drops probed_at
    // and the label clears. The recorded availability state is preserved verbatim (no invented state).
    ...((label) => (label ? { snapshotLabel: label } : {}))(snapshotAgeLabel(capability.probed_at)),
  };
}

/** Project additive local-catalog metadata without weakening the existing bounded wire model. */
function capabilityModelView(model: CapabilityModel): CapabilityModelView {
  return {
    id: model.id,
    label: model.label,
    ...(model.description ? { description: model.description } : {}),
    reasoning_efforts: model.reasoning_efforts ?? [],
    ...(model.default_effort ? { default_effort: model.default_effort } : {}),
    supports_adaptive_thinking: model.supports_adaptive_thinking === true,
    supports_fast_mode: model.supports_fast_mode === true,
    ...(model.storage_kind ? { storage_kind: model.storage_kind } : {}),
    ...(model.runtime_ids ? { runtime_ids: [...model.runtime_ids] } : {}),
    ...(model.locations ? { locations: [...model.locations] } : {}),
    ...(model.source_ref ? { source_ref: model.source_ref } : {}),
    ...(model.checked_at ? { checked_at: model.checked_at } : {}),
    ...(model.compatibility ? { compatibility: model.compatibility } : {}),
    ...(model.availability ? { availability: { ...model.availability } } : {}),
  };
}

/** Explain a persisted per-model denial while retaining the model as a selectable repair target. */
function catalogModelDenial(model: CapabilityModel, label: string): { message: string; code: string } | undefined {
  if (model.compatibility === "non_chat") {
    return { message: `${label} model ${model.id} is not chat-compatible; choose another model or delete its catalog record`, code: "DENIED_MODEL_NOT_CHAT_COMPATIBLE" };
  }
  if (model.availability?.state !== "unavailable") return undefined;
  return {
    message: model.availability.message ?? `${label} model ${model.id} is unavailable; find a new location, re-download it, or delete its catalog record`,
    code: model.availability.code || "DENIED_MODEL_UNAVAILABLE",
  };
}

/** Trim optional catalog strings without coercing provider values. */
function clean(value: unknown): string | undefined { return typeof value === "string" && value.trim() ? value.trim() : undefined; }
