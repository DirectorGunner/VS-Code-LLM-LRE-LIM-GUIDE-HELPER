/** Conversation controller Capabilities responsibilities. */

import {
  randomUUID,
} from "node:crypto";
import {
  capabilityView,
} from "./capabilityCatalog";
import {
  ModelIoReplyAttribution,
} from "./conversationHistory";
import {
  addComposerNamedProfile,
  buildComposerControlChart,
  composerFullChoices,
  composerProfileCreationTarget,
  composerSelectedServiceValue,
  normalizeComposerState,
  rememberComposerState,
  resolveComposerSelection,
  sanitizeComposerProfileName,
  type ComposerChartInput,
} from "./composerControlChart";
import {
  ActiveConversation,
  assertOk,
  cleanOptional,
  drivenMetadata,
  errorBanner,
  errorText,
  responseBanner,
} from "./conversationControllerSupport";
import type {
  CapabilitiesResult,
  ConversationProfile,
  EngineCapability,
  ProviderTargetCapability,
} from "./sessionTypes";
import type {
  ComposerRuntimePlatform,
  ProfileSelection,
  StatusFeedStep,
  ThreadRating,
} from "./webviewProtocol";
import {
  CAPABILITY_CACHE_KEY,
  CAPABILITY_DISCOVERY_PENDING,
  STATUS_FEED_LIMIT,
  CapabilityLoadState,
  CapabilityHydration,
  capabilityDiscoveryPending,
  providerTargetView,
  sameProfile,
  threadRatingMetadata,
  ModelRecoveryRequest,
} from "./conversation-contracts";
import type { WorkspaceHealthView } from "./healthProjection";

import { ConversationControllerBase } from "./conversation-controller-base";

export abstract class ConversationControllerCapabilities extends ConversationControllerBase {

  /** Re-read the daemon's shared capability snapshot after another panel completed the expensive probe. */
  async reloadCapabilitiesFromSharedRuntime(): Promise<void> {
    const hydration = await this.hydrateFromSnapshot();
    if (!hydration.hydrated) await this.loadCapabilities(false);
    this.broadcast();
  }

  /** Validate one unavailable persisted row before invoking any host-native recovery surface. */
  protected async recoverUnavailableModel(action: ModelRecoveryRequest["action"], targetId: string, modelId: string): Promise<void> {
    if (this.pendingPrompt || this.lifecyclePending || this.active?.controller === "externally_controlled") {
      return this.denyLocal("Model recovery is unavailable while a conversation action is in progress", "DENIED_MODEL_RECOVERY_NOT_IDLE");
    }
    const target = this.profiles.providerTargets().find((entry) => entry.id === targetId);
    const model = target?.models.find((entry) => entry.id === modelId);
    if (!target || !model || (model.availability?.state !== "unavailable" && model.compatibility !== "non_chat")) {
      return this.denyLocal("Use Detect Services and select one unavailable persisted model", "DENIED_MODEL_RECOVERY_TARGET");
    }
    if (!this.recoverModel) return this.denyLocal("Model recovery is unavailable in this host", "DENIED_MODEL_RECOVERY_UNAVAILABLE");
    try {
      const changed = await this.recoverModel({
        action,
        targetId,
        model: {
          ...model,
          reasoning_efforts: [...(model.reasoning_efforts ?? [])],
          ...(model.runtime_ids ? { runtime_ids: [...model.runtime_ids] } : {}),
          ...(model.locations ? { locations: [...model.locations] } : {}),
          ...(model.availability ? { availability: { ...model.availability } } : {}),
        },
      });
      if (!changed) return;
      const hydration = await this.hydrateFromSnapshot();
      if (!hydration.hydrated) await this.loadCapabilities(false);
      this.banner = undefined;
      this.broadcast();
    } catch (error) {
      this.denyLocal(`Model recovery failed: ${errorText(error)}`, "DENIED_MODEL_RECOVERY_FAILED");
    }
  }

  /** Refresh engine capabilities while preserving valid selections and surfacing catalog drift. `force`
   * (only with `refresh`) bypasses the daemon TTL fresh-gate for an explicit user-driven discovery so a
   * stale-but-fresh snapshot is still re-probed. */
  protected async loadCapabilities(refresh: boolean, progressive = false, force = false): Promise<CapabilityLoadState> {
    try {
      const response = await this.client.capabilities(refresh, force && refresh);
      if (response.status !== "OK") {
        if (!progressive) this.workspaceTargeting = undefined;
        this.profiles.markDiscoveryFailed();
        const failure = responseBanner(response, "Capability discovery failed");
        // A structured live denial cannot hydrate a cold composer; use the same snapshot -> memento fallback as an outage.
        const forceSnapshot = refresh && force && this.snapshotCapabilities !== undefined;
        const hydration: CapabilityHydration = !progressive && (forceSnapshot || this.profiles.capabilities().length === 0)
          ? await this.hydrateCapabilityFallback(forceSnapshot)
          : { hydrated: false };
        this.banner = progressive
          ? { message: `${failure.message}. Available engines remain usable; use Refresh to retry discovery.`, code: failure.code ?? "CAPABILITY_DISCOVERY_FAILED" }
          : hydration.hydrated
          ? undefined
          : hydration.failure ?? failure;
        return "failed";
      }
      this.workspaceTargeting = response.workspace_targeting;
      const pending = capabilityDiscoveryPending(response);
      const catalog = this.profiles.updateCatalog(
        Array.isArray(response.engines) ? response.engines : [],
        this.active !== null || this.pendingPrompt,
        Array.isArray(response.provider_targets) ? response.provider_targets : [],
      );
      // A live catalog supersedes any cached-stale rendering and re-caches the last-good catalog.
      this.capabilitiesStale = false;
      if (this.profiles.capabilities().length > 0) this.persistCapabilityCache(response.engines, response.provider_targets);
      if (catalog.unavailableModel) {
        this.banner = { message: "The selected Claude model is no longer available; choose a model from the refreshed catalog", code: "DENIED_MODEL_UNAVAILABLE" };
      } else if (pending) {
        this.banner = { message: "Provider discovery is still running. Available engines remain usable; use Refresh if discovery stays pending.", code: CAPABILITY_DISCOVERY_PENDING };
      } else if (catalog.recovered || this.banner?.code === "DENIED_MODEL_UNAVAILABLE" || this.banner?.code === CAPABILITY_DISCOVERY_PENDING) {
        this.banner = undefined;
      }
      this.syncStreamingCapability();
      return pending ? "pending" : "complete";
    } catch (error) {
      if (!progressive) this.workspaceTargeting = undefined;
      this.profiles.markDiscoveryFailed();
      // EXT-237: at idle rest an unreachable daemon is not an error gate. With no live catalog yet,
      // hydrate the composer daemon-first (failed above) -> persisted snapshot -> last-resort memento
      // cache. The snapshot is the durable authority and survives a VSIX reinstall (which clears the
      // memento); the memento is only the extension-local last resort. Idle bootstrap reports
      // DAEMON_UNREACHABLE only when all three sources yield no structured result or usable catalog.
      const forceSnapshot = refresh && force && this.snapshotCapabilities !== undefined;
      const hydration: CapabilityHydration = !progressive && (forceSnapshot || this.profiles.capabilities().length === 0)
        ? await this.hydrateCapabilityFallback(forceSnapshot)
        : { hydrated: false };
      this.banner = progressive
        ? { message: `Provider discovery failed: ${errorText(error)}. Available engines remain usable; use Refresh to retry.`, code: "CAPABILITY_DISCOVERY_FAILED" }
        : !this.environment.root.available
        ? { message: this.environment.root.reason ?? "Select a valid Agent Kaizen master project.", code: "KAIZEN_ROOT_UNAVAILABLE" }
        : hydration.hydrated
        ? undefined // snapshot/cached catalog rendered with a stale label, no gate at idle rest
        : hydration.failure ?? { message: `Capability discovery unavailable: ${errorText(error)}`, code: "DAEMON_UNREACHABLE" };
      return "failed";
    }
  }

  /** Try the durable snapshot first, then the extension-local memento, keeping a structured snapshot failure. */
  protected async hydrateCapabilityFallback(forceModelCatalogCheck = false): Promise<CapabilityHydration> {
    const snapshot = await this.hydrateFromSnapshot(forceModelCatalogCheck);
    if (snapshot.hydrated) return snapshot;
    if (forceModelCatalogCheck) return snapshot;
    return this.hydrateCapabilityCache() ? { hydrated: true } : snapshot;
  }

  /**
   * Daemon-less hydration: read the persisted capability snapshot and render the composer from
   * it with the staleness label, then re-seed the last-good memento cache so the same catalog is
   * available even if the snapshot read later fails. Returns a structured failure only when the snapshot resolves
   * non-OK; missing readers, rejected reads, and empty successful snapshots fall through to the memento.
   * The snapshot's recorded availability is rendered verbatim; no engine is promoted available-for-send
   * beyond what it recorded; Send still re-verifies the engine path.
   */
  protected async hydrateFromSnapshot(forceModelCatalogCheck = false): Promise<CapabilityHydration> {
    if (!this.snapshotCapabilities) return { hydrated: false };
    const workspaceRoot = cleanOptional(this.activationRoot.workspaceRoot);
    if (!workspaceRoot) return { hydrated: false };
    let response: CapabilitiesResult;
    try {
      response = await this.snapshotCapabilities(workspaceRoot, forceModelCatalogCheck);
    } catch {
      return { hydrated: false }; // a snapshot read outage is not a gate; fall through to the memento cache
    }
    if (response.status !== "OK") {
      return { hydrated: false, failure: responseBanner(response, "Capability snapshot unavailable") };
    }
    const engines = Array.isArray(response.engines) ? response.engines : [];
    if (engines.length === 0) return { hydrated: false };
    this.workspaceTargeting = response.workspace_targeting;
    this.profiles.updateCatalog(engines, this.active !== null || this.pendingPrompt, response.provider_targets ?? []);
    this.capabilitiesStale = this.profiles.capabilities().length > 0;
    if (this.capabilitiesStale) this.persistCapabilityCache(engines, response.provider_targets);
    return { hydrated: this.capabilitiesStale };
  }

  /** Persist the last-good capability catalog for stale-composer rendering while no engine answers. */
  protected persistCapabilityCache(engines: EngineCapability[] | undefined, providerTargets: ProviderTargetCapability[] | undefined = undefined): void {
    if (!Array.isArray(engines) || engines.length === 0) return;
    void this.workspaceState.update(CAPABILITY_CACHE_KEY, { engines, ...(providerTargets?.length ? { provider_targets: providerTargets } : {}) });
  }

  /** True when a persisted last-good catalog exists (suppresses the first-run discovery affordance). */
  protected hasCapabilityCache(): boolean {
    const cached = this.workspaceState.get<{ engines?: unknown; provider_targets?: unknown }>(CAPABILITY_CACHE_KEY);
    return Array.isArray(cached?.engines) && (cached?.engines as unknown[]).length > 0;
  }

  /** Render the composer from the last-good cached catalog with a stale label; false when no cache exists. */
  protected hydrateCapabilityCache(): boolean {
    const cached = this.workspaceState.get<{ engines?: unknown; provider_targets?: unknown }>(CAPABILITY_CACHE_KEY);
    const engines = Array.isArray(cached?.engines) ? (cached?.engines as EngineCapability[]) : [];
    const providerTargets = Array.isArray(cached?.provider_targets) ? (cached.provider_targets as ProviderTargetCapability[]) : [];
    if (engines.length === 0) return false;
    this.profiles.updateCatalog(engines, this.active !== null || this.pendingPrompt, providerTargets);
    this.capabilitiesStale = this.profiles.capabilities().length > 0;
    return this.capabilitiesStale;
  }

  /** Launch (or join) the controller's sole automatic heavy refresh after the local catalog has been
   * published. Returns the in-flight operation so a forced discovery can hold its own
   * operation open until the daemon's capability-refresh completion resolves it with the fresh catalog. */
  protected startProgressiveCapabilityRefresh(): Promise<void> {
    if (this.progressiveCapabilityRefreshStarted) return this.progressiveCapabilityRefresh ?? Promise.resolve();
    this.progressiveCapabilityRefreshStarted = true;
    const operation = this.loadCapabilities(true, true)
      .then(() => this.broadcast())
      .finally(() => {
        if (this.progressiveCapabilityRefresh === operation) this.progressiveCapabilityRefresh = null;
        // Re-arm the one-shot latch so a later Discover (or a still-discovering poll) can launch a fresh
        // heavy refresh. Without this the first pass that raced the daemon's background probe would fire
        // once, find pending, and never re-poll, leaving "Model discovery is pending" stuck forever.
        this.progressiveCapabilityRefreshStarted = false;
      });
    this.progressiveCapabilityRefresh = operation;
    return operation;
  }

  /**
   * Fold new daemon status steps into this conversation's strip and mirror them incrementally.
   * daemon-start / capability-refresh steps are shared runtime signal and always land; a turn:<id> step
   * lands only when <id> is THIS conversation's active run, so one tab never shows another's backend trail.
   * A completed capability-refresh scope additionally kicks a synchronous local reload (belt to the
   * refreshCatchUpNow self-heal) so the composer learns the freshly published catalog immediately.
   */
  ingestStatusFeed(steps: readonly StatusFeedStep[], reset = false): void {
    const activeRun = this.active?.agentRunId;
    const relevant = steps.filter((step) =>
      !step.scope.startsWith("turn:") || step.scope === `turn:${activeRun}`,
    );
    if (reset) this.statusFeed = [];
    if (relevant.length === 0 && !reset) return;
    if (relevant.length > 0) {
      this.statusFeed = [...this.statusFeed, ...relevant.map((step) => ({ ...step }))].slice(-STATUS_FEED_LIMIT);
    }
    const capabilityRefreshCompleted = relevant.some((step) =>
      step.scope === "capability-refresh" && step.state === "finish" && step.stage === "completion",
    );
    for (const renderer of this.renderers.values()) {
      void renderer.postMessage({ type: "statusFeed", ...(reset ? { reset: true } : {}), steps: relevant.map((step) => ({ ...step })) });
    }
    if (capabilityRefreshCompleted) void this.loadCapabilities(false).then(() => this.broadcast());
  }

  protected async loadDrivenMetadata(
    sessionId: string,
    agentRunId: string,
  ): Promise<{
    engine?: string;
    providerTargetId?: string;
    profile?: ConversationProfile;
    runAttributions?: Map<string, ModelIoReplyAttribution>;
    legacy?: boolean;
    terminal?: boolean;
    terminalState?: string;
    turnState?: string;
    linkedRunIds?: string[];
    resumable?: boolean;
    continuationNotice?: ActiveConversation["continuationNotice"];
    threadRating?: ThreadRating;
    ratingUpdatedAt?: string;
  } | null | undefined> {
    // null = the list read failed; restoration is degraded and retries when the daemon answers.
    try {
      // The explicit list read answers from the loopback, or with an unavailable denial while the engine is
      // cold; exact session/run validation remains below.
      const response = await (this.historyReadClient ?? this.client).list({ controller: "kaizen_controlled", limit: 1_000 });
      assertOk(response, "Driven session metadata failed");
      const metadata = drivenMetadata(response, sessionId, agentRunId);
      if (!metadata) return undefined;
      const rating = threadRatingMetadata(response, sessionId);
      if (rating === undefined) {
        this.banner = { message: "Driven session metadata returned malformed rating authority", code: "DENIED_SESSION_RATING_AUTHORITY_INVALID" };
        return metadata;
      }
      return { ...metadata, ...(rating ?? {}) };
    } catch (error) {
      this.banner = errorBanner(error, "Driven session metadata failed");
      return null;
    }
  }

  protected applyDrivenMetadata(metadata: NonNullable<Awaited<ReturnType<ConversationControllerCapabilities["loadDrivenMetadata"]>>>): void {
    if (!this.active) return;
    this.applyThreadRatingMetadata(metadata);
    if (metadata.engine) {
      this.active.engine = metadata.engine;
      if (!this.profileStaged) this.profiles.applyDriven(metadata.engine, undefined, metadata.providerTargetId);
    }
    if (metadata.providerTargetId) this.active.providerTargetId = metadata.providerTargetId;
    if (metadata.profile) {
      this.activeProfile = { ...metadata.profile };
      if (!this.profileStaged) this.profiles.applyDriven(undefined, metadata.profile, metadata.providerTargetId);
      this.active.profileLegacy = false;
    } else if (metadata.legacy) {
      this.active.profileLegacy = true;
    }
    // The daemon is AUTHORITATIVE on continuation eligibility (legacy pre-continuation rows cannot
    // resume no matter what the event heuristic spotted).
    if (metadata.resumable !== undefined) this.active.resumable = metadata.resumable;
    if (metadata.continuationNotice) this.active.continuationNotice = metadata.continuationNotice;
    if (metadata.linkedRunIds?.length) {
      this.modelIo.setRunOrder(metadata.linkedRunIds, this.active.agentRunId, metadata.continuationNotice?.runsOmitted ?? 0, metadata.runAttributions);
      void this.modelIo.refresh();
    }
    if (metadata.terminal) {
      this.active.state = "terminal";
      if (metadata.terminalState) this.active.terminalState = metadata.terminalState;
      this.active.readOnly = !this.active.resumable;
      if (this.banner?.code === "DAEMON_RESTART" && !this.active.resumable) {
        this.banner = { message: "Conversation ended by daemon restart; start a new conversation", code: "DAEMON_RESTART" };
      }
    } else {
      this.active.state = metadata.turnState === "idle" ? "idle" : "running";
      this.active.readOnly = false;
      delete this.active.terminalState;
    }
  }

  /** Stage a capability-backed next-leg profile without mutating the current run's frozen settings. */
  protected changeProfile(
    engine: string,
    profile: ProfileSelection,
    targetId?: string,
    composerSelection?: { serviceValue: string; modelValue?: string; namedProfileId?: string },
  ): void {
    if (this.lifecyclePending || this.active?.controller === "externally_controlled") return;
    const change = this.profiles.change(engine, profile, targetId);
    if (!change.changed) {
      const namedProfileId = composerSelection?.namedProfileId;
      const serviceValue = composerSelection?.serviceValue;
      if (!namedProfileId || !serviceValue || this.composerState.selectedProfileByService[serviceValue] === namedProfileId) return;
      this.composerState = rememberComposerState(
        this.composerState,
        serviceValue,
        composerSelection.modelValue ?? this.profiles.selectedProfile().model,
        namedProfileId,
      );
      this.persistComposerState();
      this.broadcast();
      return;
    }
    const serviceValue = composerSelection?.serviceValue ?? composerSelectedServiceValue(this.composerChartInput());
    this.composerState = rememberComposerState(
      this.composerState,
      serviceValue,
      composerSelection?.modelValue ?? this.profiles.selectedProfile().model,
      composerSelection?.namedProfileId ?? (serviceValue ? this.composerState.selectedProfileByService[serviceValue] : undefined),
    );
    this.persistComposerState();
    this.profileStaged = (this.active !== null || this.pendingPrompt) &&
      (this.active?.engine !== this.profiles.selectedEngine() ||
        this.active?.providerTargetId !== this.profiles.selectedProviderTargetId() ||
        !sameProfile(this.activeProfile, this.profiles.selectedProfile()));
    if (change.unavailableModel) {
      this.banner = {
        message: "The selected Claude model is unavailable; choose an exact model from the current catalog",
        code: "DENIED_MODEL_UNAVAILABLE",
      };
    } else if (this.banner?.code === "DENIED_MODEL_UNAVAILABLE") {
      this.banner = undefined;
    }
    if (!this.active && !this.pendingPrompt) this.syncStreamingCapability();
    this.broadcast();
  }

  /** Resolve one bounded menu value entirely in the host chart, then stage its complete profile mutation. */
  protected selectComposerControl(control: import("./webviewProtocol").ComposerSelectControlId, value: string): void {
    if (this.lifecyclePending || this.active?.controller === "externally_controlled") return;
    const resolution = resolveComposerSelection(this.composerChartInput(), control, value);
    if (!resolution) return;
    this.changeProfile(resolution.engine, resolution.profile, resolution.targetId, {
      serviceValue: resolution.serviceValue,
      ...(resolution.modelValue ? { modelValue: resolution.modelValue } : {}),
      ...(resolution.namedProfileId ? { namedProfileId: resolution.namedProfileId } : {}),
    });
  }

  /** Open the host-native searchable full Service or Model catalog and feed its exact result back through the chart. */
  protected async openComposerMore(control: "profile" | "service" | "model"): Promise<void> {
    if (!this.pickComposerChoice || this.lifecyclePending || this.active?.controller === "externally_controlled") return;
    const input = this.composerChartInput();
    const items = composerFullChoices(input, control);
    if (items.length === 0) return;
    const chart = buildComposerControlChart(input);
    const selectedValue = chart.controls[control].selectedValue;
    const value = await this.pickComposerChoice({
      control,
      title: `Select ${chart.controls[control].label}`,
      ...(selectedValue ? { selectedValue } : {}),
      items,
    });
    if (value) this.selectComposerControl(control, value);
  }

  /** Run only actions advertised by the current chart; unavailable-model recovery reuses the existing governed path. */
  protected async runComposerAction(action: import("./webviewProtocol").ComposerControlActionView["id"]): Promise<void> {
    if (this.lifecyclePending || this.active?.controller === "externally_controlled") return;
    if (action === "create-profile") {
      if (!this.promptComposerProfile) return;
      const target = composerProfileCreationTarget(this.composerChartInput());
      if (!target) return;
      const entered = await this.promptComposerProfile({ serviceLabel: target.serviceLabel, authModes: target.authModes });
      if (!entered || !target.authModes.includes(entered.authMode)) return;
      const result = addComposerNamedProfile(this.composerState, {
        id: `profile:${randomUUID()}`,
        serviceValue: target.serviceValue,
        name: sanitizeComposerProfileName(entered.name),
        authMode: entered.authMode,
      });
      if (!result.profile) {
        this.banner = result.error === "duplicate"
          ? { message: "A Profile with that name already exists for this Service", code: "DENIED_PROFILE_NAME_DUPLICATE" }
          : { message: "Enter a visible Profile name", code: "DENIED_PROFILE_NAME_INVALID" };
        this.broadcast();
        return;
      }
      this.composerState = result.state;
      this.persistComposerState();
      this.selectComposerControl("profile", result.profile.id);
      return;
    }
    if (action === "transfer-profiles") {
      if (!this.manageComposerProfileTransfer) return;
      try {
        const next = await this.manageComposerProfileTransfer(normalizeComposerState(this.composerState));
        if (next !== undefined) {
          this.composerState = normalizeComposerState(next);
          this.broadcast();
        }
      } catch (error) {
        this.banner = { message: `Profile transfer failed: ${errorText(error)}`, code: "DENIED_PROFILE_TRANSFER" };
        this.broadcast();
      }
      return;
    }
    const targetId = this.profiles.selectedProviderTargetId();
    const modelId = this.profiles.selectedProfile().model;
    if (!targetId || !modelId) return;
    const recovery = action === "recover-model-location" ? "relink"
      : action === "redownload-model" ? "redownload"
      : action === "delete-model-record" ? "delete"
      : undefined;
    if (recovery) await this.recoverUnavailableModel(recovery, targetId, modelId);
  }

  /** Build one current chart input for host-side resolution without trusting presentation state. */
  protected composerChartInput(): ComposerChartInput {
    const selectedProviderTargetId = this.profiles.selectedProviderTargetId();
    return {
      capabilities: this.profiles.capabilities().map(capabilityView),
      providerTargets: this.profiles.providerTargets().map(providerTargetView),
      selectedEngine: this.profiles.selectedEngine(),
      ...(selectedProviderTargetId ? { selectedProviderTargetId } : {}),
      selectedProfile: this.profiles.selectedProfile() as ProfileSelection,
      selectorsLocked: this.lifecyclePending || this.active?.controller === "externally_controlled",
      ...(this.environment.localRuntimeStates ? { localRuntimeStates: { ...this.environment.localRuntimeStates } } : {}),
      ...(this.environment.localRuntimeActivity ? { localRuntimeActivity: { ...this.environment.localRuntimeActivity } } : {}),
      state: this.composerState,
    };
  }

  /** Persist only through the encrypted backend port; never fall back to plaintext extension state. */
  protected persistComposerState(): void {
    if (!this.saveComposerState) return;
    const state = normalizeComposerState(this.composerState);
    void this.saveComposerState(state).catch((error: unknown) => {
      this.banner = { message: `Named Profile state could not be saved: ${errorText(error)}`, code: "DENIED_PROFILE_STATE_WRITE" };
      this.broadcast();
    });
  }

  /** Select the same-thread successor route for staged profiles and terminal nonresumable driven legs. */
  protected successorRequired(): boolean {
    return this.active?.controller === "kaizen_controlled" && (this.profileStaged || (this.active.state === "terminal" && !this.active.resumable));
  }

  /** Restore provider defaults after a conversation releases its immutable profile. */
  protected resetProfileForEngine(engine: string): void {
    if (this.active || this.pendingPrompt || this.lifecyclePending) return;
    if (!this.profiles.reset(engine)) return;
    this.syncStreamingCapability();
  }

  /** Reconfigure streaming, workflow, and Audit Output gates from the active or pending engine capability. */
  protected syncStreamingCapability(): void {
    const capability = this.profiles.capability(this.active?.engine ?? this.profiles.selectedEngine());
    this.client.setStreaming(capability?.features.streaming === true);
    this.workflow.configure(capability?.features.workflows === true, capability?.workflow_capabilities);
    this.auditOutput.configure(capability?.features.audit_output === true);
  }

  /**
   * Render the shared audit and vector status projection. This is a pure sink: the controller holds no reader
   * and starts no subprocess, so N open chats cost one read sequence for the window rather than 2*N.
   */
  setHealth(view: WorkspaceHealthView): void {
    this.vectorDataWarnings = view.vectorDataWarnings.slice(0, 16).map((warning) => ({ ...warning }));
    this.codeAuditStatus = view.codeAuditStatus ? { ...view.codeAuditStatus } : undefined;
    this.broadcast();
  }

  /** Execute only the current host-advertised Service runtime action through the shared Fleet command port. */
  protected async runLocalRuntimeAction(action: "start" | "stop", platform: ComposerRuntimePlatform): Promise<void> {
    const runtime = buildComposerControlChart(this.composerChartInput()).controls.runtime;
    if (!runtime.enabled || runtime.action !== action || runtime.platform !== platform) {
      return this.denyLocal("The selected Service runtime action is no longer available", "DENIED_LOCAL_RUNTIME_ACTION_STALE");
    }
    const operation = action === "start" ? this.startLocalRuntime : this.stopLocalRuntime;
    if (!operation) {
      return this.denyLocal("Local runtime control is unavailable in this host", "DENIED_LOCAL_RUNTIME_ACTION_UNAVAILABLE");
    }
    try {
      await operation(platform);
    } catch (error) {
      this.denyLocal(`Local runtime ${action} failed: ${errorText(error)}`, "DENIED_LOCAL_RUNTIME_ACTION_FAILED");
    }
  }
}
