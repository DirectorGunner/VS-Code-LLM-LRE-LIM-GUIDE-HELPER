/** Pure dynamic provider-catalog decisions shared by the profile renderer and submit gate. */

import type { CapabilityModelView, ConversationSnapshot, EngineCapabilityView, LocalPlatformCapabilityView, ProviderTargetView } from "../webviewProtocol.js";
import { uiText } from "./uiText.js";

const CAPABILITY_DISCOVERY_PENDING = "CAPABILITY_DISCOVERY_PENDING";
const PROVIDER_RUNTIME_SELECTED = "PROVIDER_RUNTIME_SELECTED";

/** One exact composite Provider option and its protocol routing target. */
export interface ProviderTarget {
  value: string;
  label: string;
  capability?: EngineCapabilityView;
  platform?: LocalPlatformCapabilityView;
  advertised?: ProviderTargetView;
}

export type ProviderMode = "driven" | "observe" | "discovering" | "unavailable";

/** Return the selected engine capability from the current host snapshot. */
export function selectedCapability(snapshot: ConversationSnapshot): EngineCapabilityView | undefined {
  return snapshot.capabilities.find((entry) => entry.id === snapshot.selectedEngine);
}

/** Return one exact advertised local platform; legacy and vendor capabilities never synthesize one. */
export function selectedLocalPlatform(capability: EngineCapabilityView | undefined, platformId: string | undefined): LocalPlatformCapabilityView | undefined {
  return capability?.id === "local_llm" ? capability.platforms?.find((entry) => entry.id === platformId) : undefined;
}

/** Build deterministic vendor-first Provider options without inventing engines, platforms, or status. */
export function providerTargets(
  capabilities: ReadonlyArray<EngineCapabilityView>,
  advertisedTargets: ReadonlyArray<ProviderTargetView> = [],
): ProviderTarget[] {
  if (advertisedTargets.length > 0) {
    return advertisedTargets
      .map((advertised, index) => ({ advertised, index }))
      .sort((left, right) => advertisedTargetRank(left.advertised) - advertisedTargetRank(right.advertised) || left.index - right.index)
      .map(({ advertised }) => ({
        value: `target:${advertised.id}`,
        label: advertisedTargetLocal(advertised) ? localProviderLabel(advertised.label) : advertised.label,
        advertised,
        capability: capabilities.find((capability) => capability.id === advertised.engine_id),
      }));
  }
  const ranked = capabilities
    .map((capability, index) => ({ capability, index }))
    .filter(({ capability }) => capability.id !== "local_llm")
    .sort((left, right) => vendorRank(left.capability.id) - vendorRank(right.capability.id) || left.index - right.index)
    .map(({ capability }) => ({
      value: `engine:${capability.id}`,
      label: capability.label,
      capability,
    }));
  const local = capabilities.filter((capability) => capability.id === "local_llm").flatMap((capability) => {
    if ((capability.platforms?.length ?? 0) === 0) {
      return [{ value: `engine:${capability.id}`, label: localProviderLabel(capability.label), capability }];
    }
    return capability.platforms!.map((platform) => ({
      value: `local:${platform.id}`,
      label: localProviderLabel(platform.id === "openai_compatible" ? uiText.provider.llamaCpp : platform.label),
      capability,
      platform,
    }));
  });
  return [...ranked, ...local];
}

/** Resolve one composite UI value only through the current advertised catalog. */
export function providerTarget(
  capabilities: ReadonlyArray<EngineCapabilityView>,
  value: string,
  advertisedTargets: ReadonlyArray<ProviderTargetView> = [],
): ProviderTarget | undefined {
  return providerTargets(capabilities, advertisedTargets).find((entry) => entry.value === value);
}

/** Return the exact Provider value represented by the host-confirmed profile. */
export function selectedProviderValue(snapshot: ConversationSnapshot): string {
  const directTargets = snapshot.providerTargets ?? [];
  if (directTargets.length > 0) {
    return snapshot.selectedProviderTargetId && directTargets.some((target) => target.id === snapshot.selectedProviderTargetId)
      ? `target:${snapshot.selectedProviderTargetId}`
      : "";
  }
  const capability = selectedCapability(snapshot);
  if (!capability) return "";
  if (capability.id !== "local_llm" || (capability.platforms?.length ?? 0) === 0) return `engine:${capability.id}`;
  const platform = selectedLocalPlatform(capability, snapshot.selectedProfile.platform);
  return platform ? `local:${platform.id}` : "";
}

/** Return only models advertised by the exact Provider target. */
export function providerModels(target: ProviderTarget | undefined): EngineCapabilityView["models"] {
  return target?.advertised?.models ?? target?.platform?.models ?? target?.capability?.models ?? [];
}

/** Persisted model rows stay selectable even when their latest asset or compatibility check failed. */
export function modelUnavailable(model: CapabilityModelView | undefined): boolean {
  return !!model && (model.availability?.state === "unavailable" || model.compatibility === "non_chat");
}

/** Report whether the exact selected Provider target is currently available. */
export function providerAvailable(target: ProviderTarget | undefined): boolean {
  return (target?.advertised?.availability ?? target?.platform?.availability ?? target?.capability?.availability)?.state === "available";
}

/** Resolve one direct surface through the required precedence without treating Observe as drivable. */
export function providerTargetMode(target: ProviderTarget | undefined): ProviderMode {
  if (!target) return "unavailable";
  const availability = target.advertised?.availability ?? target.platform?.availability ?? target.capability?.availability;
  const drivable = target.advertised?.drivable ?? target.capability?.drivable === true;
  const legacyDegradedLocal = !target.advertised && target.capability?.id === "local_llm" && availability?.state === "degraded";
  if (target.capability && drivable && (availability?.state === "available" || legacyDegradedLocal)) return "driven";
  const observation = target.advertised?.observation;
  if (observation?.state === "available" || observation?.state === "partial") return "observe";
  if (availability?.state === "discovering" || observation?.state === "discovering") return "discovering";
  return "unavailable";
}

/** Allow the click to reach the host path that revalidates cold/pending targets before any dispatch. */
function providerTargetRevalidatesOnSend(target: ProviderTarget | undefined): boolean {
  const advertised = target?.advertised;
  if (!advertised) return false;
  const observeArmed = advertised.observation.state === "available" || advertised.observation.state === "partial";
  return !observeArmed && (advertised.availability.code === PROVIDER_RUNTIME_SELECTED
    || advertised.availability.code === CAPABILITY_DISCOVERY_PENDING);
}

/** Add an explicit state to each direct choice without changing its producer-owned name. */
export function providerOptionLabel(target: ProviderTarget): string {
  if (!target.advertised) return target.label;
  const mode = providerTargetMode(target);
  const state = mode === "driven" ? "Driven" : mode === "observe" ? "Observe" : mode === "discovering" ? "Discovering" : "Unavailable";
  return `${target.label} — ${state}`;
}

/** Surface the full producer reason through title/aria rather than trimming it into the option label. */
export function providerModeReason(target: ProviderTarget | undefined): string {
  if (!target) return "Provider surface unavailable";
  const mode = providerTargetMode(target);
  const observation = target.advertised?.observation;
  const availability = target.advertised?.availability ?? target.platform?.availability ?? target.capability?.availability;
  if (mode === "observe") return observation?.message ?? `${target.label} is available in Observe mode`;
  if (mode === "discovering") return observation?.message ?? availability?.message ?? `${target.label} discovery is still running`;
  if (mode === "unavailable") return observation?.message ?? availability?.message ?? `${target.label} is unavailable`;
  return `${target.label} is available in Driven mode`;
}

/** Return the selected direct surface, if the host has echoed one. */
export function selectedProviderTarget(snapshot: ConversationSnapshot): ProviderTarget | undefined {
  return providerTarget(snapshot.capabilities, selectedProviderValue(snapshot), snapshot.providerTargets ?? []);
}

/** Why the file-context surfaces (File Selection, @-mentions) are degraded, if they are. */
export type FileContextDenial = "observe" | "pending" | "unsupported";

/**
 * UIX-012/016 degrade policy: file context is ENABLED unless Observe mode, a pending turn admission, or a
 * selected discovered capability that explicitly advertises governed_context === false. Absent metadata,
 * an empty catalog, or no selection never degrades the control (fail open pre-discovery).
 */
export function fileContextDenial(snapshot: ConversationSnapshot): FileContextDenial | undefined {
  if (providerTargetMode(selectedProviderTarget(snapshot)) === "observe") return "observe";
  if (snapshot.pendingPrompt) return "pending";
  if (selectedCapability(snapshot)?.features.governed_context === false) return "unsupported";
  return undefined;
}

/** Return an advertised default only when that exact model exists in the selected catalog. */
export function advertisedDefaultModel(target: ProviderTarget | undefined): string | undefined {
  const advertised = target?.advertised?.default_model ?? target?.platform?.default_model ?? target?.capability?.default_model;
  const model = advertised ? providerModels(target).find((entry) => entry.id === advertised) : undefined;
  return providerAvailable(target) && model && !modelUnavailable(model) ? advertised : undefined;
}

/**
 * Explain why the selected Provider has no active exact model. UIX-005: map the availability code through
 * the webview text map first (so CAPABILITY_DISCOVERY_PENDING renders a short, uncut "Model discovery
 * pending"), then fall back to the daemon message, then to the fixed reason text.
 */
export function modelPlaceholder(target: ProviderTarget | undefined): string {
  const text = uiText.modelPlaceholder;
  if (!target) return text.noProvider;
  const mode = providerTargetMode(target);
  if (mode === "observe") return "Observe mode";
  const availability = target.advertised?.availability ?? target.platform?.availability ?? target.capability?.availability;
  if (!availability) return text.unavailable;
  if (availability.code === CAPABILITY_DISCOVERY_PENDING) return text.discoveryPending;
  if (availability.state === "discovering") return availability.message ?? text.discovering;
  // A local platform whose probe failed is a stopped runtime: say so and point at the start surface.
  if (target.platform && availability.code === "DENIED_PLATFORM_UNAVAILABLE") return text.runtimeNotRunning;
  if (availability.state !== "available") return availability.message ?? text.unavailable;
  if (target.advertised?.provider_default_preflight === true) return text.providerDefaultPreflight;
  if (providerModels(target).length === 0) return target.platform ? text.noInstalledModels : text.noAvailableModels;
  return text.ready;
}

/**
 * UIX-005: the full actionable instruction for a placeholder that the option label truncates. Today only the
 * stopped-runtime placeholder ("Runtime not running") carries more than it can show, so the caller surfaces
 * this on the select's title/tooltip; every other placeholder returns undefined (no extra tooltip).
 */
export function modelPlaceholderTitle(target: ProviderTarget | undefined): string | undefined {
  if (!target) return undefined;
  if (providerTargetMode(target) === "observe") return `Observe mode: prompt in ${target.label}; Agent Kaizen records provider-visible activity to the local Kaizen database.`;
  const availability = target.advertised?.availability ?? target.platform?.availability ?? target.capability?.availability;
  if (!availability) return undefined;
  if (target.platform && availability.code === "DENIED_PLATFORM_UNAVAILABLE") return uiText.modelPlaceholder.runtimeNotRunningTitle;
  return undefined;
}

/** Derive effort choices solely from the selected model's advertised metadata. */
export function effortOptions(
  capability: EngineCapabilityView | undefined,
  modelId: string,
  platformId?: string,
  modelCatalogOverride?: EngineCapabilityView["models"],
): Array<{ value: string; label: string }> {
  if (!capability) return [{ value: "", label: uiText.profileSelectors.effortAfterProvider }];
  const platform = selectedLocalPlatform(capability, platformId);
  const efforts = (modelCatalogOverride ?? platform?.models ?? capability?.models ?? []).find((entry) => entry.id === modelId)?.reasoning_efforts ?? [];
  return [{ value: "", label: "Provider default" }, ...efforts.map((value) => ({ value, label: value }))];
}

/** Fail closed for missing capabilities, required catalog models, unavailable providers, and invalid Claude controls. */
export function profileUsable(snapshot: ConversationSnapshot): boolean {
  if (snapshot.composerControls) return snapshot.composerControls.submission.enabled;
  const direct = selectedProviderTarget(snapshot);
  if ((snapshot.providerTargets?.length ?? 0) > 0 && providerTargetMode(direct) !== "driven"
    && !providerTargetRevalidatesOnSend(direct)) return false;
  const capability = selectedCapability(snapshot);
  if (!capability) return false;
  if (direct?.advertised) {
    const selectedModel = snapshot.selectedProfile.model?.trim();
    if (direct.advertised.provider_default_preflight === true && !selectedModel) return true;
    const model = direct.advertised.models.find((entry) => entry.id === selectedModel);
    const effort = snapshot.selectedProfile.reasoning_effort;
    return !!model && modelSendable(model, direct.capability?.id === "local_llm")
      && (effort === undefined || model.reasoning_efforts.includes(effort));
  }
  if (!snapshot.selectedProfile.model?.trim() || !capability.drivable) return false;
  if (capability.id === "local_llm" && (capability.platforms?.length ?? 0) > 0) {
    const platform = selectedLocalPlatform(capability, snapshot.selectedProfile.platform);
    const model = platform?.models.find((entry) => entry.id === snapshot.selectedProfile.model);
    return !!platform && platform.availability.state === "available" && !!model && !modelUnavailable(model);
  }
  const selectedModel = capability.models.find((entry) => entry.id === snapshot.selectedProfile.model);
  if (capability.availability.state === "available" && !selectedModel) return false;
  if (capability.id === "local_llm") return capability.availability.state === "available" ? !!selectedModel && !modelUnavailable(selectedModel) : capability.drivable;
  if (capability.availability.state !== "available" || !selectedModel) return false;
  if (capability.id !== "claude") return true;
  if (!capability.runtime) return capability.drivable;
  const turns = snapshot.selectedProfile.max_turns;
  const advertisedEfforts = selectedModel.reasoning_efforts ?? [];
  const effortUsable = snapshot.selectedProfile.reasoning_effort === undefined || advertisedEfforts.includes(snapshot.selectedProfile.reasoning_effort);
  return capability.runtime.status === "ready" && capability.drivable
    && capability.auth_modes.includes("subscription") && snapshot.selectedProfile.auth_mode === "subscription"
    && effortUsable && !!capability.maxTurns && typeof turns === "number"
    && Number.isSafeInteger(turns) && turns >= capability.maxTurns.min && turns <= capability.maxTurns.max;
}

/** Local sends require a current C11 asset attestation; remote catalogs retain their existing contract. */
function modelSendable(model: CapabilityModelView, requireLocalAttestation: boolean): boolean {
  if (modelUnavailable(model)) return false;
  if (!requireLocalAttestation) return true;
  return model.availability?.state === "available" && model.compatibility === "chat"
    && (model.locations?.length ?? 0) > 0 && typeof model.checked_at === "string";
}

function vendorRank(id: string): number {
  if (id === "claude") return 0;
  if (id === "codex") return 1;
  return 2;
}

function advertisedTargetLocal(target: ProviderTargetView): boolean {
  return target.engine_id === "local_llm";
}

function advertisedTargetRank(target: ProviderTargetView): number {
  if (advertisedTargetLocal(target)) return 3;
  if (target.engine_id === "claude" || target.provider_id === "claude") return 0;
  if (target.engine_id === "codex" || target.provider_id === "codex") return 1;
  return 2;
}

function localProviderLabel(label: string): string {
  const cleaned = label.trim();
  return cleaned.startsWith(uiText.provider.localPrefix) ? cleaned : uiText.provider.localLabel(cleaned);
}
