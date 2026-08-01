/** Declarative chart, readiness, and selection projection for composer controls. */

import type {
  CapabilityModelView,
  ComposerChoiceView,
  ComposerControlActionView,
  ComposerControlChartView,
  ComposerRuntimeControlView,
  ComposerSelectControlId,
  ComposerSelectControlView,
  PermissionMode,
  ProfileSelection,
} from "./webviewProtocol";
import {
  COMPOSER_PROFILE_OTHER_LIMIT,
  COMPOSER_SHORT_LIST_LIMIT,
  type ComposerChartInput,
  type ComposerProfileCreationTarget,
  type ComposerSelectionResolution,
  type ServiceChoice,
} from "./composer-control-types";
import {
  compareProfileRecency,
  normalizeComposerState,
  profileAuthMode,
} from "./composer-control-state";
import {
  boundedChoices,
  choice,
  modelChoice,
  modelDisplayLabel,
  modelRecoveryActions,
  modelSummaryLabel,
  modelUnavailable,
  publicChoice,
  resolveSelectedService,
  serviceChoices,
  serviceProfile,
  serviceRuntimePlatform,
  serviceSummaryLabel,
  title,
} from "./composer-control-catalog";

/** Build the complete host-owned composer legend and its bounded Service/Model short lists. */
export function buildComposerControlChart(input: ComposerChartInput): ComposerControlChartView {
  const state = normalizeComposerState(input.state);
  const services = serviceChoices(input.capabilities, input.providerTargets);
  const selectedServiceValue = resolveSelectedService(input, services);
  const selectedService = services.find((entry) => entry.value === selectedServiceValue);
  const selectedModel = input.selectedProfile.model
    ? selectedService?.models.find((entry) => entry.id === input.selectedProfile.model)
    : undefined;
  const serviceOptions = boundedChoices(services, selectedServiceValue, state.mru.services);
  const modelCatalog = selectedService?.models.map(modelChoice) ?? [];
  const modelOptions = boundedChoices(modelCatalog, input.selectedProfile.model, selectedServiceValue ? state.mru.modelsByService[selectedServiceValue] ?? [] : []);
  const selectedModelValue = selectedService ? input.selectedProfile.model : undefined;
  const selectedModelLabel = selectedModel ? modelDisplayLabel(selectedModel) : selectedModelValue;
  const selectedModelSummaryLabel = modelSummaryLabel(selectedModel?.label || selectedModelValue);
  const selectedServiceLabel = selectedService?.label;
  const selectedServiceSummaryLabel = serviceSummaryLabel(selectedServiceLabel);
  const selectedEfforts = selectedModel?.reasoning_efforts ?? [];
  const effortOptions = selectedEfforts.map((value) => choice(value, title(value)));
  const permissionOptions = (selectedService?.permissionModes ?? []).map((value) => choice(value, title(value)));
  const profileAuthModes = (selectedService?.authModes ?? []).flatMap((mode) => profileAuthMode(mode) ?? []);
  const profileApplicable = !!selectedService && profileAuthModes.length > 0;
  const profiles = selectedServiceValue
    ? state.profiles.filter((entry) => entry.serviceValue === selectedServiceValue && profileAuthModes.includes(entry.authMode))
    : [];
  const selectedNamedProfileId = selectedServiceValue ? state.selectedProfileByService[selectedServiceValue] : undefined;
  const selectedNamedProfile = profiles.find((entry) => entry.id === selectedNamedProfileId);
  const profileRecent = profiles
    .filter((entry) => entry.id !== selectedNamedProfileId)
    .sort(compareProfileRecency)
    .map((entry) => entry.id);
  const profileOptions = boundedChoices(
    profiles.map((entry) => choice(entry.id, entry.name)),
    selectedNamedProfileId,
    profileRecent,
    COMPOSER_PROFILE_OTHER_LIMIT + (selectedNamedProfile ? 1 : 0),
  );
  const profileActions: ComposerControlActionView[] = profileApplicable ? [
    {
      id: "create-profile",
      label: "New Profile...",
      title: `Create a named API-key or subscription Profile for ${selectedServiceLabel ?? "this Service"}`,
    },
    {
      id: "transfer-profiles",
      label: "Import or Export...",
      title: "Import an encrypted Profile bundle or export Profiles with a one-time passphrase",
    },
  ] : [];
  const profile = selectControl(
    "profile", "Profile", profileApplicable, !input.selectorsLocked && profileApplicable,
    profileOptions, selectedNamedProfile?.id, selectedNamedProfile?.name,
    !selectedService ? "Select a Service" : profileApplicable ? undefined : "The selected Service does not use API-key or subscription Profiles",
    profiles.length, profileActions,
  );
  const service = selectControl(
    "service", "Service", true, !input.selectorsLocked && services.length > 0,
    serviceOptions, selectedServiceValue, selectedServiceLabel,
    services.length === 0 ? "No services are advertised" : undefined, services.length,
  );
  const runtime = runtimeControl(selectedService, input);
  const modelApplicable = !!selectedService;
  const modelActions = selectedModel && modelUnavailable(selectedModel) && selectedService?.targetId ? modelRecoveryActions() : [];
  const model = selectControl(
    "model", "Model", modelApplicable, !input.selectorsLocked && modelCatalog.length > 0,
    modelOptions, selectedModelValue, selectedModelLabel,
    !selectedService ? "Select a Service" : modelCatalog.length === 0 ? "No models are advertised for this Service" : undefined,
    modelCatalog.length, modelActions,
  );
  const effortApplicable = !!selectedModel && selectedEfforts.length > 0;
  const effort = selectControl(
    "effort", "Effort", effortApplicable, !input.selectorsLocked && effortApplicable,
    effortOptions, input.selectedProfile.reasoning_effort,
    input.selectedProfile.reasoning_effort ? title(input.selectedProfile.reasoning_effort) : undefined,
    effortApplicable ? undefined : "The selected Model does not advertise Effort options",
  );
  const permissionApplicable = !!selectedService;
  const permission = selectControl(
    "permission", "Permissions", permissionApplicable, !input.selectorsLocked && permissionOptions.length > 0,
    permissionOptions, input.selectedProfile.permission_mode, title(input.selectedProfile.permission_mode),
    permissionOptions.length === 0 ? "No Permissions are advertised for this Service" : undefined,
  );
  const summaryParts = [selectedNamedProfile?.name, selectedServiceSummaryLabel, selectedModelSummaryLabel].filter((value): value is string => !!value);
  const summaryTitleParts = [selectedNamedProfile?.name, selectedServiceLabel, selectedModelLabel].filter((value): value is string => !!value);
  const summary = summaryParts.join(" - ");
  const summaryTitle = summaryTitleParts.join(" - ");
  const readiness = composerReadiness(selectedService, selectedModel, input.selectedProfile, runtime, input.localRuntimeStates !== undefined);
  return {
    version: 1,
    shortListLimit: COMPOSER_SHORT_LIST_LIMIT,
    rows: {
      primary: ["profile", "service", "runtime", "model", "effort", "files"],
      secondarySummary: ["profile", "service", "model"],
      secondaryActions: ["permission", "send"],
    },
    controls: { profile, service, runtime, model, effort, permission },
    selectionSummary: {
      text: `Selected:${summary ? ` ${summary}` : ""}`,
      title: `Selected:${summaryTitle ? ` ${summaryTitle}` : ""}`,
      parts: summaryParts,
      readiness,
    },
    submission: {
      enabled: !input.selectorsLocked && readiness.state === "ready",
      code: readiness.code,
      title: readiness.title,
    },
  };
}

/** Resolve one exact ready/not-ready verdict from the same host authority that owns Send. */
function composerReadiness(
  service: ServiceChoice | undefined,
  model: CapabilityModelView | undefined,
  profile: ProfileSelection,
  runtime: ComposerRuntimeControlView,
  runtimeStateKnown: boolean,
): ComposerControlChartView["selectionSummary"]["readiness"] {
  const notReady = (code: string, title: string): ComposerControlChartView["selectionSummary"]["readiness"] => ({
    state: "not-ready", code, label: "Not ready", title,
  });
  if (!service) return notReady("DENIED_SERVICE_REQUIRED", "Not ready: select a Service.");
  if (runtime.applicable && runtimeStateKnown && runtime.state !== "owned" && runtime.state !== "external") {
    return notReady(
      runtime.state === "starting" || runtime.state === "stopping" ? "RUNTIME_TRANSITIONING" : "DENIED_RUNTIME_NOT_RUNNING",
      runtime.state === "starting" ? "Not ready: the selected Service runtime is starting."
        : runtime.state === "stopping" ? "Not ready: the selected Service runtime is stopping."
          : "Not ready: start the selected Service runtime.",
    );
  }
  const revalidatesOnSend = service.availabilityCode === "PROVIDER_RUNTIME_SELECTED"
    || service.availabilityCode === "CAPABILITY_DISCOVERY_PENDING";
  if ((!service.drivable || service.availabilityState !== "available") && !revalidatesOnSend) {
    return notReady(
      service.availabilityCode ?? "DENIED_SERVICE_UNAVAILABLE",
      `Not ready: ${service.availabilityMessage ?? `${service.label} is unavailable.`}`,
    );
  }
  if (!model && !service.providerDefaultPreflight) return notReady("DENIED_MODEL_REQUIRED", "Not ready: select a Model.");
  if (model && modelUnavailable(model)) {
    return notReady(model.availability?.code ?? "DENIED_MODEL_UNAVAILABLE", model.availability?.message ?? "Not ready: the selected Model is unavailable.");
  }
  if (model && service.local && service.targetId && (
    model.availability?.state !== "available" || model.compatibility !== "chat"
    || (model.locations?.length ?? 0) === 0 || typeof model.checked_at !== "string"
  )) {
    return notReady("DENIED_MODEL_ATTESTATION_REQUIRED", "Not ready: verify the selected local Model location and chat compatibility.");
  }
  if (profile.reasoning_effort !== undefined && !model?.reasoning_efforts.includes(profile.reasoning_effort)) {
    return notReady("DENIED_REASONING_EFFORT_UNAVAILABLE", "Not ready: select an Effort advertised by the selected Model.");
  }
  if (!service.permissionModes.includes(profile.permission_mode)) {
    return notReady("DENIED_PERMISSION_MODE_UNAVAILABLE", "Not ready: select Permissions advertised by the selected Service.");
  }
  if (!service.authModes.includes(profile.auth_mode)) {
    return notReady("DENIED_AUTH_MODE_UNAVAILABLE", "Not ready: select a valid Profile for the selected Service.");
  }
  return {
    state: "ready",
    code: revalidatesOnSend ? "READY_REVALIDATION_REQUIRED" : "READY",
    label: "Ready",
    title: revalidatesOnSend
      ? "Ready: the selected Service, runtime, and Model are armed; Send will revalidate the live endpoint before submission."
      : "Ready: the selected Service and Model can accept a message.",
  };
}

/** Derive one persistent runtime action exclusively from the selected Service and Fleet ownership truth. */
function runtimeControl(selectedService: ServiceChoice | undefined, input: ComposerChartInput): ComposerRuntimeControlView {
  const platform = selectedService ? serviceRuntimePlatform(selectedService) : undefined;
  if (!selectedService) {
    const title = "Select a Service to manage its local runtime.";
    return { id: "runtime", applicable: false, enabled: false, action: "start", state: "unavailable", title, ariaLabel: title };
  }
  if (!platform) {
    const title = `${selectedService.label} does not expose an Agent Kaizen-managed local runtime.`;
    return { id: "runtime", applicable: false, enabled: false, action: "start", state: "unavailable", title, ariaLabel: title };
  }
  const label = platform === "ollama" ? "Ollama" : "llama.cpp";
  const runState = input.localRuntimeStates?.[platform] ?? false;
  const activity = input.localRuntimeActivity?.platform === platform ? input.localRuntimeActivity.state : undefined;
  const state = activity === "starting" || activity === "stopping"
    ? activity
    : runState === "owned" || runState === "external"
      ? runState
      : activity === "cancelled" || activity === "failed"
        ? activity
        : "stopped";
  const action = state === "owned" || state === "external" || state === "stopping" ? "stop" : "start";
  const enabled = state === "owned" || state === "stopped" || state === "cancelled" || state === "failed";
  const title = state === "owned"
    ? `Stop the selected ${label} runtime. Agent Kaizen will stop only the runtime terminal it owns.`
    : state === "external"
      ? `${label} is running at an external endpoint. Agent Kaizen did not start it and will not stop it.`
      : state === "starting"
        ? `Starting the selected ${label} runtime.`
        : state === "stopping"
          ? `Stopping the selected ${label} runtime.`
          : state === "failed"
            ? `Start the selected ${label} runtime. The previous start did not complete.`
            : state === "cancelled"
              ? `Start the selected ${label} runtime. The previous readiness wait was cancelled.`
              : `Start the selected ${label} runtime.`;
  return { id: "runtime", applicable: true, enabled, action, state, platform, title, ariaLabel: title };
}

/** Return the full host catalog for native searchable More selectors; the webview never reconstructs it. */
export function composerFullChoices(input: ComposerChartInput, control: "profile" | "service" | "model"): ComposerChoiceView[] {
  const services = serviceChoices(input.capabilities, input.providerTargets);
  if (control === "service") return services.map(publicChoice);
  const selected = services.find((entry) => entry.value === resolveSelectedService(input, services));
  if (control === "profile") {
    if (!selected) return [];
    const state = normalizeComposerState(input.state);
    const authModes = selected.authModes.flatMap((mode) => profileAuthMode(mode) ?? []);
    const selectedId = state.selectedProfileByService[selected.value];
    return state.profiles
      .filter((entry) => entry.serviceValue === selected.value && authModes.includes(entry.authMode))
      .sort((left, right) => left.id === selectedId ? -1 : right.id === selectedId ? 1 : compareProfileRecency(left, right))
      .map((entry) => choice(entry.id, entry.name));
  }
  return selected?.models.map(modelChoice) ?? [];
}

/** Return the current exact Service identity used by MRU, profiles, and selector resolution. */
export function composerSelectedServiceValue(input: ComposerChartInput): string | undefined {
  const services = serviceChoices(input.capabilities, input.providerTargets);
  return resolveSelectedService(input, services);
}

/** Resolve the selected Service's eligible named-profile creation contract. */
export function composerProfileCreationTarget(input: ComposerChartInput): ComposerProfileCreationTarget | undefined {
  const services = serviceChoices(input.capabilities, input.providerTargets);
  const selected = services.find((entry) => entry.value === resolveSelectedService(input, services));
  if (!selected) return undefined;
  const authModes = selected.authModes.flatMap((mode) => profileAuthMode(mode) ?? []);
  return authModes.length > 0 ? { serviceValue: selected.value, serviceLabel: selected.label, authModes } : undefined;
}

/** Resolve one advertised control value to a complete capability-backed profile mutation. */
export function resolveComposerSelection(
  input: ComposerChartInput,
  control: ComposerSelectControlId,
  value: string,
): ComposerSelectionResolution | undefined {
  const state = normalizeComposerState(input.state);
  const services = serviceChoices(input.capabilities, input.providerTargets);
  const currentServiceValue = resolveSelectedService(input, services);
  const service = control === "service"
    ? services.find((entry) => entry.value === value)
    : services.find((entry) => entry.value === currentServiceValue);
  if (!service) return undefined;
  const selectedNamedProfileId = state.selectedProfileByService[service.value];
  const selectedNamedProfile = state.profiles.find((entry) =>
    entry.id === selectedNamedProfileId && entry.serviceValue === service.value && service.authModes.includes(entry.authMode));
  let namedProfile = selectedNamedProfile;
  let requestedModel = control === "service"
    ? service.defaultModel
    : input.selectedProfile.model;
  let requestedEffort = input.selectedProfile.reasoning_effort;
  let requestedPermission = input.selectedProfile.permission_mode;
  if (control === "model") {
    const model = service.models.find((entry) => entry.id === value);
    if (!model) return undefined;
    requestedModel = model.id;
    requestedEffort = model.default_effort;
  } else if (control === "effort") {
    const model = service.models.find((entry) => entry.id === requestedModel);
    if (!model?.reasoning_efforts.includes(value)) return undefined;
    requestedEffort = value;
  } else if (control === "permission") {
    if (!service.permissionModes.includes(value as PermissionMode)) return undefined;
    requestedPermission = value as PermissionMode;
  } else if (control === "profile") {
    const exact = state.profiles.find((entry) => entry.id === value && entry.serviceValue === service.value && service.authModes.includes(entry.authMode));
    if (!exact) return undefined;
    namedProfile = exact;
  }
  const profile = serviceProfile(
    service,
    input.selectedProfile,
    requestedModel,
    requestedEffort,
    requestedPermission,
    namedProfile?.authMode,
  );
  return {
    engine: service.engineId,
    ...(service.targetId ? { targetId: service.targetId } : {}),
    profile,
    serviceValue: service.value,
    ...(profile.model ? { modelValue: profile.model } : {}),
    ...(namedProfile ? { namedProfileId: namedProfile.id } : {}),
  };
}

function selectControl(
  id: ComposerSelectControlView["id"],
  label: ComposerSelectControlView["label"],
  applicable: boolean,
  enabled: boolean,
  options: ComposerChoiceView[],
  selectedValue?: string,
  selectedLabel?: string,
  disabledReason?: string,
  totalOptions = options.length,
  actions: ComposerControlActionView[] = [],
): ComposerSelectControlView {
  return {
    id, label, applicable, enabled,
    ...(disabledReason ? { disabledReason } : {}),
    ...(selectedValue ? { selectedValue } : {}),
    ...(selectedLabel ? { selectedLabel } : {}),
    options,
    actions,
    totalOptions,
    hasMore: totalOptions > options.length,
  };
}
