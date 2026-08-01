/** Shared state and bounded utilities for the workspace conversation controller. */

import {
  emptyState,
  ReducerState,
  scopedCorrelation,
} from "./eventReducer";
import {
  FollowUpQueue,
} from "./followUpQueue";
import {
  resolveContextLimit,
  StagedContext,
  validateContextEnvelope,
} from "./contextStager";
import {
  StagedImage,
  validateImageEnvelope,
} from "./imageStager";
import {
  StreamReducer,
} from "./streamReducer";
import {
  TurnStopLatch,
} from "./conversationLifecycle";
import {
  ConversationHistoryStore,
} from "./conversationHistory";
import {
  ConversationViewState,
} from "./conversationViewState";
import {
  WorkflowController,
} from "./workflowController";
import {
  AuditOutputController,
} from "./auditOutputController";
import {
  ConversationModelIo,
} from "./conversationModelIo";
import {
  ConversationProfileState,
} from "./conversationProfileState";
import {
  ConversationWorkflowCommands,
} from "./conversationWorkflowCommands";
import {
  normalizeComposerState,
} from "./composerControlChart";
import {
  ActiveConversation,
  cleanOptional,
  cloneContext,
  cloneImage,
  errorText,
  ObservedRecord,
  responseBanner,
} from "./conversationControllerSupport";
import {
  ConversationProfile,
  WorkspaceTargetingCapability,
} from "./sessionClient";
import type {
  ConversationSnapshot,
  StatusFeedStep,
  SubmissionStatusView,
  ThreadRating,
} from "./webviewProtocol";
import {
  RUN_CURSORS_KEY,
  ThreadRatingMetadata,
  PersistedRun,
  MementoPort,
  SessionIndexPort,
  SessionHistoryReadPort,
  ConversationSettingsPort,
  RendererPort,
  SessionPort,
  SessionFactory,
  ControllerPrompts,
  ControllerEnvironment,
  EnsureEngineResult,
  EnsureEngine,
  SnapshotCapabilityReader,
  PendingDiffApproval,
} from "./conversation-contracts";

import { ConversationControllerAbstract } from "./conversation-abstract";

export abstract class ConversationControllerBase extends ConversationControllerAbstract {
  protected readonly renderers = new Map<string, RendererPort>();
  protected client: SessionPort;
  protected reducer: ReducerState = emptyState();
  protected readonly profiles = new ConversationProfileState();
  protected observed = new Map<string, ObservedRecord>();
  protected drivenConversations: Array<{ sessionId: string; agentRunId: string; label: string }> = [];
  protected readonly pendingApprovals = new Set<string>();
  protected readonly diffApprovals = new Map<string, PendingDiffApproval>();
  protected readonly invalidDiffApprovals = new Map<string, { code: string; message: string }>();
  protected readonly followUps = new FollowUpQueue();
  protected contextItems: StagedContext[] = [];
  protected readonly queuedContexts = new Map<string, StagedContext[]>();
  protected imageItems: StagedImage[] = [];
  protected readonly queuedImages = new Map<string, StagedImage[]>();
  protected readonly omittedEventKeys = new Set<string>();
  protected readonly stream = new StreamReducer();
  protected readonly turnStop = new TurnStopLatch();
  protected readonly historyStore = new ConversationHistoryStore();
  protected readonly viewState = new ConversationViewState();
  protected readonly workflow = new WorkflowController();
  protected readonly auditOutput = new AuditOutputController();
  protected readonly modelIo: ConversationModelIo;
  protected readonly commands: ConversationWorkflowCommands;
  protected readonly observedCursors = new Map<string, number>();
  protected observedReplayRunIds: string[] = [];
  protected observedRefreshPromise: Promise<void> | null = null;
  protected active: ActiveConversation | null = null;
  protected activeProfile: ConversationProfile | null = null;
  protected activeThreadRating: ThreadRating | undefined;
  protected activeRatingUpdatedAt: string | undefined;
  /** A capability-backed selection that applies to the next leg, never the current in-flight leg. */
  protected profileStaged = false;
  protected pendingPrompt = false;
  protected identityAckPending = false;
  protected pendingPromptToken: string | undefined;
  protected pendingClientRequestId: string | undefined;
  protected submission: SubmissionStatusView | undefined;
  protected directObservationPromise: Promise<void> | null = null;
  protected acceptedPromptToken: string | undefined;
  protected queuedPromptToken: string | undefined;
  protected settledPromptToken: string | undefined;
  protected queuedDispatchId: string | undefined;
  protected promptSequence = 0;
  protected lifecyclePending = false;
  protected banner: { message: string; code?: string } | undefined;
  protected initialized = false;
  protected progressiveCapabilityRefreshStarted = false;
  protected progressiveCapabilityRefresh: Promise<void> | null = null;
  /** Reattach ran while the daemon was down (labels/resumability unverified) — heal on recovery. */
  protected restorationDegraded = false;
  protected environment: ControllerEnvironment;
  protected readonly activationRoot: ConversationSnapshot["root"];
  protected workspaceTargeting: WorkspaceTargetingCapability | undefined;
  /** D21: the composer is currently backed by the last-good cached catalog, not a live discovery. */
  protected capabilitiesStale = false;
  /** UIX-035: the bounded folded status-feed the snapshot carries; incremental HvStatusFeed mirrors it. */
  protected statusFeed: StatusFeedStep[] = [];
  /** Host-owned runtime launcher; omitted by pure/controller-only consumers. */
  protected readonly startLocalRuntime?: ControllerEnvironment["startLocalRuntime"];
  /** Host-owned runtime stopper; routes to the exact Fleet command and never stops unowned endpoints. */
  protected readonly stopLocalRuntime?: ControllerEnvironment["stopLocalRuntime"];
  /** Host-owned native picker/confirmation/terminal recovery; omitted by pure/controller-only consumers. */
  protected readonly recoverModel?: ControllerEnvironment["recoverModel"];
  /** Host-owned native searchable picker; the webview receives only the bounded seven-entry projection. */
  protected readonly pickComposerChoice?: ControllerEnvironment["pickComposerChoice"];
  /** Host-owned user input for sanitized named API-key/subscription profiles. */
  protected readonly promptComposerProfile?: ControllerEnvironment["promptComposerProfile"];
  /** Encrypted workspace-local profile state ports; absent hosts retain session-memory state only. */
  protected readonly loadComposerState?: ControllerEnvironment["loadComposerState"];
  protected readonly saveComposerState?: ControllerEnvironment["saveComposerState"];
  /** Native import/export workflow; passphrases never enter webview messages or controller state. */
  protected readonly manageComposerProfileTransfer?: ControllerEnvironment["manageComposerProfileTransfer"];
  protected composerState = normalizeComposerState(undefined);
  protected vectorDataWarnings: ConversationSnapshot["vectorDataWarnings"] = [];
  protected codeAuditStatus: ConversationSnapshot["codeAuditStatus"];

  constructor(
    protected readonly workspaceState: MementoPort,
    protected readonly factory: SessionFactory,
    protected readonly prompts: ControllerPrompts,
    protected readonly sessionIndex?: SessionIndexPort,
    environment?: ControllerEnvironment,
    protected readonly ensureEngine?: EnsureEngine,
    protected readonly settings?: ConversationSettingsPort,
    protected readonly snapshotCapabilities?: SnapshotCapabilityReader,
    protected readonly historyReadClient?: SessionHistoryReadPort,
  ) {
    super();
    this.client = this.makeClient();
    this.modelIo = new ConversationModelIo(this.historyStore, this.auditOutput, {
      active: () => this.active,
      readClient: () => this.historyReadClient ?? this.client,
      banner: () => this.banner,
      setBanner: (value) => { this.banner = value; },
      denyLocal: (message, code) => this.denyLocal(message, code),
      mergeContinuationNotice: (notice) => this.mergeContinuationNotice(notice),
      broadcast: () => this.broadcast(),
    });
    this.commands = new ConversationWorkflowCommands(this.workflow, this.auditOutput, {
      active: () => this.active,
      client: () => this.client,
      banner: () => this.banner,
      setBanner: (value) => { this.banner = value; },
      denyLocal: (message, code) => this.denyLocal(message, code),
      approval: (agentRunId, correlationId) => this.reducer.approvals.get(scopedCorrelation(agentRunId, correlationId)),
      resolveApproval: (correlationId, decision, agentRunId, sourceRevisionId) => this.resolveApproval(correlationId, decision, agentRunId, undefined, undefined, sourceRevisionId),
      navigateAudit: () => this.viewState.navigate("audit"),
      refreshModelIo: () => this.modelIo.refresh(),
      broadcast: () => this.broadcast(),
    });
    const initialEnvironment: ControllerEnvironment = environment ?? {
      root: { available: true, source: "seeded" as const, kaizenRoot: process.cwd(), workspaceRoot: process.cwd() },
      connection: { state: "connected", changedAt: Date.now() },
    };
    this.activationRoot = { ...initialEnvironment.root };
    this.environment = {
      root: { ...this.activationRoot },
      connection: { ...initialEnvironment.connection },
      ...(initialEnvironment.engineStoppable !== undefined ? { engineStoppable: initialEnvironment.engineStoppable } : {}),
      ...(initialEnvironment.localRuntimeActivity ? { localRuntimeActivity: { ...initialEnvironment.localRuntimeActivity } } : {}),
      ...(initialEnvironment.localRuntimeStates ? { localRuntimeStates: { ...initialEnvironment.localRuntimeStates } } : {}),
    };
    this.startLocalRuntime = initialEnvironment.startLocalRuntime;
    this.stopLocalRuntime = initialEnvironment.stopLocalRuntime;
    this.recoverModel = initialEnvironment.recoverModel;
    this.pickComposerChoice = initialEnvironment.pickComposerChoice;
    this.promptComposerProfile = initialEnvironment.promptComposerProfile;
    this.loadComposerState = initialEnvironment.loadComposerState;
    this.saveComposerState = initialEnvironment.saveComposerState;
    this.manageComposerProfileTransfer = initialEnvironment.manageComposerProfileTransfer;
  }

  attach(renderer: RendererPort): void {
    this.renderers.set(renderer.id, renderer);
    this.send(renderer);
  }

  detach(rendererId: string): void {
    this.renderers.delete(rendererId);
  }

  /** UIX-012/016/020 staging gate: permissive before discovery/selection — deny only when the selected
   * discovered capability explicitly advertises governed_context === false. Send stays fail-closed. */
  supportsGovernedContext(): boolean {
    return this.profiles.capability()?.features.governed_context !== false;
  }

  addContext(item: StagedContext): boolean {
    if (!this.supportsGovernedContext()) {
      this.denyLocal("Governed context is unavailable for the selected engine", "DENIED_CONTEXT_UNSUPPORTED");
      return false;
    }
    if (this.pendingPrompt || this.lifecyclePending) {
      this.denyLocal("Wait for the pending conversation action before changing context", "DENIED_SESSION_NOT_IDLE");
      return false;
    }
    try {
      const next = [...this.contextItems.filter((entry) => entry.ref.id !== item.ref.id), cloneContext(item)];
      validateContextEnvelope(next);
      this.contextItems = next;
      if (this.banner?.code?.startsWith("DENIED_CONTEXT_")) this.banner = undefined;
      this.broadcast();
      return true;
    } catch (error) {
      const code = error && typeof error === "object" && "code" in error && typeof error.code === "string"
        ? error.code
        : "DENIED_CONTEXT_INVALID";
      this.denyLocal(errorText(error), code);
      return false;
    }
  }

  removeContext(id: string): void {
    if (this.pendingPrompt || this.lifecyclePending) return;
    this.contextItems = this.contextItems.filter((entry) => entry.ref.id !== id);
    this.broadcast();
  }

  contextCount(): number {
    return this.contextItems.length;
  }

  /**
   * UIX-020: resolve the effective upload limit for the ACTIVE service, exact model, and profile identity,
   * most-specific-first and clamped by the governed context envelope. Service = the active engine (or the
   * staged selection before a run); model = the active/staged profile's exact model; profile identity =
   * the durable profile_hash the extension tracks for the conversation (absent before the first send, so
   * profile keys are skipped). Absent settings => the built-in envelope.
   */
  protected effectiveContextLimit(): ReturnType<typeof resolveContextLimit> {
    // Staging before selection (UIX-012/020): with no active run and no discovered capability selected
    // there are no advertised model limits to enforce — staging proceeds against the governance envelope
    // alone until a selection exists; the resolved model-scoped cap applies from the next snapshot.
    if (!this.active && !this.profiles.capability()) return resolveContextLimit(undefined, {});
    const service = this.active?.engine ?? this.profiles.selectedEngine();
    const model = cleanOptional(this.activeProfile?.model ?? this.profiles.selectedProfile().model);
    const profileId = cleanOptional(this.active?.profileHash);
    return resolveContextLimit(this.settings?.contextLimits(), { service, model, profileId });
  }

  supportsImages(): boolean {
    return this.profiles.capability()?.features.image_attachments === true;
  }

  addImage(item: StagedImage): boolean {
    if (!this.supportsImages()) {
      this.denyLocal("Image attachments are unavailable for the selected engine", "DENIED_ATTACHMENT_UNSUPPORTED");
      return false;
    }
    if (this.pendingPrompt || this.lifecyclePending) {
      this.denyLocal("Wait for the pending conversation action before changing images", "DENIED_SESSION_NOT_IDLE");
      return false;
    }
    try {
      const next = [...this.imageItems.filter((entry) => entry.ref.id !== item.ref.id), cloneImage(item)];
      validateImageEnvelope(next);
      this.imageItems = next;
      if (this.banner?.code?.startsWith("DENIED_ATTACHMENT_")) this.banner = undefined;
      this.broadcast();
      return true;
    } catch (error) {
      const code = error && typeof error === "object" && "code" in error && typeof error.code === "string"
        ? error.code
        : "DENIED_ATTACHMENT_INVALID";
      this.denyLocal(errorText(error), code);
      return false;
    }
  }

  removeImage(id: string): void {
    if (this.pendingPrompt || this.lifecyclePending) return;
    this.imageItems = this.imageItems.filter((entry) => entry.ref.id !== id);
    this.broadcast();
  }

  imageCount(): number {
    return this.imageItems.length;
  }

  /** Return the newest pending diff for a writable run, including legacy unscoped rows. */
  pendingDiff(agentRunId?: string, correlationId?: string): PendingDiffApproval | undefined {
    const runId = agentRunId ?? this.active?.agentRunId ?? "legacy";
    if (this.active?.readOnly || this.active?.state === "terminal") return undefined;
    const candidates = [...this.diffApprovals.values()].filter((approval) => {
      if (approval.agentRunId !== runId || (correlationId && approval.correlationId !== correlationId)) return false;
      return this.reducer.approvals.get(scopedCorrelation(runId, approval.correlationId))?.status === "pending";
    });
    return candidates.sort((left, right) => right.sequenceNo - left.sequenceNo)[0];
  }

  markDiffCorrupt(agentRunId: string, correlationId: string, revision: number): void {
    const key = scopedCorrelation(agentRunId, correlationId);
    const current = this.diffApprovals.get(key);
    if (!current || current.diff.revision !== revision) return;
    current.corrupt = true;
    this.banner = { message: "Diff snapshot is missing or corrupt; reject it or wait for a fresh revision", code: "DENIED_APPROVAL_SNAPSHOT_INVALID" };
    this.broadcast();
  }

  async resolveDiff(
    agentRunId: string,
    correlationId: string,
    decision: "approve" | "deny",
    metadataConfirmed = false,
  ): Promise<boolean> {
    const approval = this.pendingDiff(agentRunId, correlationId);
    if (!approval || (decision === "approve" && approval.corrupt)) return false;
    if (decision === "approve" && approval.diff.metadataConfirmationRequired && !metadataConfirmed) return false;
    await this.resolveApproval(correlationId, decision, agentRunId, decision === "approve" ? {
      expected_revision: approval.diff.revision,
      snapshot_set_sha256: approval.diff.snapshotSetSha256,
      metadata_confirmed: metadataConfirmed,
    } : undefined);
    return true;
  }

  isGenuinelyEmpty(): boolean {
    return this.active === null && !this.pendingPrompt && !this.lifecyclePending && this.contextItems.length === 0 &&
      this.imageItems.length === 0 && this.followUps.size === 0;
  }

  /** Restore bounded metadata-only serializer state and heal invalid screens to chat. */
  restoreViewState(value: unknown): void {
    this.viewState.restore(value);
    this.broadcast();
  }

  /** Update root/transport status independently from provider catalog state. */
  setEnvironment(environment: ControllerEnvironment): void {
    this.environment = {
      root: { ...this.activationRoot },
      connection: { ...environment.connection },
      ...(environment.engineStoppable !== undefined ? { engineStoppable: environment.engineStoppable } : {}),
      ...(environment.localRuntimeActivity ? { localRuntimeActivity: { ...environment.localRuntimeActivity } } : {}),
      ...(environment.localRuntimeStates ? { localRuntimeStates: { ...environment.localRuntimeStates } } : {}),
    };
    if (!this.activationRoot.available) this.banner = { message: this.activationRoot.reason ?? "Select a valid Agent Kaizen master project.", code: "KAIZEN_ROOT_UNAVAILABLE" };
    this.broadcast();
    // CODEX E-02: setEnvironment no longer starts Q11/Q12 reads. The republished environment used to cost
    // two kaizen.py subprocesses per open chat on every five-second poll; health now arrives via setHealth.
  }

  dispose(): void {
    this.client.dispose();
    this.renderers.clear();
  }

  protected makeClient(): SessionPort {
    return this.factory({
      onEvents: (events, cursor) => {
        this.workspaceState.updateCursor?.(cursor);
        this.onEvents(events);
      },
      onDeltas: (deltas, cursor, dropped) => this.onDeltas(deltas, cursor, dropped),
      onTurnState: (state, terminal) => this.onTurnState(state, terminal),
      onTerminal: (state) => this.onTerminal(state),
      onError: (error) => this.onClientError(error),
    });
  }

  protected replaceClient(): void {
    this.client.dispose();
    this.client = this.makeClient();
    this.syncStreamingCapability();
  }

  protected async control(label: string, action: () => Promise<Record<string, unknown>>): Promise<void> {
    if (!this.active || this.active.readOnly || this.active.state === "terminal" || this.lifecyclePending) return;
    try {
      const response = await action();
      if (response.status !== "OK") this.banner = responseBanner(response, `${label} denied`);
    } catch (error) {
      this.banner = { message: `${label} failed: ${errorText(error)}`, code: "DAEMON_UNREACHABLE" };
    }
    this.broadcast();
  }

  protected async confirmEphemeralLoss(hasDraft: boolean): Promise<boolean> {
    const queuedCount = this.followUps.size;
    const contextCount = this.contextItems.length;
    const imageCount = this.imageItems.length;
    if (!hasDraft && queuedCount === 0 && contextCount === 0 && imageCount === 0) return true;
    return this.prompts.confirmEphemeralLoss?.({ hasDraft, queuedCount, contextCount, imageCount }) ?? true;
  }

  protected denyLocal(message: string, code: string): void {
    this.banner = { message, code };
    this.broadcast();
  }

  /**
   * Turn-starting engine gate (D21): ensure a reachable engine before a mutation/turn. Returns true
   * when the engine is reachable (or no ensureEngine dependency is wired). On failure it sets the
   * DAEMON_SPAWN_FAILED or DAEMON_UNREACHABLE banner (a failed ensure/spawn is the only time the
   * unreachable gate appears) and returns false so the caller aborts before touching loopback.
   */
  protected async guardEngine(): Promise<boolean> {
    if (!this.ensureEngine) return true;
    let result: EnsureEngineResult;
    try {
      result = await this.ensureEngine();
    } catch (error) {
      this.banner = { message: `On-demand engine unavailable: ${errorText(error)}`, code: "DAEMON_UNREACHABLE" };
      this.broadcast();
      return false;
    }
    if (result.ok) return true;
    this.banner = {
      message: result.message ?? (result.code === "DAEMON_SPAWN_FAILED" ? "The on-demand engine could not be started." : "The on-demand engine is unreachable."),
      code: result.code ?? "DAEMON_UNREACHABLE",
    };
    this.broadcast();
    return false;
  }

  protected setSubmission(
    requestToken: string,
    state: SubmissionStatusView["state"],
    message: string,
    code?: string,
    identity?: { sessionId?: string; agentRunId?: string },
  ): void {
    this.submission = {
      requestToken,
      state,
      message,
      ...(code ? { code } : {}),
      ...(identity?.sessionId ? { sessionId: identity.sessionId } : {}),
      ...(identity?.agentRunId ? { agentRunId: identity.agentRunId } : {}),
      observedAt: Date.now(),
    };
  }

  protected updateSubmission(
    state: SubmissionStatusView["state"],
    message: string,
    code?: string,
    identity?: { sessionId?: string; agentRunId?: string },
  ): void {
    const current = this.submission;
    if (!current) return;
    this.setSubmission(current.requestToken, state, message, code, {
      sessionId: identity?.sessionId ?? current.sessionId,
      agentRunId: identity?.agentRunId ?? current.agentRunId,
    });
  }

  protected settleRejectedPrompt(token: string | undefined, message?: string, code?: string): void {
    if (!token) return;
    this.settledPromptToken = token;
    if (message) this.setSubmission(token, "not-submitted", message, code);
    this.broadcast();
  }

  /** Settle the composer only from an acknowledgement carrying the exact durable user-event receipt id. */
  protected acknowledgeDurablePrompt(clientRequestId: string, response: Record<string, unknown>): boolean {
    const echoed = cleanOptional(response.client_request_id);
    if (!echoed) return false;
    if (echoed !== clientRequestId) {
      this.banner = { message: "The daemon acknowledgement did not match this message receipt", code: "DENIED_CLIENT_REQUEST_ID_MISMATCH" };
      this.updateSubmission("unavailable", "Message receipt mismatch; the composer retained your message.", "DENIED_CLIENT_REQUEST_ID_MISMATCH");
      return false;
    }
    if (this.queuedDispatchId) {
      this.followUps.acknowledgeDurable(this.queuedDispatchId);
      this.queuedContexts.delete(this.queuedDispatchId);
      this.queuedImages.delete(this.queuedDispatchId);
      this.queuedDispatchId = undefined;
    } else {
      this.contextItems = [];
      this.imageItems = [];
    }
    this.acceptedPromptToken = this.pendingPromptToken;
    this.settledPromptToken = this.pendingPromptToken;
    this.pendingPromptToken = undefined;
    this.pendingPrompt = false;
    this.pendingClientRequestId = undefined;
    this.updateSubmission(
      "running",
      "Message durably recorded; the model run is active.",
      "TURN_RUNNING",
      { sessionId: this.active?.sessionId, agentRunId: this.active?.agentRunId },
    );
    return true;
  }

  protected resetObservedReplay(): void {
    this.observedCursors.clear();
    this.observedReplayRunIds = [];
  }

  protected applyThreadRatingMetadata(metadata: ThreadRatingMetadata): void {
    this.activeThreadRating = metadata.threadRating;
    this.activeRatingUpdatedAt = metadata.ratingUpdatedAt;
  }

  protected persistActive(): void {
    if (!this.active || this.active.controller !== "driven") return;
    const persisted: PersistedRun = {
      session_id: this.active.sessionId,
      agent_run_id: this.active.agentRunId,
      ...(this.active.profileHash ? { profile_hash: this.active.profileHash } : {}),
    };
    void this.workspaceState.update(RUN_CURSORS_KEY, persisted);
  }

  protected send(renderer: RendererPort): void {
    void renderer.postMessage({ type: "snapshot", snapshot: this.snapshot() });
  }

  protected broadcast(): void {
    for (const renderer of this.renderers.values()) this.send(renderer);
  }
}
