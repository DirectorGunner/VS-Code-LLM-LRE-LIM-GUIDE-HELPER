/** Capability-backed Service and Model catalog projections for composer controls. */

import type {
  CapabilityModelView,
  ComposerChoiceView,
  ComposerControlActionView,
  ComposerRuntimePlatform,
  EngineCapabilityView,
  LocalPlatformCapabilityView,
  PermissionMode,
  ProfileSelection,
  ProviderTargetView,
} from "./webviewProtocol";
import {
  COMPOSER_SHORT_LIST_LIMIT,
  type ComposerChartInput,
  type ComposerProfileAuthMode,
  type ServiceChoice,
} from "./composer-control-types";
import { unique } from "./composer-control-state";

export function serviceChoices(capabilities: readonly EngineCapabilityView[], targets: readonly ProviderTargetView[]): ServiceChoice[] {
  if (targets.length > 0) {
    return targets
      .map((target, index) => ({ target, index }))
      .sort((left, right) => serviceRank(left.target) - serviceRank(right.target) || left.index - right.index)
      .map(({ target }) => {
        const capability = capabilities.find((entry) => entry.id === target.engine_id);
        const local = target.engine_id === "local_llm";
        const label = local && !target.label.startsWith("Local:") ? `Local: ${target.label}` : target.label;
        const state = serviceState(target);
        return {
          value: `target:${target.id}`,
          label,
          title: [label, target.availability.message ?? target.observation.message, state].filter(Boolean).join("\n"),
          ...(state === "Unavailable" ? { unavailable: true } : {}),
          engineId: target.engine_id,
          targetId: target.id,
          ...(targetPlatform(target.id, capability) ? { platform: targetPlatform(target.id, capability) } : {}),
          drivable: target.drivable,
          availabilityState: target.availability.state,
          ...(target.availability.code ? { availabilityCode: target.availability.code } : {}),
          ...(target.availability.message ? { availabilityMessage: target.availability.message } : {}),
          models: target.models,
          ...(target.default_model ? { defaultModel: target.default_model } : {}),
          ...(capability?.default_reasoning_effort ? { defaultReasoningEffort: capability.default_reasoning_effort } : {}),
          authModes: capability?.auth_modes ?? [],
          permissionModes: capability?.permission_modes ?? [],
          ...(capability?.maxTurns ? { maxTurns: capability.maxTurns } : {}),
          providerDefaultPreflight: target.provider_default_preflight === true,
          local,
        };
      });
  }
  const choices: ServiceChoice[] = [];
  for (const capability of capabilities) {
    if (capability.id !== "local_llm") {
      choices.push(serviceFromCapability(capability));
      continue;
    }
    if ((capability.platforms?.length ?? 0) === 0) {
      choices.push({ ...serviceFromCapability(capability), value: `engine:${capability.id}`, label: localLabel(capability.label), local: true });
      continue;
    }
    for (const platform of capability.platforms ?? []) {
      choices.push({
        value: `local:${platform.id}`,
        label: localLabel(platform.id === "openai_compatible" ? "llama.cpp" : platform.label),
        title: platform.availability.message ?? platform.label,
        ...(platform.availability.state === "available" ? {} : { unavailable: true }),
        engineId: capability.id,
        platform,
        drivable: capability.drivable && platform.availability.state === "available",
        availabilityState: platform.availability.state,
        ...(platform.availability.code ? { availabilityCode: platform.availability.code } : {}),
        ...(platform.availability.message ? { availabilityMessage: platform.availability.message } : {}),
        models: platform.models,
        ...(platform.default_model ? { defaultModel: platform.default_model } : {}),
        ...(capability.default_reasoning_effort ? { defaultReasoningEffort: capability.default_reasoning_effort } : {}),
        authModes: capability.auth_modes,
        permissionModes: capability.permission_modes,
        providerDefaultPreflight: false,
        local: true,
      });
    }
  }
  return choices.sort((left, right) => legacyServiceRank(left.engineId) - legacyServiceRank(right.engineId));
}

function serviceFromCapability(capability: EngineCapabilityView): ServiceChoice {
  return {
    value: `engine:${capability.id}`,
    label: capability.label,
    title: capability.availability.message ?? capability.label,
    ...(capability.availability.state === "available" ? {} : { unavailable: true }),
    engineId: capability.id,
    drivable: capability.drivable,
    availabilityState: capability.availability.state,
    ...(capability.availability.code ? { availabilityCode: capability.availability.code } : {}),
    ...(capability.availability.message ? { availabilityMessage: capability.availability.message } : {}),
    models: capability.models,
    ...(capability.default_model ? { defaultModel: capability.default_model } : {}),
    ...(capability.default_reasoning_effort ? { defaultReasoningEffort: capability.default_reasoning_effort } : {}),
    authModes: capability.auth_modes,
    permissionModes: capability.permission_modes,
    ...(capability.maxTurns ? { maxTurns: capability.maxTurns } : {}),
    providerDefaultPreflight: false,
    local: capability.id === "local_llm",
  };
}

export function resolveSelectedService(input: ComposerChartInput, services: readonly ServiceChoice[]): string | undefined {
  if (input.selectedProviderTargetId) {
    const direct = `target:${input.selectedProviderTargetId}`;
    if (services.some((entry) => entry.value === direct)) return direct;
  }
  if (input.selectedEngine !== "local_llm") {
    const engine = `engine:${input.selectedEngine}`;
    return services.some((entry) => entry.value === engine) ? engine : undefined;
  }
  if (input.selectedProfile.platform) {
    const local = `local:${input.selectedProfile.platform}`;
    return services.some((entry) => entry.value === local) ? local : undefined;
  }
  const localEngine = "engine:local_llm";
  return services.some((entry) => entry.value === localEngine) ? localEngine : undefined;
}

export function serviceProfile(
  service: ServiceChoice,
  current: ProfileSelection,
  requestedModel: string | undefined,
  requestedEffort: string | undefined,
  requestedPermission: PermissionMode,
  requestedAuth?: ComposerProfileAuthMode,
): ProfileSelection {
  const model = requestedModel ? service.models.find((entry) => entry.id === requestedModel) : undefined;
  const permission = service.permissionModes.includes(requestedPermission)
    ? requestedPermission
    : service.permissionModes.includes("plan") ? "plan" : service.permissionModes[0] ?? "plan";
  const auth = requestedAuth && service.authModes.includes(requestedAuth)
    ? requestedAuth
    : service.authModes.includes(current.auth_mode) ? current.auth_mode : service.authModes[0] ?? "none";
  const effort = requestedEffort && model?.reasoning_efforts.includes(requestedEffort)
    ? requestedEffort
    : model?.default_effort && model.reasoning_efforts.includes(model.default_effort)
      ? model.default_effort
      : service.defaultReasoningEffort && model?.reasoning_efforts.includes(service.defaultReasoningEffort)
        ? service.defaultReasoningEffort
        : undefined;
  const maxTurns = service.maxTurns && current.max_turns !== undefined && Number.isSafeInteger(current.max_turns)
    && current.max_turns >= service.maxTurns.min && current.max_turns <= service.maxTurns.max
    ? current.max_turns
    : service.maxTurns?.default;
  return {
    ...(service.platform ? { platform: service.platform.id } : {}),
    ...(model ? { model: model.id } : {}),
    ...(effort ? { reasoning_effort: effort } : {}),
    ...(maxTurns !== undefined ? { max_turns: maxTurns } : {}),
    permission_mode: permission,
    auth_mode: auth,
  };
}

export function boundedChoices<T extends ComposerChoiceView>(
  catalog: readonly T[],
  selected: string | undefined,
  recent: readonly string[],
  limit: number = COMPOSER_SHORT_LIST_LIMIT,
): T[] {
  const byValue = new Map(catalog.map((entry) => [entry.value, entry]));
  const order = unique([...(selected ? [selected] : []), ...recent, ...catalog.map((entry) => entry.value)]);
  return order.flatMap((value) => byValue.get(value) ?? []).slice(0, limit);
}

export function modelChoice(model: CapabilityModelView): ComposerChoiceView {
  const label = modelDisplayLabel(model);
  const unavailable = modelUnavailable(model);
  const details = [label, model.availability?.message, ...(model.locations ?? [])].filter(Boolean).join("\n");
  return { value: model.id, label: unavailable ? `${label} (unavailable)` : label, title: details || label, ...(unavailable ? { unavailable: true } : {}) };
}

export function modelUnavailable(model: CapabilityModelView): boolean {
  return model.availability?.state === "unavailable" || model.compatibility === "non_chat";
}

export function modelRecoveryActions(): ComposerControlActionView[] {
  return [
    { id: "recover-model-location", label: "Find new location...", title: "Find a new location for this unavailable model" },
    { id: "redownload-model", label: "Re-download model...", title: "Re-download this unavailable model" },
    { id: "delete-model-record", label: "Delete model record...", title: "Delete this unavailable model record" },
  ];
}

export function modelDisplayLabel(model: Pick<CapabilityModelView, "id" | "label">): string {
  return model.label && model.label !== model.id ? `${model.label} (${model.id})` : model.id;
}

/** Keep compact selection status focused on the model name while its exact identifier remains in the title authority. */
export function modelSummaryLabel(value: string | undefined): string | undefined {
  if (!value) return undefined;
  const normalized = value.replace(/\\/g, "/");
  return normalized.slice(normalized.lastIndexOf("/") + 1).replace(/-GGUF(?=:|$)/i, "");
}

/** Omit the local ownership qualifier from compact status; the exact Service label remains in the title authority. */
export function serviceSummaryLabel(value: string | undefined): string | undefined {
  return value?.replace(/\s+\(DEVROOT managed\)$/i, "");
}

function serviceState(target: ProviderTargetView): string {
  if (target.drivable && target.availability.state === "available") return "Driven";
  if (target.observation.state === "available" || target.observation.state === "partial") return "Observe";
  if (target.availability.state === "discovering" || target.observation.state === "discovering") return "Discovering";
  return "Unavailable";
}

function serviceRank(target: ProviderTargetView): number {
  if (target.engine_id === "claude" || target.provider_id === "claude") return 0;
  if (target.engine_id === "codex" || target.provider_id === "codex") return 1;
  if (target.engine_id === "local_llm") return 3;
  return 2;
}

function targetPlatform(id: string, capability: EngineCapabilityView | undefined): LocalPlatformCapabilityView | undefined {
  const platformId = id === "ollama" ? "ollama" : id === "llama_cpp" ? "openai_compatible" : id === "transformers" ? "transformers" : undefined;
  return platformId ? capability?.platforms?.find((entry) => entry.id === platformId) : undefined;
}

/** Map only the two Agent Kaizen-manageable local Service identities to their shared Fleet command keys. */
export function serviceRuntimePlatform(service: ServiceChoice): ComposerRuntimePlatform | undefined {
  if (!service.local) return undefined;
  if (service.platform?.id === "ollama" || service.targetId === "ollama") return "ollama";
  if (service.platform?.id === "openai_compatible" || service.targetId === "llama_cpp") return "llama.cpp";
  return undefined;
}

function legacyServiceRank(engineId: string): number {
  return engineId === "claude" ? 0 : engineId === "codex" ? 1 : engineId === "local_llm" ? 3 : 2;
}

export function publicChoice(value: ServiceChoice): ComposerChoiceView {
  return { value: value.value, label: value.label, title: value.title, ...(value.unavailable ? { unavailable: true } : {}) };
}

function localLabel(value: string): string { return value.startsWith("Local:") ? value : `Local: ${value}`; }
export function choice(value: string, label: string): ComposerChoiceView { return { value, label, title: label }; }
export function title(value: string): string { return value.replace(/(^|-)([a-z])/g, (_, prefix: string, letter: string) => `${prefix ? " " : ""}${letter.toUpperCase()}`); }
