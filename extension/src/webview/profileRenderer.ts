/** Capability-driven Provider and Model rendering for the editor-tab composer. */

import type { ComposerRuntimeControlView, ComposerSelectControlId, ComposerSelectControlView, ConversationSnapshot, LocalPlatformId, ProfileSelection, WebviewToHost } from "../webviewProtocol.js";
import { bindCompactSelect, type CompactSelectBinding, type CompactSelectElements } from "./compactSelect.js";
import { uiText } from "./uiText.js";
import {
  advertisedDefaultModel,
  effortOptions,
  modelUnavailable,
  modelPlaceholder,
  modelPlaceholderTitle,
  providerModeReason,
  providerModels,
  providerOptionLabel,
  providerTarget,
  providerTargetMode,
  providerTargets,
  selectedProviderValue,
  type ProviderTarget,
} from "./profileControls.js";

export interface ProfileElements {
  namedProfile: HTMLSelectElement;
  provider: HTMLSelectElement;
  model: HTMLSelectElement;
  effort: HTMLSelectElement;
  permission: HTMLSelectElement;
  auth: HTMLSelectElement;
  authField: HTMLElement;
  maxTurns: HTMLInputElement;
  maxTurnsField: HTMLElement;
  refreshCapabilities: HTMLButtonElement;
  overflow: HTMLDetailsElement;
  selectionSummary: HTMLElement;
  runtimeAction?: HTMLButtonElement;
  profileCompact?: CompactSelectElements;
  providerCompact?: CompactSelectElements;
  modelCompact?: CompactSelectElements;
  effortCompact?: CompactSelectElements;
  permissionCompact?: CompactSelectElements;
}

/** Owns profile DOM reconciliation and emits only complete capability-backed selections. */
export class ProfileRenderer {
  private renderKey = "";
  private readonly compactBindings: CompactSelectBinding[];

  /** Bind immutable selector listeners; snapshot lookup keeps every event scoped to current host state. */
  constructor(
    private readonly elements: ProfileElements,
    private readonly post: (message: WebviewToHost) => void,
    private readonly snapshot: () => ConversationSnapshot | null,
    private readonly onLocalSelectionChange: () => void,
  ) {
    const { namedProfile, provider, model, effort, permission, auth, maxTurns, refreshCapabilities, overflow, runtimeAction } = elements;
    namedProfile.addEventListener("change", () => { this.handleComposerChange("profile", namedProfile); });
    provider.addEventListener("change", () => {
      if (this.handleComposerChange("service", provider)) return;
      const current = this.snapshot();
      const target = current ? providerTarget(current.capabilities, provider.value, current.providerTargets ?? []) : undefined;
      this.localSelectionChanged();
      this.updateProviderDescription(target);
      if (!current || !target) return;
      const mode = providerTargetMode(target);
      const defaultModel = mode === "driven" ? advertisedDefaultModel(target) : undefined;
      const platform = targetPlatform(target);
      const capability = target.capability;
      const targetModels = target.advertised?.models;
      const selectedModel = providerModels(target).find((entry) => entry.id === defaultModel);
      replaceModels(model, target, defaultModel);
      replaceOptions(effort, effortOptions(capability, defaultModel ?? "", platform, targetModels), selectedModel?.default_effort ?? "");
      replacePermissionOptions(permission, capability?.permission_modes ?? [], uiText.profileSelectors.permissionUnavailable, "");
      replaceProfileOptions(auth, capability?.auth_modes ?? [], uiText.profileSelectors.authenticationUnavailable, "");
      this.syncCompactSelectors();
      if (current.selectorsLocked || !capability) return;
      const permissionMode = capability.permission_modes.includes("plan") ? "plan" : capability.permission_modes[0];
      const authMode = capability.auth_modes[0];
      if (!permissionMode || !authMode) return;
      const completeSelection = mode === "observe"
        || (mode === "driven" && (defaultModel !== undefined || target.advertised?.provider_default_preflight === true));
      if (!completeSelection) return;
      this.post({
        type: "profileChange",
        engine: target.advertised?.engine_id ?? capability.id,
        ...(target.advertised ? { targetId: target.advertised.id } : {}),
        profile: {
          ...(platform ? { platform } : {}),
          ...(defaultModel ? { model: defaultModel } : {}),
          ...(selectedModel?.default_effort ? { reasoning_effort: selectedModel.default_effort } : {}),
          ...(mode === "driven" && capability.maxTurns ? { max_turns: capability.maxTurns.default } : {}),
          permission_mode: permissionMode,
          auth_mode: authMode,
        },
      });
    });
    model.addEventListener("change", () => {
      if (this.handleComposerChange("model", model)) return;
      const current = this.snapshot();
      if (!current) return;
      const target = providerTarget(current.capabilities, provider.value, current.providerTargets ?? []);
      const recoveryAction = model.selectedOptions[0]?.dataset.modelRecovery as ModelRecoveryAction | undefined;
      if (recoveryAction && target?.advertised) {
        const selected = current.selectedProfile.model?.trim();
        const selectedModel = providerModels(target).find((entry) => entry.id === selected);
        replaceModels(model, target, selected);
        this.syncCompactSelectors();
        if (selected && modelUnavailable(selectedModel)) {
          this.post({ type: "modelRecovery", action: recoveryAction, targetId: target.advertised.id, modelId: selected });
        }
        return;
      }
      this.localSelectionChanged();
      replaceOptions(effort, effortOptions(target?.capability, model.value, targetPlatform(target), target?.advertised?.models), "");
      this.syncCompactSelectors();
      this.send();
    });
    effort.addEventListener("change", () => {
      if (this.handleComposerChange("effort", effort)) return;
      this.localSelectionChanged();
      this.send();
    });
    permission.addEventListener("change", () => {
      if (this.handleComposerChange("permission", permission)) return;
      this.localSelectionChanged();
      this.send();
    });
    auth.addEventListener("change", () => {
      this.localSelectionChanged();
      this.send();
    });
    maxTurns.addEventListener("change", () => {
      this.localSelectionChanged();
      this.send();
    });
    refreshCapabilities.addEventListener("click", () => {
      overflow.open = false;
      this.post({ type: "refreshCapabilities" });
    });
    runtimeAction?.addEventListener("click", () => {
      const runtime = this.snapshot()?.composerControls?.controls.runtime;
      if (!runtime?.enabled || !runtime.platform) return;
      runtimeAction.disabled = true;
      this.renderKey = "";
      this.post({ type: "localRuntimeAction", action: runtime.action, platform: runtime.platform });
    });
    this.compactBindings = [
      ...(elements.profileCompact ? [bindCompactSelect(namedProfile, elements.profileCompact, 16, "Profile")] : []),
      ...(elements.providerCompact ? [bindCompactSelect(provider, elements.providerCompact, 16, "Service")] : []),
      ...(elements.modelCompact ? [bindCompactSelect(model, elements.modelCompact, 16, "Model")] : []),
      ...(elements.effortCompact ? [bindCompactSelect(effort, elements.effortCompact, 16, "Effort")] : []),
      ...(elements.permissionCompact ? [bindCompactSelect(permission, elements.permissionCompact, 5)] : []),
    ];
  }

  /** Reconcile the selectors and secondary controls from one host snapshot without presentation-layer locks. */
  render(next: ConversationSnapshot): void {
    if (next.composerControls) {
      this.renderComposerChart(next);
      return;
    }
    const { provider, model, effort, permission, auth, authField, maxTurns, maxTurnsField, refreshCapabilities } = this.elements;
    const nextKey = JSON.stringify({
      capabilities: next.capabilities,
      providerTargets: next.providerTargets,
      selectedEngine: next.selectedEngine,
      selectedProviderTargetId: next.selectedProviderTargetId,
      selectedProfile: next.selectedProfile,
      selectorsLocked: next.selectorsLocked,
      profileLegacy: next.conversation?.profileLegacy,
    });
    if (nextKey === this.renderKey) return;
    this.renderKey = nextKey;
    this.renderRuntimeAction(undefined);
    const targets = providerTargets(next.capabilities, next.providerTargets ?? []);
    const selectedProvider = selectedProviderValue(next);
    replaceOptions(provider, [
      { value: "", label: targets.length === 0 ? uiText.profileSelectors.discoverProviders : uiText.profileSelectors.provider },
      ...targets.map((target) => ({ value: target.value, label: providerOptionLabel(target), title: providerModeReason(target) })),
    ], selectedProvider);
    const target = providerTarget(next.capabilities, selectedProvider, next.providerTargets ?? []);
    replaceModels(model, target, next.selectedProfile.model);
    replaceOptions(effort, effortOptions(target?.capability, model.value, targetPlatform(target), target?.advertised?.models), next.selectedProfile.reasoning_effort ?? "");
    replacePermissionOptions(
      permission,
      target?.capability?.permission_modes ?? [],
      target?.capability ? uiText.profileSelectors.permissionUnavailable : uiText.profileSelectors.permissionAfterProvider,
      next.selectedProfile.permission_mode,
    );
    replaceProfileOptions(
      auth,
      target?.capability?.auth_modes ?? [],
      target?.capability ? uiText.profileSelectors.authenticationUnavailable : uiText.profileSelectors.authenticationAfterProvider,
      next.selectedProfile.auth_mode,
    );
    authField.hidden = false;
    const bounds = target?.capability?.id === "claude" ? target.capability.maxTurns : undefined;
    maxTurnsField.hidden = bounds === undefined;
    if (bounds) {
      maxTurns.min = String(bounds.min);
      maxTurns.max = String(bounds.max);
      maxTurns.step = "1";
      maxTurns.value = String(next.selectedProfile.max_turns ?? bounds.default);
      maxTurns.title = `Hard round-trip ceiling (${bounds.min}-${bounds.max})`;
    } else {
      maxTurns.removeAttribute("min");
      maxTurns.removeAttribute("max");
      maxTurns.value = "";
    }
    const mode = providerTargetMode(target);
    for (const select of [provider, model, effort, permission, auth]) select.disabled = false;
    maxTurns.disabled = next.selectorsLocked || mode !== "driven" || bounds === undefined;
    refreshCapabilities.disabled = false;
    this.updateProviderDescription(target);
    this.syncCompactSelectors();
  }

  /** Render the host-owned chart directly; legacy derivation remains only for old serialized/test snapshots. */
  private renderComposerChart(next: ConversationSnapshot): void {
    const chart = next.composerControls;
    if (!chart) return;
    const nextKey = JSON.stringify({ composerControls: chart, selectedProfile: next.selectedProfile, selectorsLocked: next.selectorsLocked });
    if (nextKey === this.renderKey) return;
    this.renderKey = nextKey;
    const { namedProfile, provider, model, effort, permission, authField, maxTurns, maxTurnsField, refreshCapabilities, selectionSummary } = this.elements;
    replaceComposerControlOptions(namedProfile, chart.controls.profile);
    replaceComposerControlOptions(provider, chart.controls.service);
    this.renderRuntimeAction(chart.controls.runtime);
    replaceComposerControlOptions(model, chart.controls.model);
    replaceComposerControlOptions(effort, chart.controls.effort);
    replaceComposerControlOptions(permission, chart.controls.permission);
    authField.hidden = true;
    const target = providerTarget(next.capabilities, selectedProviderValue(next), next.providerTargets ?? []);
    const bounds = target?.capability?.id === "claude" ? target.capability.maxTurns : undefined;
    maxTurnsField.hidden = bounds === undefined;
    if (bounds) {
      maxTurns.min = String(bounds.min);
      maxTurns.max = String(bounds.max);
      maxTurns.step = "1";
      maxTurns.value = String(next.selectedProfile.max_turns ?? bounds.default);
      maxTurns.disabled = next.selectorsLocked;
    } else {
      maxTurns.removeAttribute("min");
      maxTurns.removeAttribute("max");
      maxTurns.value = "";
    }
    const summaryPrefix = document.createElement("span");
    summaryPrefix.className = "composer-selection-prefix";
    summaryPrefix.textContent = "Selected:";
    const summaryFields = chart.selectionSummary.parts.flatMap((part, index) => {
      const field = document.createElement("span");
      field.className = index === chart.selectionSummary.parts.length - 1
        ? "composer-selection-field composer-selection-model"
        : "composer-selection-field";
      field.textContent = part;
      field.title = part;
      if (index === 0) return [field];
      const separator = document.createElement("span");
      separator.className = "composer-selection-separator";
      separator.setAttribute("aria-hidden", "true");
      separator.textContent = " - ";
      return [separator, field];
    });
    const readiness = document.createElement("span");
    readiness.className = "composer-selection-readiness";
    readiness.dataset.state = chart.selectionSummary.readiness.state;
    readiness.textContent = "\u25CF";
    readiness.title = chart.selectionSummary.readiness.title;
    readiness.setAttribute("aria-hidden", "true");
    selectionSummary.replaceChildren(summaryPrefix, ...summaryFields, readiness);
    selectionSummary.title = `${chart.selectionSummary.title}\n${chart.selectionSummary.readiness.title}`;
    selectionSummary.setAttribute("aria-label", `${chart.selectionSummary.title}. ${chart.selectionSummary.readiness.label}. ${chart.selectionSummary.readiness.title}`);
    refreshCapabilities.disabled = false;
    this.syncCompactSelectors();
  }

  /** Render the persistent Service-runtime slot from host authority; legacy snapshots degrade disabled. */
  private renderRuntimeAction(control: ComposerRuntimeControlView | undefined): void {
    const button = this.elements.runtimeAction;
    if (!button) return;
    button.hidden = false;
    button.textContent = control?.action === "stop" ? "\u25A0" : "\u25B6";
    button.disabled = control?.enabled !== true;
    button.dataset.action = control?.action ?? "start";
    button.dataset.state = control?.state ?? "unavailable";
    button.title = control?.title ?? "Select a Service to manage its local runtime.";
    button.setAttribute("aria-label", control?.ariaLabel ?? button.title);
  }

  /** Route chart menu selections/actions without reconstructing profiles in the webview. */
  private handleComposerChange(control: ComposerSelectControlId, select: HTMLSelectElement): boolean {
    const current = this.snapshot();
    const chart = current?.composerControls;
    if (!current || !chart) return false;
    const selected = select.selectedOptions[0];
    const action = selected?.dataset.composerAction;
    replaceComposerControlOptions(select, chart.controls[control]);
    this.syncCompactSelectors();
    if (action === `more:${control}` && (control === "profile" || control === "service" || control === "model")) {
      this.post({ type: "composerMore", control });
      return true;
    }
    if (action) {
      this.post({ type: "composerAction", action: action as import("../webviewProtocol.js").ComposerControlActionView["id"] });
      return true;
    }
    const value = selected?.value.trim();
    if (!value || !chart.controls[control].options.some((option) => option.value === value)) return true;
    this.localSelectionChanged();
    this.post({ type: "composerSelect", control, value });
    return true;
  }

  /** Invalidate local DOM exploration and gate submission until the host renders its authoritative selection. */
  private localSelectionChanged(): void {
    this.renderKey = "";
    this.onLocalSelectionChange();
  }

  /** Reconcile compact shells after any native option, selection, title, or disabled-state change. */
  private syncCompactSelectors(): void {
    for (const binding of this.compactBindings ?? []) binding.sync();
  }

  /** Keep compact Provider accessibility text aligned with the currently visible local choice. */
  private updateProviderDescription(target: ProviderTarget | undefined): void {
    const title = target
      ? uiText.profileSelectors.providerTitle(providerOptionLabel(target), providerModeReason(target))
      : uiText.profileSelectors.providerTitleEmpty;
    this.elements.provider.title = title;
    this.elements.provider.setAttribute("aria-label", title);
  }

  /** Publish the exact current selection when selectors are unlocked; empty optional values are omitted. */
  private send(): void {
    const current = this.snapshot();
    if (!current || current.selectorsLocked) return;
    const { provider, model, effort, permission, auth, maxTurns, maxTurnsField } = this.elements;
    const target = providerTarget(current.capabilities, provider.value, current.providerTargets ?? []);
    const mode = providerTargetMode(target);
    if (!target?.capability || mode === "observe" || mode === "discovering") return;
    const permissionMode = target.capability.permission_modes.find((value) => value === permission.value);
    const authMode = target.capability.auth_modes.find((value) => value === auth.value);
    if (!permissionMode || !authMode) return;
    const modelId = model.value.trim();
    const selectedModel = providerModels(target).find((entry) => entry.id === modelId);
    const providerDefault = target.advertised?.provider_default_preflight === true && modelId.length === 0;
    if (!selectedModel && !providerDefault) return;
    if (effort.value && !selectedModel?.reasoning_efforts.includes(effort.value)) return;
    const profile: ProfileSelection = {
      ...(targetPlatform(target) ? { platform: targetPlatform(target) } : {}),
      ...(selectedModel ? { model: selectedModel.id } : {}),
      ...(effort.value && selectedModel ? { reasoning_effort: effort.value } : {}),
      ...(!maxTurnsField.hidden && Number.isSafeInteger(maxTurns.valueAsNumber) ? { max_turns: maxTurns.valueAsNumber } : {}),
      permission_mode: permissionMode,
      auth_mode: authMode,
    };
    this.post({
      type: "profileChange",
      engine: target.advertised?.engine_id ?? target.capability.id,
      ...(target.advertised ? { targetId: target.advertised.id } : {}),
      profile,
    });
  }
}

/** The default Model tooltip restored whenever a placeholder carries no extra actionable instruction. */
const MODEL_SELECT_TITLE = "Select the model for the next reply";
type ModelRecoveryAction = "relink" | "redownload" | "delete";

/** Replace Model with one state row and the exact selected Provider catalog. */
function replaceModels(select: HTMLSelectElement, target: ProviderTarget | undefined, selected: string | undefined): void {
  const models = providerModels(target);
  const advertised = models.some((entry) => entry.id === selected);
  const stale = selected && !advertised ? [{ value: selected, label: `${selected} (unavailable)` }] : [];
  const selectedEntry = advertised ? models.find((entry) => entry.id === selected) : undefined;
  const unavailable = modelUnavailable(selectedEntry);
  const recoveryActions: Array<{ value: string; label: string; modelRecovery: ModelRecoveryAction }> = unavailable && target?.advertised ? [
    { value: "__kaizen_model_relink__", label: uiText.modelRecovery.findLocation, modelRecovery: "relink" },
    { value: "__kaizen_model_redownload__", label: uiText.modelRecovery.redownload, modelRecovery: "redownload" },
    { value: "__kaizen_model_delete__", label: uiText.modelRecovery.deleteRecord, modelRecovery: "delete" },
  ] : [];
  replaceOptions(select, [
    { value: "", label: modelPlaceholder(target) },
    ...stale,
    ...models.map((entry) => ({
      value: entry.id,
      label: modelUnavailable(entry) ? uiText.modelRecovery.unavailableLabel(modelLabel(entry)) : modelLabel(entry),
      title: modelUnavailable(entry) ? modelDetails(entry) : modelLabel(entry),
    })),
    ...recoveryActions,
  ], advertised || stale.length > 0 ? selected ?? "" : "");
  // UIX-079: the title carries the full untruncated current value when a model is selected; otherwise the
  // compact state row keeps the adjacent action option and placeholder tooltip carrying recovery guidance.
  const selectedFull = selectedEntry
    ? (unavailable ? modelDetails(selectedEntry) : modelLabel(selectedEntry))
    : stale.length > 0 ? stale[0].label : undefined;
  const placeholderTitle = modelPlaceholderTitle(target);
  select.title = selectedFull ? uiText.profileSelectors.modelTitle(selectedFull) : placeholderTitle ?? MODEL_SELECT_TITLE;
}

/** Render exact advertised values or one selectable, non-mutating explanation. */
function replaceProfileOptions(select: HTMLSelectElement, values: ReadonlyArray<string>, placeholder: string, selected: string): void {
  replaceOptions(
    select,
    values.length > 0 ? values.map((value) => ({ value, label: title(value) })) : [{ value: "", label: placeholder }],
    values.includes(selected) ? selected : "",
  );
}

/**
 * UIX-010/079: Permission renders exact advertised modes, or pre-selection a compact truthful closed label
 * with the full placeholder sentence kept as inert option text in the open menu. The full current value
 * always rides the select title and aria-label so the closed label may truncate without losing truth.
 */
function replacePermissionOptions(select: HTMLSelectElement, values: ReadonlyArray<string>, placeholder: string, selected: string): void {
  if (values.length > 0) {
    replaceOptions(select, values.map((value) => ({ value, label: title(value) })), values.includes(selected) ? selected : "");
  } else {
    replaceOptions(select, [
      { value: "", label: uiText.profileSelectors.permissionClosed },
      { value: "", label: placeholder, disabled: true },
    ], "");
  }
  const currentValue = values.length === 0 ? placeholder : title(values.includes(selected) ? selected : values[0]);
  const full = uiText.profileSelectors.permissionTitle(currentValue);
  select.title = full;
  select.setAttribute("aria-label", full);
}

/** Replace select options atomically and preserve an exact selected value without first-item substitution. */
function replaceOptions(select: HTMLSelectElement, items: Array<{ value: string; label: string; title?: string; disabled?: boolean; modelRecovery?: ModelRecoveryAction; composerAction?: string }>, selected: string): void {
  const selectedIndex = items.findIndex((item) => !item.disabled && item.value === selected);
  select.replaceChildren(...items.map((item, index) => {
    const option = document.createElement("option");
    option.value = item.value;
    option.textContent = item.label;
    option.selected = index === selectedIndex;
    if (item.disabled) option.disabled = true;
    if (item.title) option.title = item.title;
    if (item.modelRecovery) option.dataset.modelRecovery = item.modelRecovery;
    if (item.composerAction) option.dataset.composerAction = item.composerAction;
    return option;
  }));
  // Browsers select the first option when no option declares itself selected. Restore the host's exact
  // no-selection state so an advertised Service or Model never becomes current merely by being first.
  select.selectedIndex = selectedIndex;
}

/** Materialize one host control as native options plus explicit More/action rows for the compact shell. */
function replaceComposerControlOptions(select: HTMLSelectElement, control: ComposerSelectControlView): void {
  replaceOptions(select, [
    ...control.options.map((option) => ({ value: option.value, label: option.label, title: option.title })),
    ...(control.hasMore ? [{ value: `__kaizen_more_${control.id}__`, label: "More...", title: `Search all ${control.label} options`, composerAction: `more:${control.id}` }] : []),
    ...control.actions.map((action) => ({ value: `__kaizen_action_${action.id}__`, label: action.label, title: action.title, composerAction: action.id })),
  ], control.selectedValue ?? "");
  select.disabled = !control.enabled;
  select.title = control.enabled ? `Select ${control.label}` : control.disabledReason ?? `${control.label} is unavailable`;
  select.setAttribute("aria-label", select.title);
}

/** Map attested direct local targets to the existing local engine profile contract. */
function targetPlatform(target: ProviderTarget | undefined): LocalPlatformId | undefined {
  if (target?.platform) return target.platform.id;
  if (target?.advertised?.id === "ollama") return "ollama";
  if (target?.advertised?.id === "llama_cpp") return "openai_compatible";
  if (target?.advertised?.id === "transformers") return "transformers";
  return undefined;
}

/** Full model identity used by the native option and compact-select tooltip. */
function modelLabel(model: { id: string; label: string }): string {
  return model.label && model.label !== model.id ? `${model.label} (${model.id})` : model.id;
}

/** UIX-088 full unavailable tooltip, including every bounded persisted location and latest denial. */
function modelDetails(model: ReturnType<typeof providerModels>[number]): string {
  return uiText.modelRecovery.details(
    modelLabel(model), model.locations ?? [], model.checked_at, model.availability?.code, model.availability?.message,
  );
}

/** Convert a protocol identifier into a compact human-readable selector label. */
function title(value: string): string {
  return value.replace(/(^|-)([a-z])/g, (_, prefix: string, letter: string) => `${prefix ? " " : ""}${letter.toUpperCase()}`);
}
