/** Public workspace-scoped conversation controller. */

import {
  emptyState,
  scopedCorrelation,
} from "./eventReducer";
import {
  capabilityView,
} from "./capabilityCatalog";
import {
  DEFAULT_LANGUAGE,
} from "./uiText";
import {
  buildComposerControlChart,
  normalizeComposerState,
} from "./composerControlChart";
import {
  DaemonUnreachable,
} from "./protocol";
import {
  SessionIndexError,
} from "./sessionIndex";
import {
  cloneToolCard,
  diffErrorView,
  diffView,
  errorText,
  explicitAnswerMap,
} from "./conversationControllerSupport";
import {
  SessionClient,
} from "./sessionClient";
import type {
  ConversationSnapshot,
  ProfileSelection,
  WebviewToHost,
} from "./webviewProtocol";
import {
  RUN_CURSORS_KEY,
  providerTargetView,
  activeReplyAttribution,
  PersistedRun,
  MementoPort,
  SessionIndexPort,
  ControllerPrompts,
} from "./conversation-contracts";

import { ConversationControllerHistory } from "./conversation-history";

export { RUN_CURSORS_KEY, CAPABILITY_CACHE_KEY, PersistedRun, MementoPort, SessionIndexPort, SessionHistoryReadPort, ConversationSettingsPort, RendererPort, SessionPort, SessionFactory, ControllerPrompts, ModelRecoveryRequest, ControllerEnvironment, EnsureEngineResult, EnsureEngine, SnapshotCapabilityReader, PendingDiffApproval } from "./conversation-contracts";

export class ConversationController extends ConversationControllerHistory {

  static forRepo(
    repoRoot: string,
    workspaceState: MementoPort,
    prompts: ControllerPrompts,
    sessionIndex?: SessionIndexPort,
  ): ConversationController {
    return new ConversationController(
      workspaceState,
      (callbacks) => new SessionClient(repoRoot, callbacks),
      prompts,
      sessionIndex,
      {
        root: { available: true, source: "seeded", kaizenRoot: repoRoot, workspaceRoot: repoRoot },
        connection: { state: "connected", changedAt: Date.now() },
      },
    );
  }

  async initialize(): Promise<void> {
    if (this.initialized) return;
    this.initialized = true;
    const [capabilityState] = await Promise.all([
      this.loadCapabilities(false),
      this.sessionIndex ? Promise.resolve() : this.refreshObserved(),
      this.loadComposerState?.().then((value) => { this.composerState = normalizeComposerState(value); }).catch((error: unknown) => {
        this.banner = { message: `Named Profile state is unavailable: ${errorText(error)}`, code: "DENIED_PROFILE_STATE_UNAVAILABLE" };
      }) ?? Promise.resolve(),
      // CODEX E-02: no Q11/Q12 read here. The panel manager attaches this conversation to the shared
      // workspace health projection, which delivers the current value on attach without a subprocess.
    ]);
    const persisted = this.workspaceState.get<PersistedRun>(RUN_CURSORS_KEY);
    if (!this.active && persisted?.agent_run_id) {
      await this.attachConversation(persisted.session_id, persisted.agent_run_id, persisted.profile_hash);
    }
    this.broadcast();
    if (capabilityState === "pending") void this.startProgressiveCapabilityRefresh();
  }

  /** Attach a driven conversation (reload restore OR the continue-previous dropdown): load metadata,
   * backfill prior linked legs' durable events, and bind the pump to the latest leg. */
  protected async attachConversation(sessionId: string, agentRunId: string, profileHash?: string): Promise<void> {
    const loaded = await this.loadDrivenMetadata(sessionId, agentRunId);
    if (loaded === undefined) {
      this.banner = { message: "The stored conversation identity no longer matches one durable session/run pair", code: "DENIED_SESSION_IDENTITY_MISMATCH" };
      return;
    }
    // Transport failure (daemon not up yet) => DEGRADED restoration; the observed-poll recovery
    // path re-runs the metadata load once the daemon answers, healing labels/profile/resumability.
    this.restorationDegraded = loaded === null;
    const metadata = loaded ?? {};
    this.applyThreadRatingMetadata(metadata);
    this.profileStaged = false;
    this.profiles.applyDriven(metadata.engine, metadata.profile, metadata.providerTargetId);
    this.activeProfile = metadata.profile ? { ...metadata.profile } : this.profiles.selectedProfile();
    if (this.active) {
      // Switching away from another conversation: a fresh client drops its pump/cursor cleanly.
      this.replaceClient();
      this.pendingApprovals.clear();
      this.diffApprovals.clear();
      this.invalidDiffApprovals.clear();
      this.banner = undefined;
    }
    this.active = {
      sessionId,
      agentRunId,
      engine: metadata.engine ?? this.profiles.selectedEngine(),
      ...(metadata.providerTargetId ? { providerTargetId: metadata.providerTargetId } : {}),
      profileHash,
      controller: "driven",
      state: loaded === null ? "idle" : metadata.terminal ? "terminal" : metadata.turnState === "idle" ? "idle" : "running",
      ...(metadata.terminalState ? { terminalState: metadata.terminalState } : {}),
      readOnly: loaded === null || (metadata.terminal === true && metadata.resumable !== true),
      ...(metadata.legacy && loaded !== null ? { profileLegacy: true } : {}),
      ...(metadata.resumable !== undefined ? { resumable: metadata.resumable } : {}),
      ...(metadata.continuationNotice ? { continuationNotice: metadata.continuationNotice } : {}),
    };
    this.reducer = emptyState();
    this.diffApprovals.clear();
    this.invalidDiffApprovals.clear();
    this.omittedEventKeys.clear();
    this.stream.reset();
    this.modelIo.reset();
    this.modelIo.setRunOrder(metadata.linkedRunIds ?? [], agentRunId, metadata.continuationNotice?.runsOmitted ?? 0, metadata.runAttributions);
    // Continuation backfill: a resumed conversation spans LINKED legs; replay prior legs' durable
    // events first so the transcript is complete after a reload, then attach the pump to the
    // latest leg. Prior-leg finalizations latch the reducer terminal -- clear the latch; the live
    // leg's own replay re-establishes terminal truth.
    // session/list guarantees linkedRunIds oldest-first; replay order is therefore durable chronology.
    const priorLegs = (metadata.linkedRunIds ?? []).filter((id) => id !== agentRunId);
    for (const prior of priorLegs) await this.replayDrivenLeg(prior);
    if (priorLegs.length) {
      this.reducer.terminal = false;
      this.reducer.terminalState = undefined;
    }
    this.syncStreamingCapability();
    this.client.resume(agentRunId, sessionId);
    this.persistActive();
    void this.modelIo.refresh();
    this.broadcast();
  }

  protected async selectConversation(sessionId: string, agentRunId: string, hasDraft = false): Promise<void> {
    if (this.active?.sessionId === sessionId) return;
    if (this.pendingPrompt || this.lifecyclePending) {
      return this.denyLocal("A conversation action is in progress", "DENIED_SESSION_NOT_IDLE");
    }
    if (this.active?.state === "running") {
      return this.denyLocal("Interrupt or close the running turn before switching", "DENIED_TURN_IN_PROGRESS");
    }
    if (!(await this.confirmEphemeralLoss(hasDraft))) return;
    this.followUps.clear();
    this.queuedContexts.clear();
    this.queuedImages.clear();
    this.contextItems = [];
    this.imageItems = [];
    this.queuedDispatchId = undefined;
    this.queuedPromptToken = undefined;
    await this.attachConversation(sessionId, agentRunId);
  }

  /** Refresh observed session metadata and incrementally replay the selected linked runs. */
  refreshObserved(): Promise<void> {
    if (this.observedRefreshPromise) return this.observedRefreshPromise;
    const operation = this.refreshObservedNow().finally(() => {
      if (this.observedRefreshPromise === operation) this.observedRefreshPromise = null;
    });
    this.observedRefreshPromise = operation;
    return operation;
  }

  sessionIndexFailed(error: Error): void {
    this.historyStore.markStale(error);
    const code = error instanceof SessionIndexError && error.code
      ? error.code
      : error instanceof DaemonUnreachable ? "DAEMON_UNREACHABLE" : "SESSION_INDEX_UNAVAILABLE";
    this.banner = { message: `Session index unavailable: ${error.message}`, code };
    this.broadcast();
  }

  async handle(message: WebviewToHost, rendererId?: string): Promise<void> {
    switch (message.type) {
      case "ready":
        if (rendererId) {
          const renderer = this.renderers.get(rendererId);
          if (renderer) this.send(renderer);
        } else {
          this.broadcast();
        }
        return;
      case "profileChange":
        this.changeProfile(message.engine, message.profile, message.targetId);
        return;
      case "composerSelect":
        this.selectComposerControl(message.control, message.value);
        return;
      case "composerMore":
        await this.openComposerMore(message.control);
        return;
      case "composerAction":
        await this.runComposerAction(message.action);
        return;
      case "localRuntimeAction":
        await this.runLocalRuntimeAction(message.action, message.platform);
        return;
      case "modelRecovery":
        await this.recoverUnavailableModel(message.action, message.targetId, message.modelId);
        return;
      case "userPrompt":
        await this.submitPrompt(message.prompt, message.requestToken);
        return;
      case "steer":
        if (!(await this.guardEngine())) return; // D21: steer is turn-starting — ensure the engine.
        await this.control("steer", () => this.client.steer(message.instruction));
        return;
      case "interrupt":
        await this.requestTurnStop();
        return;
      case "kill":
        await this.killConversation();
        return;
      case "close":
        await this.closeConversation(false, message.hasDraft ?? false);
        return;
      case "newConversation":
        await this.newConversation(message.hasDraft ?? false);
        return;
      case "approve": {
        if (this.auditOutput.isEnabled(this.active?.sessionId)) {
          this.commands.routeApprovalToAudit();
          return;
        }
        if (this.pendingDiff(message.agentRunId, message.correlationId) ||
            this.invalidDiffApprovals.has(scopedCorrelation(message.agentRunId ?? this.active?.agentRunId ?? "legacy", message.correlationId))) {
          this.denyLocal("Preview and Accept the active diff revision", "DENIED_APPROVAL_CONFIRMATION_REQUIRED");
          return;
        }
        const answers = explicitAnswerMap(message.answers);
        if (message.answers !== undefined && answers === undefined) {
          this.denyLocal("Explicit approval answers are malformed", "DENIED_USER_INPUT_ANSWER_INVALID");
          return;
        }
        await this.resolveApproval(
          message.correlationId,
          "approve",
          message.agentRunId,
          undefined,
          answers,
        );
        return;
      }
      case "deny":
        if (this.auditOutput.isEnabled(this.active?.sessionId)) {
          this.commands.routeApprovalToAudit();
          return;
        }
        await this.resolveApproval(message.correlationId, "deny", message.agentRunId);
        return;
      case "observedSelect":
        await this.openObserved(message.sessionId, message.hasDraft ?? false);
        return;
      case "conversationSelect":
        await this.selectConversation(message.sessionId, message.agentRunId, message.hasDraft ?? false);
        return;
      case "threadRating":
        await this.updateThreadRating(message.rating);
        return;
      case "pruneConversation":
        await this.pruneConversation(message.sessionId);
        return;
      case "refreshCapabilities":
        if (this.pendingPrompt || this.lifecyclePending || this.active?.controller === "observed") return;
        if (this.progressiveCapabilityRefresh) {
          await this.progressiveCapabilityRefresh;
          this.broadcast();
          return;
        }
        // UIX-021: an explicit user Refresh is user-driven discovery — force past the daemon TTL
        // fresh-gate so a stale-but-fresh snapshot is re-probed instead of served for up to 300 s.
        // The automatic paths (progressive one-shot, observed-poll self-heal) stay TTL-respecting.
        // The Bell is not re-read here: capability refresh probes provider engines, and the shared health
        // projection owns Q11/Q12 for the whole window (CODEX E-02).
        await this.loadCapabilities(true, false, true);
        this.broadcast();
        return;
      case "discoverEngine": {
        // D21 discovery affordance: the ONLY capability path that may spawn — ensure the daemon, then
        // serve whatever session/capabilities returns INSTANTLY. ARC-039/040 + UIX-035: the daemon serves
        // the persisted snapshot immediately and revalidates on a background pass, so the composer is
        // NEVER gated on the discovery envelope. The background diff arrives via the progressive refresh
        // / observed-poll paths below.
        if (this.pendingPrompt || this.lifecyclePending || this.active?.controller === "observed") return;
        if (!(await this.guardEngine())) return;
        // fix glue-shutdown / PART A #1: explicit Detect Services (and the runtime-start glue routed
        // here) FORCES a re-probe past the daemon TTL so a snapshot recorded while the runtime was down is not
        // served stale-but-fresh. The automatic progressive one-shot / observed-poll paths stay TTL-respecting.
        const discoverState = await this.loadCapabilities(true, false, true);
        this.broadcast();
        // ARC-039/040 + UIX-021: the served snapshot stays usable while the follow-up refresh runs (the
        // broadcast above already published it), and the forced-discovery operation holds itself open on
        // the returned in-flight refresh so the completed catalog is pushed without waiting for a poll.
        if (discoverState === "pending") await this.startProgressiveCapabilityRefresh();
        return;
      }
      case "navigate":
        if (message.screen === "back") this.viewState.back();
        else this.viewState.navigate(message.screen, message.workflowId);
        this.broadcast();
        if (message.screen === "workflows") await this.commands.refreshWorkflows();
        else if (message.screen === "audit") await this.modelIo.refresh();
        return;
      case "workflowRefresh":
        await this.commands.refreshWorkflows();
        return;
      case "workflowSelect":
        this.viewState.navigate("workflow-detail", message.workflowId);
        this.broadcast();
        return;
      case "workflowControl":
        if (!(await this.guardEngine())) return; // D21: workflow control is a mutation — ensure the engine.
        await this.commands.runWorkflowControl(message.workflowId, message.action);
        return;
      case "workflowSave":
        if (!(await this.guardEngine())) return; // D21: workflow save is a mutation — ensure the engine.
        await this.commands.runWorkflowSave(message.workflowId, message.source, message.reason);
        return;
      case "workflowEdit":
        if (!(await this.guardEngine())) return; // D21: workflow edit is a mutation — ensure the engine.
        await this.commands.runWorkflowEdit(message.workflowId, message.source, message.reason);
        return;
      case "workflowDiscover":
        // Read-only external observation (D11) — never spawns/wakes the engine.
        await this.commands.runWorkflowDiscovery(message.root);
        return;
      case "auditToggle":
        if (!(await this.guardEngine())) return; // D21: audit-mode write is a mutation — ensure the engine.
        await this.commands.runAuditMode(message.enabled);
        return;
      case "auditSelect":
        await this.modelIo.loadSelection(message.modelIoId);
        return;
      case "auditRevise":
        if (!(await this.guardEngine())) return; // D21: revision commit is a mutation — ensure the engine.
        await this.commands.runAuditRevision(message.originalId, message.editedPayload, message.reason, message.correlationId);
        return;
      case "auditDecision":
        if (!(await this.guardEngine())) return; // D21: audit decision is a mutation — ensure the engine.
        await this.commands.runAuditDecision(message.correlationId, message.agentRunId, message.originalId, message.decision);
        return;
      default:
        return;
    }
  }

  snapshot(): ConversationSnapshot {
    const approvals = [...this.reducer.approvals.values()].map((approval) => ({
      ...approval,
      displayOnly: this.active?.readOnly ?? false,
      pending:
        approval.status === "pending" &&
        this.pendingApprovals.has(scopedCorrelation(approval.agentRunId, approval.correlationId)),
      ...diffView(this.diffApprovals.get(scopedCorrelation(approval.agentRunId, approval.correlationId))),
      ...diffErrorView(this.invalidDiffApprovals.get(scopedCorrelation(approval.agentRunId, approval.correlationId))),
    }));
    const approvalByKey = new Map(approvals.map((approval) => [approval.timelineKey, approval]));
    const history = this.historyStore.snapshot();
    const useModelIo = history.modelIoAuthority === "available" || history.modelIoAuthority === "stale";
    const streamingBubble = this.stream.snapshot();
    const capabilities = this.profiles.capabilities().map(capabilityView);
    const providerTargets = this.profiles.providerTargets().map(providerTargetView);
    const selectedEngine = this.profiles.selectedEngine();
    const selectedProviderTargetId = this.profiles.selectedProviderTargetId();
    const selectedProfile = this.profiles.selectedProfile() as ProfileSelection;
    const selectorsLocked = this.lifecyclePending || this.active?.controller === "observed";
    const composerControls = buildComposerControlChart({
      capabilities,
      providerTargets,
      selectedEngine,
      ...(selectedProviderTargetId ? { selectedProviderTargetId } : {}),
      selectedProfile,
      selectorsLocked,
      ...(this.environment.localRuntimeStates ? { localRuntimeStates: { ...this.environment.localRuntimeStates } } : {}),
      ...(this.environment.localRuntimeActivity ? { localRuntimeActivity: { ...this.environment.localRuntimeActivity } } : {}),
      state: this.composerState,
    });
    return {
      root: { ...this.environment.root },
      connection: { ...this.environment.connection },
      ...(this.environment.localRuntimeActivity ? { localRuntimeActivity: { ...this.environment.localRuntimeActivity } } : {}),
      ...(this.vectorDataWarnings?.length
        ? { vectorDataWarnings: this.vectorDataWarnings.map((warning) => ({ ...warning })) }
        : {}),
      ...(this.codeAuditStatus
        ? {
          codeAuditStatus: {
            ...this.codeAuditStatus,
            rows: this.codeAuditStatus.rows.map((row) => ({ ...row })),
            ...(this.codeAuditStatus.activeRun ? { activeRun: { ...this.codeAuditStatus.activeRun } } : {}),
            ...(this.codeAuditStatus.lastComplete ? { lastComplete: { ...this.codeAuditStatus.lastComplete } } : {}),
          },
        }
        : {}),
      capabilities,
      providerTargets,
      ...(this.capabilitiesStale ? { capabilitiesStale: true } : {}),
      // No live and no cached catalog => offer the discovery affordance (ensure engine, then reload).
      ...(capabilities.length === 0 && !this.hasCapabilityCache() ? { capabilitiesDiscoverable: true } : {}),
      view: this.viewState.snapshot(),
      selectedEngine,
      ...(selectedProviderTargetId ? { selectedProviderTargetId } : {}),
      selectedProfile,
      composerControls,
      selectorsLocked,
      successorRequired: this.successorRequired(),
      conversation: this.active ? {
        ...this.active,
        ...(this.activeThreadRating ? { threadRating: this.activeThreadRating } : {}),
        ...(this.activeRatingUpdatedAt ? { ratingUpdatedAt: this.activeRatingUpdatedAt } : {}),
      } : null,
      transcript: useModelIo ? this.modelIo.snapshotTranscript() : this.reducer.transcript.map((message) => ({ ...message })),
      transcriptAuthority: useModelIo ? "model-io" : "legacy-events",
      timeline: this.reducer.timeline.map((item) => {
        if (item.kind === "message") return { ...item, message: { ...item.message } };
        if (item.kind === "tool") return { ...item, card: cloneToolCard(item.card) };
        if (item.kind === "providerActivity") {
          return {
            ...item,
            activity: {
              ...item.activity,
              revisions: item.activity.revisions.map((revision) => ({ ...revision })),
            },
          };
        }
        return { ...item, approval: approvalByKey.get(item.key) ?? {
          ...item.approval,
          displayOnly: this.active?.readOnly ?? false,
          pending: false,
        } };
      }),
      cards: [...this.reducer.cards.values()].map(cloneToolCard),
      approvals,
      followUpQueue: this.followUps.view(),
      observedSessions: [...this.observed.values()].map(({ sessionId, label }) => ({ sessionId, label })),
      history,
      workflows: this.workflow.snapshot(this.viewState.snapshot().selectedWorkflowId),
      auditOutput: this.auditOutput.snapshot(this.active?.sessionId, approvals),
      contextChips: this.contextItems.map((item) => ({
        id: item.ref.id,
        kind: item.ref.kind,
        label: item.label,
        sourcePath: item.ref.source_path,
        ...(item.bytes ? { bytes: item.bytes } : {}),
        // UIX-016: staging metadata for the Files dropdown (token size, hover path + mtime).
        tokensEstimate: item.tokensEstimate,
        absolutePath: item.absolutePath,
        ...(item.importedFrom !== undefined ? { importedFrom: item.importedFrom } : {}),
        ...(item.modifiedAt !== undefined ? { modifiedAt: item.modifiedAt } : {}),
      })),
      // UIX-020: resolve the effective upload limit (user setting, clamped by the envelope) and expose it so
      // the File Selection cap notice states the numbers actually applied; atCap is measured against the
      // resolved file count OR the resolved total bytes, whichever the staged set has reached first.
      ...(() => {
        const limit = this.effectiveContextLimit();
        const totalBytes = this.contextItems.reduce((sum, item) => sum + item.bytes, 0);
        return {
          contextEffectiveLimit: { maxFiles: limit.maxFiles, maxTotalBytes: limit.maxTotalBytes, scope: limit.scope },
          contextAtCap: this.contextItems.length >= limit.maxFiles || totalBytes >= limit.maxTotalBytes,
        };
      })(),
      // UIX-019: the selected language pack id; the webview resolves its text pack locally (English fallback).
      language: this.settings?.language() ?? DEFAULT_LANGUAGE,
      // UIX-035: the folded deterministic status steps for this conversation's composer status strip.
      ...(this.statusFeed.length ? { statusFeed: this.statusFeed.map((step) => ({ ...step })) } : {}),
      imageChips: this.imageItems.map((item) => ({
        id: item.ref.id,
        label: item.label,
        bytes: item.ref.bytes,
        mediaType: item.ref.media_type,
        sha256: item.ref.sha256,
      })),
      ...(streamingBubble ? { streamingBubble: { ...streamingBubble, ...activeReplyAttribution(this.active?.engine, this.activeProfile) } } : {}),
      turnStop: this.turnStop.view(
        this.environment.engineStoppable === true
        || this.pendingPrompt
        || (this.active?.state === "running" && !this.active.readOnly),
      ),
      conversations: this.drivenConversations.map((entry) => ({
        ...entry,
        active: this.active?.sessionId === entry.sessionId,
      })),
      pendingPrompt: this.pendingPrompt,
      ...(this.pendingPromptToken ? { pendingPromptToken: this.pendingPromptToken } : {}),
      ...(this.acceptedPromptToken ? { acceptedPromptToken: this.acceptedPromptToken } : {}),
      ...(this.queuedPromptToken ? { queuedPromptToken: this.queuedPromptToken } : {}),
      ...(this.settledPromptToken ? { settledPromptToken: this.settledPromptToken } : {}),
      ...(this.submission ? { submission: { ...this.submission } } : {}),
      ...(this.banner ? { banner: { ...this.banner } } : {}),
    };
  }
}
